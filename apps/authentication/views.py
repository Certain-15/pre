from functools import wraps

from django.conf import settings
from django.contrib.auth.views import RedirectURLMixin, redirect_to_login
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from drf_yasg.utils import swagger_auto_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.authentication.permissions import IsSuperuserOrReadOnly
from apps.authentication.renderers import DocsLoginRenderer, DocsVerifyOTPRenderer
from apps.authentication.serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
    RefreshTokenSerializer,
    ResetPasswordSerializer,
    UserListFilterSerializer,
    VerifyLoginOTPSerializer,
    VerifyResetPasswordOTPSerializer,
)
from apps.authentication.services import AuthService, PasswordService, UserService
from apps.authentication.throttling import EmailRateThrottle, IPRateThrottle
from apps.base.pagination import ALL_ROWS_PARAMETER, PAGING_PARAMETERS
from apps.base.responses import PaginatedResponse, SuccessResponse
from apps.base.views import CustomAPIView


class OpenAuthView(CustomAPIView):
    """Base for the APIs used before login: no token needed, limited per email and IP."""

    # Empty on purpose: an old token left in the header must not turn a login into 401.
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [EmailRateThrottle, IPRateThrottle]
    throttle_scope = "auth"


class LoginView(OpenAuthView):
    """API login step 1: check the password, then send a code."""

    @swagger_auto_schema(
        request_body=LoginSerializer,
        responses={
            200: "Code sent: expires_in, then call login/verify-otp/.",
            400: "wrong_login: Wrong email or password.",
            422: "validation_error: Invalid email or password fields.",
            429: "login_blocked or throttled.",
            503: "external_service_error: The code could not be sent.",
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        AuthService.request_login(
            email=data["email"], password=data["password"], login="api"
        )
        return SuccessResponse(
            data={"expires_in": settings.OTP["LOGIN_MINUTES"] * 60},
            message="We sent a code to your email.",
        )


class VerifyLoginOTPView(OpenAuthView):
    """API login step 2: check the code and return the tokens and the user."""

    @swagger_auto_schema(
        request_body=VerifyLoginOTPSerializer,
        responses={
            200: "Logged in. Returns access, refresh and user details.",
            400: "otp_wrong, otp_expired or otp_locked.",
            422: "validation_error: Invalid email or OTP fields.",
            429: "throttled.",
        },
    )
    def post(self, request):
        serializer = VerifyLoginOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = AuthService.verify_login_otp(
            email=data["email"], code=data["otp"], login="api"
        )
        tokens = AuthService.issue_jwt_tokens(user)
        return SuccessResponse(
            data={**tokens, "user": UserSerializer(user).data},
            message="Logged in.",
        )


class RefreshTokenView(OpenAuthView):
    """Return a new access token for a valid refresh token."""

    # Not limited: the frontend calls it for every user, every hour.
    throttle_classes = []

    @swagger_auto_schema(
        request_body=RefreshTokenSerializer,
        responses={
            200: "Returns new access token.",
            401: (
                "token_not_valid: Invalid or expired refresh token, or the user "
                "can no longer use the API."
            ),
            422: "validation_error: Invalid refresh field.",
        },
    )
    def post(self, request):
        serializer = RefreshTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        tokens = AuthService.refresh_access_token(refresh=data["refresh"])
        return SuccessResponse(data=tokens)


class ResetPasswordView(OpenAuthView):
    """Forgot password step 1: email a reset code. Same answer for any email."""

    throttle_scope = "otp"

    @swagger_auto_schema(
        request_body=ResetPasswordSerializer,
        responses={
            200: "Same answer for any email, so nobody learns which emails exist.",
            422: "validation_error: Invalid email field.",
            429: "throttled.",
        },
    )
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        PasswordService.request_reset_password(email=data["email"])
        return SuccessResponse(message="If the email exists, we sent you a code.")


class VerifyResetPasswordOTPView(OpenAuthView):
    """Forgot password step 2: check the code and save the new password."""

    @swagger_auto_schema(
        request_body=VerifyResetPasswordOTPSerializer,
        responses={
            200: "Password updated. Please log in.",
            400: "otp_wrong, otp_expired or otp_locked.",
            422: "validation_error: Invalid fields, or a weak new password.",
            429: "throttled.",
        },
    )
    def post(self, request):
        serializer = VerifyResetPasswordOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        PasswordService.verify_reset_password_otp(
            email=data["email"], code=data["otp"], new_password=data["new_password"]
        )
        return SuccessResponse(message="Password updated. Please log in.")


class ChangePasswordView(CustomAPIView):
    """The logged-in user changes their own password."""

    @swagger_auto_schema(
        request_body=ChangePasswordSerializer,
        responses={
            200: "Password updated.",
            400: "wrong_current_password or same_password.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: This role can't use the API.",
            422: "validation_error: Invalid or weak new password.",
        },
    )
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        PasswordService.change_password(
            user=request.user,
            current_password=data["current_password"],
            new_password=data["new_password"],
        )
        return SuccessResponse(message="Password updated.")


class UserListCreateView(CustomAPIView):
    """List the users, or add one."""

    permission_classes = [IsSuperuserOrReadOnly]

    @swagger_auto_schema(
        query_serializer=UserListFilterSerializer,
        manual_parameters=[*PAGING_PARAMETERS, ALL_ROWS_PARAMETER],
        responses={
            200: "Returns filtered users, newest first, with pagination.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin.",
            422: "validation_error: Invalid role or is_active filter.",
        },
    )
    def get(self, request):
        # partial=True: a filter that was not sent is left out, not given a default.
        serializer = UserListFilterSerializer(data=request.query_params, partial=True)
        serializer.is_valid(raise_exception=True)
        users = UserService.list_users(filters=serializer.validated_data)
        return PaginatedResponse(
            queryset=users,
            serializer_class=UserSerializer,
            request=request,
            # a short list, for dropdowns: ?pagination=false gives every row
            allow_all_rows=True,
        )

    @swagger_auto_schema(
        request_body=UserCreateSerializer,
        responses={
            201: "User created. email_sent says if they got the password by email.",
            400: "email_taken: A user with this email already exists.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Only a superuser can add users.",
            422: "validation_error: Invalid user data or a weak password.",
        },
    )
    def post(self, request):
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, email_sent = UserService.create_user(**serializer.validated_data)
        return SuccessResponse(
            data={**UserSerializer(user).data, "email_sent": email_sent},
            message="User created.",
            status_code=status.HTTP_201_CREATED,
        )


class UserDetailView(CustomAPIView):
    """Edit a user. There is no GET: the list already returns every field."""

    permission_classes = [IsSuperuserOrReadOnly]

    @swagger_auto_schema(
        request_body=UserUpdateSerializer,
        responses={
            200: "User updated.",
            400: "email_taken, superuser_role: a superuser is always an Admin, or "
            "own_account: you can't turn yourself off.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Only a superuser can edit users.",
            404: "not_found: User not found.",
            422: "validation_error: Invalid user data or a weak password.",
        },
    )
    def patch(self, request, pk):
        user = UserService.get_user(pk)
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = UserService.update_user(
            user, edited_by=request.user, **serializer.validated_data
        )
        return SuccessResponse(data=UserSerializer(user).data, message="User updated.")


def docs_login_required(view):
    """Show the API docs only to a user who logged in to them, else the docs login."""

    @never_cache  # or the back button still shows the docs after a logout
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user_id = request.session.get("docs_user_id")
        if UserService.get_active_user_by_id(user_id, "docs"):
            return view(request, *args, **kwargs)
        return redirect_to_login(request.get_full_path(), "docs-login")

    return wrapper


@method_decorator([csrf_protect, never_cache], name="dispatch")
class DocsLoginView(RedirectURLMixin, OpenAuthView):
    """Docs login step 1: check the password and send the code."""

    renderer_classes = [DocsLoginRenderer]
    next_page = "api-docs"
    swagger_schema = None

    def get(self, request):
        return Response()  # the renderer fills the page

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        AuthService.request_login(
            email=data["email"], password=data["password"], login="docs"
        )
        # Step 2 reads the email only from here, so it can't be used on its own.
        request.session["docs_login_email"] = data["email"]
        return redirect_to_login(self.get_redirect_url(), "docs-login-verify-otp")

    def get_throttles(self):
        if self.request.method == "GET":
            return []
        return super().get_throttles()


@method_decorator([csrf_protect, never_cache], name="dispatch")
class VerifyDocsLoginOTPView(DocsLoginView):
    """Docs login step 2: check the code and store the user's id in the session.

    The id has its own name there, so a docs login never opens Django admin.
    """

    renderer_classes = [DocsVerifyOTPRenderer]

    def dispatch(self, request, *args, **kwargs):
        if "docs_login_email" not in request.session:
            return redirect("docs-login")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request):
        serializer = VerifyLoginOTPSerializer(
            data={
                "email": request.session["docs_login_email"],
                "otp": request.data.get("otp"),
            }
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = AuthService.verify_login_otp(
            email=data["email"], code=data["otp"], login="docs"
        )
        del request.session["docs_login_email"]
        request.session.cycle_key()  # new session id
        request.session["docs_user_id"] = str(user.pk)
        return redirect(self.get_success_url())


@method_decorator([csrf_protect, never_cache], name="dispatch")
class DocsLogoutView(OpenAuthView):
    """Log out of the API docs."""

    throttle_classes = []
    http_method_names = ["post"]
    swagger_schema = None

    def post(self, request):
        request.session.pop("docs_user_id", None)
        return redirect("docs-login")
