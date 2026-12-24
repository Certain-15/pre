from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.authentication.tests.support import TEST_PASSWORD, create_user

LOGIN = "/api/v1/auth/login/"
RESET = "/api/v1/auth/reset-password/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LimitTests(TestCase):
    """The real limits of the pages that are open before login."""

    def setUp(self):
        cache.clear()
        self.ana = create_user(email="ana@example.com")
        self.bob = create_user(email="bob@example.com")

    def post(self, url, email, ip="10.0.0.1", **data):
        response = self.client.post(
            url,
            {"email": email, **data},
            content_type="application/json",
            REMOTE_ADDR=ip,
        )
        return response.status_code

    def test_users_behind_one_ip_do_not_block_each_other(self):
        self.assertEqual(self.post(LOGIN, self.ana.email, password="typo"), 400)
        self.assertEqual(self.post(LOGIN, self.ana.email, password=TEST_PASSWORD), 200)
        self.assertEqual(self.post(LOGIN, self.bob.email, password=TEST_PASSWORD), 200)

    def test_one_email_is_limited_from_any_ip_and_in_any_letter_case(self):
        self.assertEqual(self.post(RESET, "ana@example.com", ip="10.0.0.1"), 200)
        self.assertEqual(self.post(RESET, " ANA@example.com", ip="10.0.0.2"), 429)
        self.assertEqual(self.post(RESET, "bob@example.com", ip="10.0.0.2"), 200)
        self.assertEqual(len(mail.outbox), 2)

    def test_one_ip_is_limited_for_any_number_of_emails(self):
        codes = [self.post(RESET, f"user{n}@example.com") for n in range(61)]
        self.assertEqual(codes, [200] * 60 + [429])
        self.assertEqual(self.post(RESET, self.ana.email, ip="10.0.0.2"), 200)

    def test_django_admin_login_is_limited_by_ip(self):
        for number in range(61):
            response = self.client.post(
                "/admin/login/",
                {"username": f"user{number}@example.com", "password": "wrong"},
            )
        self.assertContains(response, "Too many attempts. Try again in a minute.")

    def test_a_body_that_is_not_an_object_answers_422(self):
        for body in ([], '"text"', 5, {"email": {"a": 1}}):
            with self.subTest(body=body):
                response = self.client.post(LOGIN, body, "application/json")
                self.assertEqual(response.status_code, 422)
