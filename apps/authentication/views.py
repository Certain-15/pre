from drf_yasg.utils import swagger_auto_schema
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle

from apps.authentication.permissions import IsAdmin
from apps.authentication.serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    RefreshTokenSerializer,
    ResetPasswordConfirmSerializer,
    ResetPasswordSerializer,
    UserListFilterSerializer,
    UserSerializer,
)
from apps.authentication.services import AuthService, PasswordService, UserService
from apps.base.pagination import ALL_ROWS_PARAMETER, PAGING_PARAMETERS
from apps.base.responses import PaginatedResponse, SuccessResponse
from apps.base.views import CustomAPIView


class OpenAuthView(CustomAPIView):
    """Base for the APIs used before login: no token needed, limited per IP."""

    # Empty on purpose: an old token left in the header must not turn a login into 401.
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class LoginView(OpenAuthView):
    """Check the email and password and return the tokens and the user."""

    @swagger_auto_schema(
        request_body=LoginSerializer,
        responses={
            200: "Logged in. Returns access, refresh and user details.",
            400: "wrong_login: Wrong email or password.",
            422: "validation_error: Invalid email or password fields.",
            429: "login_blocked or throttled.",
        },
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = AuthService.login(email=data["email"], password=data["password"])
        tokens = AuthService.issue_jwt_tokens(user)
        return SuccessResponse(
            data={**tokens, "user": UserSerializer(user).data},
            message="Logged in.",
        )


class RefreshTokenView(OpenAuthView):
    """Exchange a valid refresh token for a new access token."""

    @swagger_auto_schema(
        request_body=RefreshTokenSerializer,
        responses={
            200: "Token refreshed. Returns a new access token.",
            401: "token_not_valid: The refresh token is wrong or expired.",
            422: "validation_error: Invalid refresh token field.",
            429: "throttled: Too many requests from this IP.",
        },
    )
    def post(self, request):
        serializer = RefreshTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tokens = AuthService.refresh_access_token(
            refresh_token=serializer.validated_data["refresh"]
        )
        return SuccessResponse(data=tokens, message="Token refreshed.")


class ResetPasswordView(OpenAuthView):
    """Request a password reset OTP for an email address."""

    @swagger_auto_schema(
        request_body=ResetPasswordSerializer,
        responses={
            200: "Generic response returned regardless of whether the email exists.",
            422: "validation_error: Invalid email field.",
            429: "throttled: Too many requests from this IP.",
        },
    )
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        PasswordService.send_password_reset_otp(
            email=serializer.validated_data["email"]
        )
        return SuccessResponse(
            message="If the email exists, a reset code will be sent."
        )


class ResetPasswordConfirmView(OpenAuthView):
    """Confirm a password reset using an email, OTP code and new password."""

    @swagger_auto_schema(
        request_body=ResetPasswordConfirmSerializer,
        responses={
            200: "Password has been reset.",
            400: "otp_wrong, otp_expired or otp_locked.",
            422: "validation_error: Invalid input or weak password.",
            429: "throttled: Too many requests from this IP.",
        },
    )
    def post(self, request):
        serializer = ResetPasswordConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        PasswordService.reset_password_with_otp(
            email=data["email"],
            otp_code=data["otp"],
            new_password=data["new_password"],
        )
        return SuccessResponse(message="Password has been reset.")


class ChangePasswordView(CustomAPIView):
    """Change the password of the currently authenticated user."""

    @swagger_auto_schema(
        request_body=ChangePasswordSerializer,
        responses={
            200: "Password changed.",
            400: "wrong_password: Current password is incorrect.",
            401: "not_authenticated: Authentication required.",
            422: "validation_error: Invalid input or weak password.",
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
        return SuccessResponse(message="Password changed.")


class UserListView(CustomAPIView):
    """List the users, newest first, with search and filters."""

    permission_classes = [IsAdmin]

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
