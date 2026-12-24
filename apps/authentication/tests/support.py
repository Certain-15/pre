"""Small helpers shared by authentication tests."""

from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.utils import timezone

from apps.authentication.choices import OTPPurpose, RoleChoices
from apps.authentication.models import OTPCode, User

TEST_PASSWORD = "Strong-Test-Password-917!"
TEST_NEW_PASSWORD = "Another-Strong-Password-284!"
TEST_OTP = "123456"

ADMIN = RoleChoices.get_value("ADMIN")
PROJECT_MANAGER = RoleChoices.get_value("PROJECT_MANAGER")
CONTRACTOR = RoleChoices.get_value("CONTRACTOR")
LOGIN = OTPPurpose.get_value("LOGIN")
RESET_PASSWORD = OTPPurpose.get_value("RESET_PASSWORD")


def create_user(
    email="admin@example.com",
    password=TEST_PASSWORD,
    role=ADMIN,
    first_name="Test",
    last_name="User",
    **extra_fields,
):
    """Create a user using the project's custom manager."""

    return User.objects.create_user(
        email=email,
        first_name=first_name,
        last_name=last_name,
        password=password,
        role=role,
        **extra_fields,
    )


def create_otp(
    user,
    code=TEST_OTP,
    purpose=LOGIN,
    expires_at=None,
    attempts=0,
    used_at=None,
):
    """Create a valid OTP fixture with a real Django password hash."""

    return OTPCode.objects.create(
        user=user,
        purpose=purpose,
        code_hash=make_password(code),
        expires_at=expires_at or timezone.now() + timedelta(minutes=5),
        attempts=attempts,
        used_at=used_at,
    )


def assert_error_response(test_case, response, status_code, code):
    """Assert the common API error envelope and return its JSON body."""

    body = response.json()
    test_case.assertEqual(response.status_code, status_code)
    test_case.assertNotIn("data", body)
    test_case.assertEqual(body["status"]["code"], status_code)
    test_case.assertEqual(body["error"]["code"], code)
    return body
