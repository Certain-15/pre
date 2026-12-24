from django.test import TestCase, override_settings

from apps.authentication.models import OTPCode
from apps.authentication.services import AuthService
from apps.authentication.tests.support import (
    TEST_NEW_PASSWORD,
    TEST_OTP,
    TEST_PASSWORD,
    assert_error_response,
    create_otp,
    create_user,
)

VERIFY_RESET = "/api/v1/auth/reset-password/verify-otp/"
CHANGE_PASSWORD = "/api/v1/auth/change-password/"
REFRESH = "/api/v1/auth/token/refresh/"
USERS = "/api/v1/auth/users/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class PasswordChangeTests(TestCase):
    """A reset code survives a weak password, and a new password ends old logins."""

    def setUp(self):
        self.user = create_user(email="ana@example.com")
        self.tokens = AuthService.issue_jwt_tokens(self.user)

    def reset_password(self, email, new_password):
        data = {"email": email, "otp": TEST_OTP, "new_password": new_password}
        return self.client.post(VERIFY_RESET, data)

    def get_users(self, access):
        return self.client.get(USERS, headers={"Authorization": f"Bearer {access}"})

    def assert_old_tokens_are_refused(self):
        self.assertEqual(self.get_users(self.tokens["access"]).status_code, 401)
        response = self.client.post(REFRESH, {"refresh": self.tokens["refresh"]})
        assert_error_response(self, response, 401, "token_not_valid")

    def test_weak_password_does_not_use_up_the_reset_code(self):
        create_otp(self.user, purpose="reset_password")
        # The same answer for an email that does not exist.
        for email in (self.user.email, "nobody@example.com"):
            for weak in ("password", email):
                with self.subTest(email=email, weak=weak):
                    response = self.reset_password(email, weak)
                    assert_error_response(self, response, 422, "validation_error")

        response = self.reset_password(self.user.email, TEST_NEW_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(OTPCode.objects.get().used_at)

    def test_tokens_work_until_the_password_changes(self):
        self.assertEqual(self.get_users(self.tokens["access"]).status_code, 200)
        response = self.client.post(REFRESH, {"refresh": self.tokens["refresh"]})
        access = response.json()["data"]["access"]
        self.assertEqual(self.get_users(access).status_code, 200)

    def test_reset_password_ends_old_logins(self):
        create_otp(self.user, purpose="reset_password")
        self.reset_password(self.user.email, TEST_NEW_PASSWORD)
        self.assert_old_tokens_are_refused()

    def test_change_password_ends_old_logins(self):
        response = self.client.post(
            CHANGE_PASSWORD,
            {"current_password": TEST_PASSWORD, "new_password": TEST_NEW_PASSWORD},
            headers={"Authorization": f"Bearer {self.tokens['access']}"},
        )
        self.assertEqual(response.status_code, 200)
        self.assert_old_tokens_are_refused()
