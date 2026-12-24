import re
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.models import User
from apps.authentication.tests.support import (
    ADMIN,
    CONTRACTOR,
    PROJECT_MANAGER,
    TEST_NEW_PASSWORD,
    TEST_PASSWORD,
    assert_error_response,
    create_user,
)

URL = "/api/v1/auth/users/"
SEND = "django.core.mail.backends.locmem.EmailBackend.send_messages"


class UsersAPITests(TestCase):
    """A superuser adds and edits users through the API."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(
            email="root@example.com", is_staff=True, is_superuser=True
        )
        cls.admin = create_user(email="admin@example.com")
        cls.new_user = {
            "email": "Ana@Example.com",
            "first_name": "Ana",
            "last_name": "Lopez",
            "role": ADMIN,
        }

    def setUp(self):
        self.client.force_authenticate(self.superuser)

    def edit(self, user, **data):
        return self.client.patch(f"{URL}{user.pk}/", data, format="json")

    def test_new_user_gets_the_given_or_a_generated_password_by_email(self):
        for sent in (
            {"email": "Ana1@Example.com"},
            {"email": "Ana2@Example.com", "new_password": ""},
            {"email": "Ana3@Example.com", "new_password": TEST_PASSWORD},
        ):
            with self.subTest(sent=sent):
                mail.outbox.clear()
                response = self.client.post(
                    URL,
                    {**self.new_user, **sent, "is_superuser": True, "is_staff": True},
                    format="json",
                )
                self.assertEqual(response.status_code, 201)
                self.assertTrue(response.json()["data"]["email_sent"])

                [email] = mail.outbox
                self.assertEqual(email.to, [sent["email"].lower()])
                password = re.search(r"Password: (\S+)", email.body)[1]
                if sent.get("new_password"):
                    self.assertEqual(password, TEST_PASSWORD)
                self.assertNotContains(response, password, status_code=201)

                user = User.objects.get(email=sent["email"].lower())
                self.assertTrue(user.check_password(password))
                self.assertFalse(user.is_staff or user.is_superuser)

    def test_a_failed_email_keeps_the_user_and_says_so(self):
        with (
            patch(SEND, side_effect=SMTPException),
            self.assertLogs("apps.notifications", "ERROR"),
        ):
            response = self.client.post(URL, self.new_user, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["data"]["email_sent"])
        self.assertTrue(User.objects.filter(email="ana@example.com").exists())

    def test_refuses_a_weak_password_and_a_taken_email(self):
        weak = {**self.new_user, "new_password": "12345678"}
        response = self.client.post(URL, weak, format="json")
        body = assert_error_response(self, response, 422, "validation_error")
        self.assertIn("new_password", body["error"]["fields"])

        taken = {**self.new_user, "email": "ADMIN@example.com"}
        response = self.client.post(URL, taken, format="json")
        assert_error_response(self, response, 400, "email_taken")
        self.assertEqual(mail.outbox, [])

    def test_the_database_refuses_an_email_that_is_not_lowercase(self):
        users = User.objects.filter(pk=self.admin.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            users.update(email="Admin@example.com")

    def test_edit_refuses_a_taken_email(self):
        response = self.edit(self.admin, email="ROOT@example.com")
        assert_error_response(self, response, 400, "email_taken")

    def test_edit_saves_only_the_sent_fields(self):
        response = self.edit(
            self.admin,
            first_name="Eva",
            is_active=False,
            is_superuser=True,
            is_staff=True,
        )
        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.first_name, "Eva")
        self.assertFalse(self.admin.is_active)
        self.assertFalse(self.admin.is_superuser or self.admin.is_staff)
        self.assertEqual(self.admin.last_name, "User")
        self.assertTrue(self.admin.check_password(TEST_PASSWORD))

        self.edit(self.admin, new_password=TEST_NEW_PASSWORD)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(TEST_NEW_PASSWORD))

    def test_own_email_can_change_but_not_own_role_or_active(self):
        for change, code in (
            ({"role": CONTRACTOR}, "superuser_role"),
            ({"is_active": False}, "own_account"),
        ):
            with self.subTest(change=change):
                response = self.edit(self.superuser, email="new@example.com", **change)
                assert_error_response(self, response, 400, code)
        self.superuser.refresh_from_db()
        self.assertEqual(self.superuser.email, "root@example.com")

        response = self.edit(self.superuser, email="new@example.com", role=ADMIN)
        self.assertEqual(response.status_code, 200)
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_superuser and self.superuser.is_staff)

    def test_other_admins_can_only_read(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(URL).status_code, 200)
        for response in (
            self.client.post(URL, self.new_user, format="json"),
            self.edit(self.admin, first_name="Eva"),
            self.edit(self.superuser, new_password=TEST_NEW_PASSWORD),
        ):
            assert_error_response(self, response, 403, "permission_denied")

    def test_other_roles_can_not_read_the_users(self):
        for role in (PROJECT_MANAGER, CONTRACTOR):
            with self.subTest(role=role):
                user = create_user(email=f"{role}@example.com", role=role)
                self.client.force_authenticate(user)
                response = self.client.get(URL)
                assert_error_response(self, response, 403, "permission_denied")

    def test_list_runs_two_queries_for_any_number_of_users(self):
        for number in range(20):
            create_user(email=f"user{number}@example.com")
        with self.assertNumQueries(2):  # the count and the page
            self.client.get(URL)
