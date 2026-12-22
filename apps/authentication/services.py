import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.choices import OTPPurposeChoices
from apps.authentication.models import OTPCode, User
from apps.base.exceptions import CustomException
from apps.base.services import BaseService


class LoginBlockService:
    """Tracks failed login attempts per normalized email in Redis cache."""

    KEY_PREFIX = "auth:login_failures:"

    @classmethod
    def _cache_key(cls, email):
        normalized = AuthService.normalize_email(email)
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return f"{cls.KEY_PREFIX}{digest}"

    @classmethod
    def raise_if_email_blocked(cls, email):
        """Raise login_blocked (429) when failed attempts reached the limit."""

        key = cls._cache_key(email)
        attempts = cache.get(key, 0)
        if attempts >= settings.LOGIN_BLOCK["MAX_FAILURES"]:
            raise CustomException(
                "Too many wrong login attempts. Please try again later.",
                code="login_blocked",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

    @classmethod
    def record_failed_login(cls, email):
        """Increment failed login attempts for this email and refresh the block TTL."""

        key = cls._cache_key(email)
        timeout = settings.LOGIN_BLOCK["MINUTES"] * 60
        attempts = cache.get(key, 0) + 1
        cache.set(key, attempts, timeout=timeout)
        return attempts

    @classmethod
    def clear_failed_logins(cls, email):
        """Clear failed login attempts after a successful login."""

        cache.delete(cls._cache_key(email))


class AuthService:
    """Login with email and password, and JWT tokens."""

    @staticmethod
    def normalize_email(email):
        """Strip surrounding whitespace and lowercase an email address."""

        return email.strip().lower()

    @staticmethod
    def login(email, password):
        """Check the password, save last_login and return the user.

        Raises login_blocked (429) or wrong_login (400).
        """

        normalized_email = AuthService.normalize_email(email)
        LoginBlockService.raise_if_email_blocked(normalized_email)

        # Django's own check gives None for an unknown email, a wrong password or an
        # inactive user, in the same time, so nobody can tell which emails exist.
        user = authenticate(email=normalized_email, password=password)
        if user is None:
            LoginBlockService.record_failed_login(normalized_email)
            raise CustomException("Wrong email or password.", code="wrong_login")

        LoginBlockService.clear_failed_logins(normalized_email)
        update_last_login(None, user)
        return user

    @staticmethod
    def issue_jwt_tokens(user):
        """Return a new access and refresh token for this user."""

        refresh = RefreshToken.for_user(user)
        return {"access": str(refresh.access_token), "refresh": str(refresh)}

    @staticmethod
    def refresh_access_token(refresh_token):
        """Validate a refresh token and return a new access token.

        Raises token_not_valid (401) if invalid or expired.
        """

        try:
            refresh = RefreshToken(refresh_token)
        except TokenError as exc:
            raise CustomException(
                "Token is invalid or expired.",
                code="token_not_valid",
                status_code=status.HTTP_401_UNAUTHORIZED,
            ) from exc

        return {"access": str(refresh.access_token)}


class UserService(BaseService):
    """Reads users."""

    # A new filter or search field is one more User field name here.
    FILTER_FIELDS = ("role", "is_active")
    SEARCH_FIELDS = ("email", "first_name", "last_name")

    @classmethod
    def list_users(cls, filters=None):
        """Return users, newest first (the model's default order), filtered.

        filters is a dict keyed by the model's field names, plus "search":
        {"search": "ana", "role": "contractor", "is_active": True}.
        Values come already typed by the serializer (a real True, not "true").
        """

        return cls.apply_filters(User.objects.all(), filters)


class OTPService:
    """Generates, hashes and verifies one-time passwords."""

    @staticmethod
    def _generate_numeric_code(length):
        return "".join(str(secrets.randbelow(10)) for _ in range(length))

    @classmethod
    def create_otp(cls, user, purpose):
        """Invalidate previous unused OTPs for (user, purpose) and create a new one.

        Returns (otp_instance, raw_code). The raw code is for notification delivery
        only and must never be logged, saved in the DB or returned by an API.
        """

        config = settings.PASSWORD_RESET_OTP
        raw_code = cls._generate_numeric_code(config["LENGTH"])
        now = timezone.now()
        expires_at = now + timedelta(minutes=config["MINUTES"])

        with transaction.atomic():
            OTPCode.objects.filter(
                user=user, purpose=purpose, used_at__isnull=True
            ).update(used_at=now, modified_at=now)
            otp = OTPCode.objects.create(
                user=user,
                purpose=purpose,
                code_hash=make_password(raw_code),
                expires_at=expires_at,
            )

        return otp, raw_code

    @classmethod
    def verify_otp(cls, user, purpose, code, consume=True):
        """Verify an active OTP for (user, purpose).

        Raises otp_wrong (400), otp_expired (400) or otp_locked (400).
        Attempts are persisted outside the failing raise so rollbacks do not lose them.
        """

        max_attempts = settings.PASSWORD_RESET_OTP["MAX_ATTEMPTS"]
        now = timezone.now()
        error = None
        verified_otp = None

        with transaction.atomic():
            otp = (
                OTPCode.objects.select_for_update()
                .filter(user=user, purpose=purpose, used_at__isnull=True)
                .first()
            )
            if otp is None:
                error = ("Invalid OTP code.", "otp_wrong")
            elif otp.expires_at <= now:
                error = ("OTP code has expired.", "otp_expired")
            elif otp.attempts >= max_attempts:
                error = ("Too many invalid OTP attempts.", "otp_locked")
            elif not check_password(code, otp.code_hash):
                otp.attempts += 1
                otp.save(update_fields=["attempts", "modified_at"])
                error = ("Invalid OTP code.", "otp_wrong")
            else:
                if consume:
                    otp.used_at = now
                    otp.save(update_fields=["used_at", "modified_at"])
                verified_otp = otp

        if error is not None:
            raise CustomException(error[0], code=error[1])

        return verified_otp


class PasswordService:
    """Handles password reset and password change rules."""

    @staticmethod
    def _dispatch_reset_otp_notification(user, code, otp):
        """Temporary email send via settings.DEFAULT_FROM_EMAIL until Module 6.

        In development, console.EmailBackend prints this in the terminal.
        Module 6 (notifications) will replace this hook with async delivery.
        """

        minutes = settings.PASSWORD_RESET_OTP["MINUTES"]
        send_mail(
            subject="Password reset code",
            message=(
                f"Your password reset code is {code}. "
                f"It expires in {minutes} minutes."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )

    @staticmethod
    def _get_active_user_by_email(email):
        """Return the active user for a normalized email, or None."""

        normalized_email = AuthService.normalize_email(email)
        return User.objects.filter(email=normalized_email, is_active=True).first()

    @classmethod
    def send_password_reset_otp(cls, email):
        """Create a password-reset OTP for an active user and hand it to notifications."""

        user = cls._get_active_user_by_email(email)
        if user is None:
            return None

        otp, raw_code = OTPService.create_otp(
            user=user,
            purpose=OTPPurposeChoices.get_value("RESET_PASSWORD"),
        )
        cls._dispatch_reset_otp_notification(user, raw_code, otp)
        return otp

    @staticmethod
    def _validate_new_password(new_password, user):
        """Validate a new password and report failures under `new_password`."""

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            raise ValidationError({"new_password": exc.messages}) from exc

    @staticmethod
    @transaction.atomic
    def _consume_otp_and_set_password(user, otp, new_password):
        """Atomically consume the still-valid OTP and update the user's password."""

        now = timezone.now()
        max_attempts = settings.PASSWORD_RESET_OTP["MAX_ATTEMPTS"]
        updated = OTPCode.objects.filter(
            pk=otp.pk,
            used_at__isnull=True,
            expires_at__gt=now,
            attempts__lt=max_attempts,
        ).update(used_at=now, modified_at=now)
        if not updated:
            raise CustomException("Invalid OTP code.", code="otp_wrong")
        user.set_password(new_password)
        user.save(update_fields=["password", "modified_at"])

    @classmethod
    def reset_password_with_otp(cls, email, otp_code, new_password):
        """Verify the OTP, validate the new password and update the user's password.

        Raises otp_wrong (400), otp_expired (400), otp_locked (400) or
        ValidationError (422).
        """

        user = cls._get_active_user_by_email(email)
        if user is None:
            raise CustomException("Invalid OTP code.", code="otp_wrong")

        purpose = OTPPurposeChoices.get_value("RESET_PASSWORD")
        # Verify without consuming first so a weak-password 422 does not burn the OTP.
        otp = OTPService.verify_otp(
            user=user, purpose=purpose, code=otp_code, consume=False
        )
        cls._validate_new_password(new_password, user)
        cls._consume_otp_and_set_password(user, otp, new_password)
        LoginBlockService.clear_failed_logins(user.email)

        return user

    @classmethod
    def change_password(cls, user, current_password, new_password):
        """Verify the current password, validate and save the new password.

        Raises wrong_password (400) or ValidationError (422).
        """

        if not user.check_password(current_password):
            raise CustomException(
                "Current password is incorrect.", code="wrong_password"
            )

        cls._validate_new_password(new_password, user)
        user.set_password(new_password)
        user.save(update_fields=["password", "modified_at"])
        return user
