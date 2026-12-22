from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.authentication.choices import OTPPurposeChoices, RoleChoices
from apps.authentication.models import OTPCode, User
from apps.authentication.services import (
    AuthService,
    LoginBlockService,
    OTPService,
    PasswordService,
)
from apps.base.exceptions import CustomException

LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "auth-tests",
    }
}


@override_settings(CACHES=LOCMEM_CACHE)
class UserModelAndManagerTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = "StrongPass!987"

    def test_create_user_normalizes_email_and_hashes_password(self):
        user = User.objects.create_user(
            email="  Alice@Example.COM ",
            first_name=" Alice ",
            last_name=" Smith ",
            password=self.password,
            role=RoleChoices.get_value("CONTRACTOR"),
        )
        self.assertEqual(user.email, "alice@example.com")
        self.assertEqual(user.first_name, "Alice")
        self.assertEqual(user.last_name, "Smith")
        self.assertNotEqual(user.password, self.password)
        self.assertTrue(user.check_password(self.password))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_superuser_assigns_admin_role(self):
        admin = User.objects.create_superuser(
            email="Admin@Example.com",
            first_name="Super",
            last_name="Admin",
            password=self.password,
        )
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertEqual(admin.role, RoleChoices.get_value("ADMIN"))

    def test_email_uniqueness_is_case_insensitive(self):
        User.objects.create_user(
            email="dup@example.com",
            first_name="One",
            last_name="User",
            password=self.password,
            role=RoleChoices.get_value("CONTRACTOR"),
        )
        with self.assertRaises(IntegrityError):
            User.objects.create_user(
                email="DUP@example.com",
                first_name="Two",
                last_name="User",
                password=self.password,
                role=RoleChoices.get_value("CONTRACTOR"),
            )

    def test_soft_deleted_user_hidden_and_cannot_authenticate(self):
        user = User.objects.create_user(
            email="soft@example.com",
            first_name="Soft",
            last_name="Deleted",
            password=self.password,
            role=RoleChoices.get_value("CONTRACTOR"),
        )
        user.delete()
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertTrue(User.all_objects.filter(pk=user.pk).exists())
        self.assertIsNone(
            authenticate(email="soft@example.com", password=self.password)
        )


@override_settings(CACHES=LOCMEM_CACHE)
class AuthLoginAndBlockTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.password = "StrongPass!987"
        self.user = User.objects.create_user(
            email="user@example.com",
            first_name="Jane",
            last_name="Doe",
            password=self.password,
            role=RoleChoices.get_value("ADMIN"),
        )
        self.inactive_user = User.objects.create_user(
            email="inactive@example.com",
            first_name="Off",
            last_name="Line",
            password=self.password,
            role=RoleChoices.get_value("CONTRACTOR"),
            is_active=False,
        )
        self.login_url = reverse("login")

    def test_successful_login_returns_tokens_and_user(self):
        res = self.client.post(
            self.login_url,
            {"email": "USER@Example.com", "password": self.password},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"]["code"], 200)
        self.assertEqual(res.data["status"]["message"], "Logged in.")
        self.assertIn("access", res.data["data"])
        self.assertIn("refresh", res.data["data"])
        self.assertEqual(res.data["data"]["user"]["email"], "user@example.com")
        self.assertNotIn("password", res.data["data"]["user"])
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.last_login)

    def test_wrong_email_wrong_password_and_inactive_user_return_same_error(self):
        unknown = self.client.post(
            self.login_url,
            {"email": "nobody@example.com", "password": "wrong"},
            format="json",
        )
        wrong_pw = self.client.post(
            self.login_url,
            {"email": "user@example.com", "password": "wrong"},
            format="json",
        )
        inactive = self.client.post(
            self.login_url,
            {"email": "inactive@example.com", "password": self.password},
            format="json",
        )
        for res in (unknown, wrong_pw, inactive):
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.data["error"]["code"], "wrong_login")
            self.assertEqual(res.data["status"]["message"], "Wrong email or password.")

    def test_fifth_failed_login_blocks_email_and_expires(self):
        for _ in range(5):
            with self.assertRaises(CustomException) as ctx:
                AuthService.login("user@example.com", "wrong")
            self.assertEqual(ctx.exception.code, "wrong_login")

        with self.assertRaises(CustomException) as ctx:
            AuthService.login("USER@example.com", self.password)
        self.assertEqual(ctx.exception.code, "login_blocked")
        self.assertEqual(ctx.exception.status_code, 429)

        # Simulate block expiration in cache.
        cache.delete(LoginBlockService._cache_key("user@example.com"))
        logged_in = AuthService.login("user@example.com", self.password)
        self.assertEqual(logged_in.pk, self.user.pk)

    def test_successful_login_clears_failed_attempts(self):
        for _ in range(3):
            LoginBlockService.record_failed_login("user@example.com")
        AuthService.login("user@example.com", self.password)
        self.assertEqual(
            cache.get(LoginBlockService._cache_key("user@example.com")), None
        )

    def test_login_api_rate_limited_to_5_per_minute(self):
        for _ in range(5):
            res = self.client.post(
                self.login_url,
                {"email": "nobody@example.com", "password": "bad"},
                format="json",
            )
            self.assertEqual(res.status_code, 400)
        res = self.client.post(
            self.login_url,
            {"email": "nobody@example.com", "password": "bad"},
            format="json",
        )
        self.assertEqual(res.status_code, 429)
        self.assertEqual(res.data["error"]["code"], "throttled")

    def test_old_invalid_token_does_not_block_login(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid-old-token")
        res = self.client.post(
            self.login_url,
            {"email": "user@example.com", "password": self.password},
            format="json",
        )
        self.assertEqual(res.status_code, 200)


@override_settings(CACHES=LOCMEM_CACHE)
class PermissionsAndUserListTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = "StrongPass!987"
        self.admin = User.objects.create_user(
            email="admin@example.com",
            first_name="Ana",
            last_name="Boss",
            password=self.password,
            role=RoleChoices.get_value("ADMIN"),
        )
        self.pm = User.objects.create_user(
            email="pm@example.com",
            first_name="Paul",
            last_name="Manager",
            password=self.password,
            role=RoleChoices.get_value("PROJECT_MANAGER"),
        )
        self.contractor = User.objects.create_user(
            email="con@example.com",
            first_name="Carl",
            last_name="Printer",
            password=self.password,
            role=RoleChoices.get_value("CONTRACTOR"),
            is_active=False,
        )
        self.users_url = reverse("users")

    def auth_client(self, user):
        client = APIClient()
        token = RefreshToken.for_user(user).access_token
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client

    def test_unauthenticated_denied(self):
        res = APIClient().get(self.users_url)
        self.assertEqual(res.status_code, 401)

    def test_non_admin_and_inactive_denied(self):
        for user in (self.pm, self.contractor):
            res = self.auth_client(user).get(self.users_url)
            self.assertIn(res.status_code, (401, 403))

        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])
        res = self.auth_client(self.admin).get(self.users_url)
        self.assertIn(res.status_code, (401, 403))

    def test_admin_can_list_search_filter_and_paginate_users(self):
        client = self.auth_client(self.admin)

        res = client.get(self.users_url, {"limit": 2, "offset": 0})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data["data"]), 2)
        self.assertEqual(res.data["pagination"]["count"], 3)

        res_all = client.get(self.users_url, {"pagination": "false"})
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(len(res_all.data["data"]), 3)
        self.assertIsNone(res_all.data["pagination"])

        # Case-insensitive search by email, first name, last name
        for term, expected_email in (
            ("BOSS", "admin@example.com"),
            ("paul", "pm@example.com"),
            ("PRINT", "con@example.com"),
            ("CON@", "con@example.com"),
        ):
            r = client.get(self.users_url, {"search": term})
            self.assertEqual([u["email"] for u in r.data["data"]], [expected_email])

        by_role = client.get(self.users_url, {"role": "project_manager"})
        self.assertEqual([u["email"] for u in by_role.data["data"]], ["pm@example.com"])

        by_active = client.get(self.users_url, {"is_active": "false"})
        self.assertEqual(
            [u["email"] for u in by_active.data["data"]], ["con@example.com"]
        )


@override_settings(CACHES=LOCMEM_CACHE)
class OTPAndPasswordTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = "StrongPass!987"
        self.new_password = "AnotherStrongPass!123"
        self.user = User.objects.create_user(
            email="reset@example.com",
            first_name="Reset",
            last_name="User",
            password=self.password,
            role=RoleChoices.get_value("CONTRACTOR"),
        )
        self.purpose = OTPPurposeChoices.get_value("RESET_PASSWORD")

    def test_otp_is_hashed_and_new_otp_invalidates_previous(self):
        otp1, code1 = OTPService.create_otp(self.user, self.purpose)
        self.assertNotEqual(otp1.code_hash, code1)
        self.assertTrue(check_password(code1, otp1.code_hash))

        otp2, code2 = OTPService.create_otp(self.user, self.purpose)
        otp1.refresh_from_db()
        self.assertIsNotNone(otp1.used_at)
        self.assertIsNone(otp2.used_at)

        verified = OTPService.verify_otp(self.user, self.purpose, code2)
        self.assertEqual(verified.pk, otp2.pk)
        verified.refresh_from_db()
        self.assertIsNotNone(verified.used_at)

        # Used OTP cannot be reused.
        with self.assertRaises(CustomException) as ctx:
            OTPService.verify_otp(self.user, self.purpose, code2)
        self.assertEqual(ctx.exception.code, "otp_wrong")

    def test_otp_expired_and_locked_handling(self):
        otp, code = OTPService.create_otp(self.user, self.purpose)
        otp.expires_at = timezone.now() - timedelta(minutes=1)
        otp.save(update_fields=["expires_at"])

        with self.assertRaises(CustomException) as ctx:
            OTPService.verify_otp(self.user, self.purpose, code)
        self.assertEqual(ctx.exception.code, "otp_expired")

        # Fresh OTP tested for max attempts locking.
        otp2, _ = OTPService.create_otp(self.user, self.purpose)
        for _ in range(5):
            with self.assertRaises(CustomException) as ctx:
                OTPService.verify_otp(self.user, self.purpose, "000000")
            self.assertEqual(ctx.exception.code, "otp_wrong")

        with self.assertRaises(CustomException) as ctx:
            OTPService.verify_otp(self.user, self.purpose, "000000")
        self.assertEqual(ctx.exception.code, "otp_locked")
        otp2.refresh_from_db()
        self.assertEqual(otp2.attempts, 5)

    def test_password_reset_flow_and_notification_hook_mocked(self):
        client = APIClient()
        with patch.object(PasswordService, "_dispatch_reset_otp_notification") as hook:
            res = client.post(
                reverse("reset-password"),
                {"email": "reset@example.com"},
                format="json",
            )
            self.assertEqual(res.status_code, 200)
            hook.assert_called_once()
            raw_code = hook.call_args[0][1]

        # Unknown email returns same generic 200 and does not call hook.
        with patch.object(PasswordService, "_dispatch_reset_otp_notification") as hook:
            res_unknown = client.post(
                reverse("reset-password"),
                {"email": "missing@example.com"},
                format="json",
            )
            self.assertEqual(res_unknown.status_code, 200)
            hook.assert_not_called()

        # Weak password returns 422 and does not burn OTP.
        weak_res = client.post(
            reverse("reset-password-confirm"),
            {
                "email": "reset@example.com",
                "otp": raw_code,
                "new_password": "123",
            },
            format="json",
        )
        self.assertEqual(weak_res.status_code, 422)
        self.assertEqual(weak_res.data["error"]["code"], "validation_error")

        # Valid confirmation resets password.
        ok_res = client.post(
            reverse("reset-password-confirm"),
            {
                "email": "reset@example.com",
                "otp": raw_code,
                "new_password": self.new_password,
            },
            format="json",
        )
        self.assertEqual(ok_res.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))

    def test_change_password_and_refresh_token_endpoints(self):
        client = APIClient()
        url = reverse("change-password")

        # Unauthenticated rejected.
        self.assertEqual(
            client.post(
                url,
                {"current_password": self.password, "new_password": self.new_password},
                format="json",
            ).status_code,
            401,
        )

        tokens = AuthService.issue_jwt_tokens(self.user)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        wrong_curr = client.post(
            url,
            {"current_password": "wrong", "new_password": self.new_password},
            format="json",
        )
        self.assertEqual(wrong_curr.status_code, 400)
        self.assertEqual(wrong_curr.data["error"]["code"], "wrong_password")

        ok = client.post(
            url,
            {"current_password": self.password, "new_password": self.new_password},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))

        # Token refresh works and invalid refresh returns 401 token_not_valid.
        refresh_client = APIClient()
        ref_ok = refresh_client.post(
            reverse("token-refresh"), {"refresh": tokens["refresh"]}, format="json"
        )
        self.assertEqual(ref_ok.status_code, 200)
        self.assertIn("access", ref_ok.data["data"])

        ref_bad = refresh_client.post(
            reverse("token-refresh"), {"refresh": "bad-token"}, format="json"
        )
        self.assertEqual(ref_bad.status_code, 401)
        self.assertEqual(ref_bad.data["error"]["code"], "token_not_valid")

    def test_swagger_docs_accessible(self):
        res = APIClient().get(reverse("api-docs"))
        self.assertEqual(res.status_code, 200)
