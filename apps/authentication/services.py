import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.utils import get_md5_hash_password

from apps.authentication.choices import OTPPurpose, RoleChoices
from apps.authentication.models import OTPCode, User
from apps.base.exceptions import CustomException, ExternalServiceError
from apps.base.services import BaseService
from apps.notifications.services import NotificationService

logger = logging.getLogger(__name__)

# Purposes are passed as the plain value stored in the DB, e.g. "login".
LOGIN = OTPPurpose.get_value("LOGIN")
RESET_PASSWORD = OTPPurpose.get_value("RESET_PASSWORD")
ADMIN = RoleChoices.get_value("ADMIN")

# Error code -> the message the user sees when a code fails the check.
OTP_ERROR_MESSAGES = {
    "otp_wrong": "Wrong code.",
    "otp_expired": "Code expired. Ask for a new one.",
    "otp_locked": "Too many wrong tries. Ask for a new code.",
}


class LoginBlockService:
    """Counts unfinished logins per email in Redis and blocks it after too many.

    A login is unfinished after a wrong password, or while its code is not entered.
    """

    @staticmethod
    def _get_cache_key(email):
        """Return the Redis key for this email, the same for any letter case."""

        return f"login_block:{email.strip().lower()}"

    @classmethod
    def raise_if_email_blocked(cls, email):
        """Raise 429 login_blocked if this email has MAX_FAILURES unfinished logins."""

        failed_logins = cache.get(cls._get_cache_key(email), 0)
        if failed_logins >= settings.LOGIN_BLOCK["MAX_FAILURES"]:
            minutes = settings.LOGIN_BLOCK["MINUTES"]
            raise CustomException(
                f"Too many attempts. Try again in {minutes} minutes.",
                code="login_blocked",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

    @classmethod
    def record_failed_login(cls, email):
        """Count one unfinished login. The count lasts MINUTES from the first one."""

        key = cls._get_cache_key(email)
        cache.add(key, 0, timeout=settings.LOGIN_BLOCK["MINUTES"] * 60)
        return cache.incr(key)

    @classmethod
    def clear_failed_logins(cls, email):
        """Forget the unfinished logins of this email, after a right code."""

        cache.delete(cls._get_cache_key(email))


class OTPService:
    """Makes, emails and checks one-time codes. Only the hash of a code is stored."""

    @staticmethod
    def _generate_otp_code():
        """Return a random code of OTP["LENGTH"] digits, e.g. "042917"."""

        length = settings.OTP["LENGTH"]
        return f"{secrets.randbelow(10**length):0{length}d}"

    @classmethod
    def send_otp_to_users(cls, users, purpose):
        """Make and email a new code for each user, and end their old unused codes.

        Pass a list, also for one user: send_otp_to_users([user], LOGIN).
        One purpose per call.
        The wait between codes is the API rate limit's job. Raises
        ExternalServiceError if the email server fails.
        """

        if not users:
            return

        now = timezone.now()
        minutes = settings.OTP["LOGIN_MINUTES" if purpose == LOGIN else "RESET_MINUTES"]
        expires_at = now + timedelta(minutes=minutes)
        codes = [cls._generate_otp_code() for _ in users]
        # Hashing is slow, so it runs before the transaction opens.
        new_otps = [
            OTPCode(
                user=user,
                purpose=purpose,
                code_hash=make_password(code),
                expires_at=expires_at,
            )
            for user, code in zip(users, codes)
        ]

        # Two queries for any number of users: end the old codes, save the new ones.
        with transaction.atomic():
            OTPCode.objects.filter(
                user__in=users, purpose=purpose, used_at__isnull=True
            ).update(used_at=now, modified_at=now)
            OTPCode.objects.bulk_create(new_otps)

        NotificationService.email_users(
            "login_code" if purpose == LOGIN else "reset_code",
            [
                (user, {"code": code, "minutes": minutes})
                for user, code in zip(users, codes)
            ],
        )

    @classmethod
    def verify_otp_and_mark_used(cls, user, purpose, code):
        """Check the user's newest unused code of this purpose; mark it used if right.

        Raises otp_wrong, otp_expired or otp_locked (400). A wrong try is saved,
        so the error is raised only after the transaction has committed.
        user is None for an unknown email: no code is found, so it gets otp_wrong too.
        """

        now = timezone.now()
        max_tries = settings.OTP["MAX_TRIES"]
        error = None

        with transaction.atomic():
            # The row lock stops two tries at once from both passing.
            otp = (
                OTPCode.objects.select_for_update()
                .filter(user=user, purpose=purpose, used_at__isnull=True)
                .first()
            )
            if not otp:
                error = "otp_wrong"
            elif otp.expires_at <= now:
                error = "otp_expired"
            elif otp.attempts >= max_tries:
                error = "otp_locked"
            elif check_password(code, otp.code_hash):
                otp.used_at = now
                otp.save(update_fields=["used_at", "modified_at"])
            else:
                # Safe without F(): the row lock above makes other tries wait.
                otp.attempts += 1
                otp.save(update_fields=["attempts", "modified_at"])
                error = "otp_locked" if otp.attempts >= max_tries else "otp_wrong"

        if error:
            raise CustomException(OTP_ERROR_MESSAGES[error], code=error)


class UserService(BaseService):
    """Creates, updates and lists users."""

    FILTER_FIELDS = ("role", "is_active")
    SEARCH_FIELDS = ("email", "first_name", "last_name")

    @staticmethod
    def _get_role_and_is_staff(is_superuser, role, is_staff):
        """Return the role and is_staff to save.

        A superuser is always an Admin. Only a superuser can have Django admin access.
        """

        return (ADMIN, is_staff) if is_superuser else (role, False)

    @staticmethod
    def has_django_admin_access(user):
        """Return True if the user is a superuser whose access is not turned off."""

        return user.is_active and user.is_superuser and user.is_staff

    @staticmethod
    def active_users_for_login(login):
        """Return the active users who may use this login of settings.LOGINS."""

        rules = settings.LOGINS[login]
        users = User.objects.filter(is_active=True, role__in=rules["roles"])
        if rules.get("superuser"):
            users = users.filter(is_superuser=True, is_staff=True)
        return users

    @classmethod
    def get_active_user_by_email(cls, email, login):
        """Return the user with this email who may use this login, or None."""

        # Emails are stored lowercase, so lowering the input matches any letter case.
        email = email.strip().lower()
        return cls.active_users_for_login(login).filter(email=email).first()

    @classmethod
    def get_active_user_by_id(cls, user_id, login):
        """Return the user with this id who may use this login, or None."""

        if not user_id:
            return None
        return cls.active_users_for_login(login).filter(pk=user_id).first()

    @classmethod
    def list_users(cls, filters=None):
        """Return the users of every role, newest first, with search and filters."""

        return cls.apply_filters(User.objects.all(), filters)

    @staticmethod
    def get_user(user_id):
        """Return the user, whatever the role. The API answers 404 if there is none."""

        return User.objects.get(pk=user_id)

    @classmethod
    def create_user(
        cls,
        email,
        first_name,
        last_name,
        role,
        new_password="",
        is_active=True,
        is_superuser=False,
        is_staff=True,
    ):
        """Create a user and email them the password.

        Only Django admin sends is_superuser and is_staff (Django admin access).
        Without a new_password, one is generated. Returns the user, and True if the
        email was sent. Raises a validation error on "new_password" (422) for a weak
        password. A taken email is refused by the database, and the API error handler
        answers email_taken (400).
        """

        role, is_staff = cls._get_role_and_is_staff(is_superuser, role, is_staff)
        new_password = new_password or secrets.token_urlsafe(12)
        user = User(
            email=email.strip().lower(),
            first_name=first_name,
            last_name=last_name,
            role=role,
            is_active=is_active,
            is_superuser=is_superuser,
            is_staff=is_staff,
        )
        PasswordService.validate_new_password(user, new_password)
        user.set_password(new_password)
        user.save()

        email_sent = NotificationService.email_users_if_possible(
            "user_created", [(user, {"password": new_password})]
        )
        return user, email_sent

    @classmethod
    def update_user(
        cls,
        user,
        email=None,
        first_name=None,
        last_name=None,
        role=None,
        is_active=None,
        is_superuser=None,
        is_staff=None,
        new_password=None,
        edited_by=None,
    ):
        """Save the sent fields that changed. A field left as None is not touched.

        An empty new_password keeps the current one. Only Django admin sends
        is_superuser and is_staff (Django admin access), and has them read-only on your
        own account. Raises the same errors as create_user, superuser_role (400) for
        another role on a superuser, and own_account (400) if edited_by, the logged-in
        user, turns themselves off.
        """

        if is_superuser is None:
            is_superuser = user.is_superuser
            if is_superuser and role not in (None, ADMIN):
                raise CustomException(
                    "A superuser always has the Admin role.", code="superuser_role"
                )
        role, is_staff = cls._get_role_and_is_staff(is_superuser, role, is_staff)

        if user == edited_by and is_active is False:
            raise CustomException("You can't turn yourself off.", code="own_account")
        if new_password:
            PasswordService.validate_new_password(user, new_password)

        cls.save_changes(
            user,
            email=email.strip().lower() if email else None,
            first_name=first_name,
            last_name=last_name,
            role=role,
            is_active=is_active,
            is_superuser=is_superuser,
            is_staff=is_staff,
            password=make_password(new_password) if new_password else None,
        )
        return user


class AuthService:
    """Every login of settings.LOGINS: the password, then the code, then tokens."""

    @staticmethod
    def verify_login_password(email, password, roles):
        """The password check every login shares. Returns the user.

        Only request_login calls it, with the roles of the login. Another role gets
        wrong_login, like a wrong password. Raises login_blocked (429) or
        wrong_login (400).
        """

        LoginBlockService.raise_if_email_blocked(email)

        # Django's own check gives None for an unknown email, a wrong password or an
        # inactive user, in the same time, so nobody can tell which emails exist.
        user = authenticate(email=email, password=password)
        # Another role gets the same answer as a wrong password.
        if user is None or user.role not in roles:
            LoginBlockService.record_failed_login(email)
            raise CustomException("Wrong email or password.", code="wrong_login")

        return user

    @classmethod
    def request_login(cls, email, password, login):
        """Login step 1 for every login of settings.LOGINS: "api", "admin" or "docs".

        Checks the password, the role and, if the login asks, Django admin access. Then
        sends a code: nobody is logged in until it goes to verify_login_otp.

        Raises login_blocked (429), wrong_login (400) or not_superuser (403), always
        before any code is sent.
        """

        rules = settings.LOGINS[login]
        user = cls.verify_login_password(email, password, rules["roles"])

        if rules.get("superuser") and not UserService.has_django_admin_access(user):
            raise CustomException(
                "Only superusers with Django admin access can sign in.",
                code="not_superuser",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        OTPService.send_otp_to_users([user], LOGIN)
        # Counted until the code is right, so someone who knows the password can't
        # ask for codes, and guess them, without end.
        LoginBlockService.record_failed_login(email)

    @staticmethod
    def verify_login_otp(email, code, login):
        """Login step 2: check the code, save last_login and return the user.

        Only a user who may use this login gets through. Raises otp_wrong,
        otp_expired or otp_locked (400).
        """

        user = UserService.get_active_user_by_email(email, login)
        OTPService.verify_otp_and_mark_used(user, LOGIN, code)
        LoginBlockService.clear_failed_logins(email)
        update_last_login(None, user)
        return user

    @staticmethod
    def issue_jwt_tokens(user):
        """Return a new access and refresh token for this user."""

        refresh = RefreshToken.for_user(user)
        return {"access": str(refresh.access_token), "refresh": str(refresh)}

    @staticmethod
    def refresh_access_token(refresh):
        """Return a new access token for a valid refresh token.

        Raises token_not_valid (401) if the token is bad, expired or older than the
        password, or if its user was deleted, is inactive or may not use the API login.
        """

        try:
            token = RefreshToken(refresh)
            user = UserService.active_users_for_login("api").get(id=token["user_id"])
            # simplejwt checks this on access tokens only (CHECK_REVOKE_TOKEN).
            password_hash = token.get(jwt_settings.REVOKE_TOKEN_CLAIM)
            if password_hash != get_md5_hash_password(user.password):
                raise TokenError("The password was changed.")
        except (TokenError, User.DoesNotExist) as error:
            raise CustomException(
                "Your session has expired. Please log in again.",
                code="token_not_valid",
                status_code=status.HTTP_401_UNAUTHORIZED,
            ) from error

        return {"access": str(token.access_token)}


class PasswordService:
    """Password reset with an emailed code, and password change for a logged-in user."""

    @staticmethod
    def validate_new_password(user, new_password):
        """Raise a validation error on "new_password" (422) for a weak password."""

        try:
            validate_password(new_password, user)
        except ValidationError as error:
            raise ValidationError({"new_password": error.messages}) from error

    @classmethod
    def _validate_and_save_password(cls, user, new_password):
        """Check the password rules, then save the new password."""

        cls.validate_new_password(user, new_password)
        user.set_password(new_password)
        user.save(update_fields=["password", "modified_at"])

    @staticmethod
    def request_reset_password(email):
        """Forgot password step 1: email a reset code if a user of the API has it.

        An unknown email or a failed send raises nothing, so the API answers the same
        for any email.
        """

        user = UserService.get_active_user_by_email(email, "api")
        if user:
            try:
                OTPService.send_otp_to_users([user], RESET_PASSWORD)
            except ExternalServiceError:
                logger.exception("Password reset code not sent")

    @classmethod
    def verify_reset_password_otp(cls, email, code, new_password):
        """Forgot password step 2: check the code and save the new password.

        Returns the user. Raises otp_wrong, otp_expired or otp_locked (400), or a
        validation error on "new_password" (422) for a weak password.
        """

        user = UserService.get_active_user_by_email(email, "api")
        # Before the code, or a weak password would use it up. An unknown email is
        # checked too, so a weak password gets the same answer for any email.
        cls.validate_new_password(user or User(email=email), new_password)
        OTPService.verify_otp_and_mark_used(user, RESET_PASSWORD, code)
        cls._validate_and_save_password(user, new_password)
        return user

    @classmethod
    def change_password(cls, user, current_password, new_password):
        """Change the password of a logged-in user. Returns the user.

        Raises wrong_current_password or same_password (400), or a validation
        error on "new_password" (422) for a weak password.
        """

        if not user.check_password(current_password):
            raise CustomException(
                "Your current password is wrong.", code="wrong_current_password"
            )

        # The current password was just proven right, so comparing the two texts
        # is enough to know they are the same. No second hash is needed.
        if new_password == current_password:
            raise CustomException(
                "The new password must be different from the current one.",
                code="same_password",
            )

        cls._validate_and_save_password(user, new_password)
        return user
