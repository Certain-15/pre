from rest_framework import serializers

from apps.authentication.choices import RoleChoices


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    # Not trimmed: a space at the start or end is part of the password.
    password = serializers.CharField(trim_whitespace=False)


class RefreshTokenSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()


class ResetPasswordConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=20)
    new_password = serializers.CharField(trim_whitespace=False)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class UserSerializer(serializers.Serializer):
    """How a user is shown, in the users list and after login."""

    id = serializers.UUIDField(read_only=True)
    email = serializers.EmailField(read_only=True)
    first_name = serializers.CharField(read_only=True)
    last_name = serializers.CharField(read_only=True)
    role = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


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
