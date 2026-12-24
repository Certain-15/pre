import re
from smtplib import SMTPException
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.throttling import ScopedRateThrottle

from apps.authentication.choices import RoleChoices
from apps.authentication.models import OTPCode
from apps.authentication.tests.support import (
    CONTRACTOR,
    TEST_PASSWORD,
    assert_error_response,
    create_user,
)

API_LOGIN = "/api/v1/auth/login/"
API_CODE = "/api/v1/auth/login/verify-otp/"
ADMIN_LOGIN = "/admin/login/"
ADMIN_CODE = "/admin/login/verify-otp/"
DOCS_LOGIN = "/api/docs/login/"
DOCS_CODE = "/api/docs/login/verify-otp/"


@patch.object(
    ScopedRateThrottle,
    "THROTTLE_RATES",
    {"auth": "1000/min", "otp": "1000/min", "app": "1000/min"},
)
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LoginCodeTests(TestCase):
    """The password alone logs nobody in: API, Django admin and docs."""

    def setUp(self):
        cache.clear()
        self.superuser = create_user(
            email="root@example.com", is_staff=True, is_superuser=True
        )
        self.admin = create_user(email="admin@example.com")
        self.contractor = create_user(email="contractor@example.com", role=CONTRACTOR)

    def send_password(self, url, user, password=TEST_PASSWORD, **data):
        name = "username" if url.startswith(ADMIN_LOGIN) else "email"
        return self.client.post(url, {name: user.email, "password": password, **data})

    def get_emailed_code(self):
        return re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()

    def is_in_admin(self):
        return self.client.get("/admin/").status_code == 200

    def is_in_docs(self):
        return self.client.get("/api/docs/").status_code == 200

    def test_api_gives_tokens_only_after_the_code(self):
        response = self.send_password(API_LOGIN, self.superuser)
        self.assertEqual(response.json()["data"], {"expires_in": 300})

        data = {"email": self.superuser.email, "otp": self.get_emailed_code()}
        tokens = self.client.post(API_CODE, data).json()["data"]
        self.assertEqual(set(tokens), {"access", "refresh", "user"})

    def test_every_role_logs_in_to_the_api_with_a_code(self):
        for role, _ in RoleChoices.get_choices():
            with self.subTest(role=role):
                user = create_user(email=f"{role}@roles.example.com", role=role)
                self.send_password(API_LOGIN, user)
                data = {"email": user.email, "otp": self.get_emailed_code()}
                response = self.client.post(API_CODE, data)
                self.assertEqual(response.json()["data"]["user"]["role"], role)

    def test_admin_lets_in_only_after_the_code(self):
        url = "/admin/authentication/user/"
        response = self.send_password(ADMIN_LOGIN, self.superuser, next=url)
        self.assertRedirects(response, f"{ADMIN_CODE}?next={url}")
        self.assertFalse(self.is_in_admin())

        response = self.client.post(ADMIN_CODE, {"otp": "wrong"})
        self.assertContains(response, "Wrong code.")
        self.assertFalse(self.is_in_admin())

        data = {"otp": self.get_emailed_code(), "next": url}
        self.assertRedirects(self.client.post(ADMIN_CODE, data), url)
        self.assertNotIn("admin_login_email", self.client.session)

    def test_docs_let_in_only_after_the_code(self):
        response = self.send_password(DOCS_LOGIN, self.admin, next="/api/docs/")
        self.assertRedirects(response, f"{DOCS_CODE}?next=/api/docs/")
        self.assertFalse(self.is_in_docs())

        response = self.client.post(DOCS_CODE, {"otp": "000"})
        self.assertEqual(response.status_code, 422)
        self.assertFalse(self.is_in_docs())

        old_session_key = self.client.session.session_key
        data = {"otp": self.get_emailed_code(), "next": "/api/docs/"}
        self.assertRedirects(self.client.post(DOCS_CODE, data), "/api/docs/")
        self.assertNotEqual(self.client.session.session_key, old_session_key)
        self.assertNotIn("docs_login_email", self.client.session)

    def test_an_admin_can_log_in_to_the_docs(self):
        self.send_password(DOCS_LOGIN, self.admin)
        self.client.post(DOCS_CODE, {"otp": self.get_emailed_code()})
        self.assertTrue(self.is_in_docs())
        self.assertFalse(self.is_in_admin())

    def test_code_page_needs_the_password_step(self):
        for code_url, login_url in ((ADMIN_CODE, ADMIN_LOGIN), (DOCS_CODE, DOCS_LOGIN)):
            with self.subTest(url=code_url):
                self.assertRedirects(self.client.get(code_url), login_url)
                data = {"email": self.superuser.email, "otp": "123456"}
                self.assertRedirects(self.client.post(code_url, data), login_url)

    def test_login_never_redirects_to_another_site(self):
        for login_url, code_url, user, home in (
            (ADMIN_LOGIN, ADMIN_CODE, self.superuser, "/admin/"),
            (DOCS_LOGIN, DOCS_CODE, self.admin, "/api/docs/"),
        ):
            with self.subTest(url=login_url):
                response = self.send_password(login_url, user, next="https://evil.test")
                self.assertRedirects(response, f"{code_url}?next=")
                data = {"otp": self.get_emailed_code(), "next": "https://evil.test"}
                self.assertRedirects(self.client.post(code_url, data), home)

    def test_no_code_is_sent_to_who_may_not_use_the_login(self):
        no_access = create_user(email="no-access@example.com", is_superuser=True)
        refused = "Only superusers with Django admin access can sign in."
        for url, user, password, text in (
            (ADMIN_LOGIN, self.admin, TEST_PASSWORD, refused),
            (ADMIN_LOGIN, no_access, TEST_PASSWORD, refused),
            (ADMIN_LOGIN, self.contractor, TEST_PASSWORD, "Wrong email or password."),
            (ADMIN_LOGIN, self.superuser, "wrong", "Wrong email or password."),
            (DOCS_LOGIN, self.contractor, TEST_PASSWORD, "Wrong email or password."),
        ):
            with self.subTest(url=url, user=user.email):
                response = self.send_password(url, user, password)
                self.assertContains(response, text, status_code=response.status_code)
        self.assertEqual(mail.outbox, [])

    def test_email_goes_only_to_the_user_and_the_code_is_stored_hashed(self):
        self.send_password(API_LOGIN, self.superuser)

        email, code = mail.outbox[0], self.get_emailed_code()
        self.assertEqual(email.recipients(), [self.superuser.email])
        self.assertEqual(email.subject, "Your login code")
        self.assertIn("5 minutes", email.body)
        self.assertIn(code, email.alternatives[0].content)
        self.assertNotIn(code, OTPCode.objects.get().code_hash)

    def test_nobody_gets_in_when_the_email_fails(self):
        with patch.object(
            mail.backends.locmem.EmailBackend,
            "send_messages",
            side_effect=SMTPException,
        ):
            response = self.send_password(API_LOGIN, self.superuser)
            assert_error_response(self, response, 503, "external_service_error")
            for url, user in (
                (ADMIN_LOGIN, self.superuser),
                (DOCS_LOGIN, self.admin),
            ):
                response = self.send_password(url, user)
                text = "Service unavailable. Please try again."
                self.assertContains(response, text, status_code=response.status_code)
            # The same answer as for an unknown email.
            url = "/api/v1/auth/reset-password/"
            response = self.client.post(url, {"email": self.superuser.email})
            self.assertEqual(response.status_code, 200)
        self.assertFalse(self.is_in_admin() or self.is_in_docs())

    def test_codes_can_not_be_asked_for_without_end(self):
        for _ in range(settings.LOGIN_BLOCK["MAX_FAILURES"]):
            self.send_password(ADMIN_LOGIN, self.superuser)
        response = self.send_password(ADMIN_LOGIN, self.superuser)
        self.assertContains(response, "Too many attempts.")
        self.assertEqual(len(mail.outbox), settings.LOGIN_BLOCK["MAX_FAILURES"])

    def test_right_code_clears_the_block(self):
        for _ in range(settings.LOGIN_BLOCK["MAX_FAILURES"] - 1):
            self.send_password(ADMIN_LOGIN, self.superuser, "wrong")
        self.send_password(ADMIN_LOGIN, self.superuser)
        self.client.post(ADMIN_CODE, {"otp": self.get_emailed_code()})
        self.assertTrue(self.is_in_admin())

        self.client.logout()
        response = self.send_password(ADMIN_LOGIN, self.superuser)
        self.assertRedirects(response, f"{ADMIN_CODE}?next=")
