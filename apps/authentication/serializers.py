from django.conf import settings
from rest_framework import serializers

from apps.authentication.choices import RoleChoices

OTP_LENGTH = settings.OTP["LENGTH"]


class LoginSerializer(serializers.Serializer):
    """Login step 1: email and password."""

    email = serializers.EmailField()
    # Not trimmed: a space at the start or end is part of the password.
    password = serializers.CharField(trim_whitespace=False)


class VerifyLoginOTPSerializer(serializers.Serializer):
    """Login step 2: email and the emailed code."""

    email = serializers.EmailField()
    otp = serializers.CharField(min_length=OTP_LENGTH, max_length=OTP_LENGTH)


class RefreshTokenSerializer(serializers.Serializer):
    """The refresh token that gives a new access token."""

    refresh = serializers.CharField()


class ResetPasswordSerializer(serializers.Serializer):
    """Forgot password step 1: the email."""

    email = serializers.EmailField()


class VerifyResetPasswordOTPSerializer(serializers.Serializer):
    """Forgot password step 2: the emailed code and the new password."""

    email = serializers.EmailField()
    otp = serializers.CharField(min_length=OTP_LENGTH, max_length=OTP_LENGTH)
    new_password = serializers.CharField(trim_whitespace=False)


class ChangePasswordSerializer(serializers.Serializer):
    """The current and the new password of the logged-in user."""

    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class UserSummarySerializer(serializers.Serializer):
    """The few user fields shown inside another answer, such as a job."""

    id = serializers.UUIDField()
    email = serializers.EmailField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()


class UserSerializer(serializers.Serializer):
    """How a user is shown, in the users list and after login."""

    id = serializers.UUIDField()
    email = serializers.EmailField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    role = serializers.CharField()
    is_active = serializers.BooleanField()
    last_login = serializers.DateTimeField()
    created_at = serializers.DateTimeField()


class UserCreateSerializer(serializers.Serializer):
    """Validates the data to add a user. Without a password, one is generated."""

    email = serializers.EmailField(max_length=254)
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    role = serializers.ChoiceField(choices=RoleChoices.get_choices())
    new_password = serializers.CharField(
        required=False, allow_blank=True, trim_whitespace=False
    )


class UserUpdateSerializer(UserCreateSerializer):
    """Validates the data to edit a user: nothing is required.

    Use it with partial=True: in form data, an is_active that was not sent would
    otherwise be read as False and turn the user off.
    """

    email = serializers.EmailField(max_length=254, required=False)
    first_name = serializers.CharField(max_length=100, required=False)
    last_name = serializers.CharField(max_length=100, required=False)
    role = serializers.ChoiceField(choices=RoleChoices.get_choices(), required=False)
    is_active = serializers.BooleanField(required=False)


class UserListFilterSerializer(serializers.Serializer):
    """The filters of GET users/. Each name is a User field, plus search.

    Use it with partial=True, so a filter that was not sent is left out.
    """

    search = serializers.CharField(
        required=False, help_text="Search by email, first name or last name."
    )
    role = serializers.ChoiceField(
        required=False,
        choices=RoleChoices.get_choices(),
        help_text="Filter users by role.",
    )
    is_active = serializers.BooleanField(
        required=False, help_text="Filter by active status."
    )
