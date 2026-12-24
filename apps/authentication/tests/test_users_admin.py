from smtplib import SMTPException
from unittest.mock import patch

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.authentication.models import User
from apps.authentication.tests.support import (
    ADMIN,
    CONTRACTOR,
    TEST_NEW_PASSWORD,
    TEST_PASSWORD,
    create_user,
)

LIST_URL = "/admin/authentication/user/"
ADD_URL = "/admin/authentication/user/add/"
SEND = "django.core.mail.backends.locmem.EmailBackend.send_messages"


def change_url(user):
    return reverse("admin:authentication_user_change", args=[user.pk])


class UserAdminTests(TestCase):
    """The users page of Django admin."""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(
            email="root@example.com", is_staff=True, is_superuser=True
        )
        cls.contractor = create_user(email="contractor@example.com", role=CONTRACTOR)

    def setUp(self):
        self.client.force_login(self.superuser)

    def form_data(self, **changes):
        return {
            "email": "contractor@example.com",
            "first_name": "Test",
            "last_name": "User",
            "role": CONTRACTOR,
            "is_active": "on",
            "is_staff": "on",
            "new_password": "",
            **changes,
        }

    def assert_form_error(self, response, field, text):
        self.assertEqual(response.status_code, 200)
        errors = response.context["adminform"].form.errors
        self.assertIn(text, " ".join(errors.get(field, [])))

    def test_list_shows_every_role_with_search_and_filters(self):
        self.assertContains(self.client.get(LIST_URL), self.contractor.email)
        for query, shown in (
            ({"q": "contractor@"}, [self.contractor]),
            ({"role": ADMIN}, [self.superuser]),
            ({"is_active": "False"}, []),
        ):
            with self.subTest(query=query):
                response = self.client.get(LIST_URL, query)
                self.assertEqual(list(response.context["cl"].queryset), shown)

    def test_list_runs_the_same_queries_for_any_number_of_users(self):
        with CaptureQueriesContext(connection) as few_users:
            self.client.get(LIST_URL)
        for number in range(20):
            create_user(email=f"user{number}@example.com")
        with self.assertNumQueries(len(few_users)):
            self.client.get(LIST_URL)

    def test_add_user_can_log_in_and_is_not_a_superuser(self):
        data = self.form_data(
            email="New.Contractor@Example.com", new_password=TEST_PASSWORD
        )
        self.assertRedirects(self.client.post(ADD_URL, data), LIST_URL)

        user = User.objects.get(email="new.contractor@example.com")
        self.assertTrue(user.check_password(TEST_PASSWORD))
        self.assertEqual(user.role, CONTRACTOR)
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_add_refuses_a_weak_password_and_a_taken_email(self):
        for changes, field, text in (
            ({"new_password": "12345678"}, "new_password", "too common"),
            ({"new_password": "Ana.Lopez@example.com"}, "new_password", "too similar"),
            ({"email": "CONTRACTOR@example.com"}, "__all__", "already exists"),
        ):
            with self.subTest(changes=changes):
                data = self.form_data(
                    **{
                        "email": "ana.lopez@example.com",
                        "new_password": TEST_PASSWORD,
                        **changes,
                    }
                )
                self.assert_form_error(self.client.post(ADD_URL, data), field, text)
        self.assertEqual(User.objects.count(), 2)

    def is_access_ticked(self, url):
        form = self.client.get(url).context["adminform"].form
        return form["is_staff"].value()

    def test_superuser_is_an_admin_whose_django_admin_access_can_be_turned_off(self):
        # Allowed by default, for a new user and for one who becomes a superuser.
        self.assertTrue(self.is_access_ticked(ADD_URL))
        self.assertTrue(self.is_access_ticked(change_url(self.contractor)))

        data = self.form_data(email="new@example.com", is_superuser="on")
        self.client.post(ADD_URL, data)
        added = User.objects.get(email="new@example.com")
        self.client.post(change_url(self.contractor), self.form_data(is_superuser="on"))

        for user in (added, self.contractor):
            with self.subTest(user=user.email):
                user.refresh_from_db()
                self.assertEqual(user.role, ADMIN)
                self.assertTrue(user.is_superuser)
                browser = Client()
                browser.force_login(user)
                self.assertEqual(browser.get(LIST_URL).status_code, 200)

                data = self.form_data(email=user.email, is_superuser="on")
                data.pop("is_staff")
                self.client.post(change_url(user), data)
                user.refresh_from_db()
                self.assertTrue(user.is_superuser)
                self.assertFalse(self.is_access_ticked(change_url(user)))
                self.assertEqual(browser.get(LIST_URL).status_code, 302)

                self.client.post(change_url(user), self.form_data(email=user.email))
                user.refresh_from_db()
                self.assertEqual(user.role, CONTRACTOR)
                self.assertFalse(user.is_superuser or user.is_staff)

    def test_add_warns_if_the_email_was_not_sent(self):
        data = self.form_data(email="new.contractor@example.com")
        self.assertNotContains(
            self.client.post(ADD_URL, data, follow=True), "was not sent"
        )
        with (
            patch(SEND, side_effect=SMTPException),
            self.assertLogs("apps.notifications", "ERROR"),
        ):
            data["email"] = "other.contractor@example.com"
            response = self.client.post(ADD_URL, data, follow=True)
        self.assertContains(response, "The email with the password was not sent.")
        self.assertTrue(User.objects.filter(email=data["email"]).exists())

    def test_edit_saves_the_changes_and_an_empty_password_keeps_the_old_one(self):
        data = self.form_data(first_name="Ana", role=ADMIN)
        data.pop("is_active")
        self.assertRedirects(
            self.client.post(change_url(self.contractor), data), LIST_URL
        )

        self.contractor.refresh_from_db()
        self.assertEqual(self.contractor.first_name, "Ana")
        self.assertEqual(self.contractor.role, ADMIN)
        self.assertFalse(self.contractor.is_active)
        self.assertTrue(self.contractor.check_password(TEST_PASSWORD))

    def test_edit_sets_a_new_password_and_refuses_a_weak_one(self):
        url = change_url(self.contractor)
        response = self.client.post(url, self.form_data(new_password="password"))
        self.assert_form_error(response, "new_password", "too common")

        self.client.post(url, self.form_data(new_password=TEST_NEW_PASSWORD))
        self.contractor.refresh_from_db()
        self.assertTrue(self.contractor.check_password(TEST_NEW_PASSWORD))

    def test_pages_never_show_the_password(self):
        response = self.client.get(change_url(self.contractor))
        self.assertNotContains(response, self.contractor.password)
        self.assertNotContains(response, "md5$")
        self.assertNotContains(response, "pbkdf2")

    def test_own_email_can_change_but_not_own_access(self):
        data = self.form_data(
            email="new@example.com", first_name="Root", role=CONTRACTOR
        )
        data.pop("is_active")
        data.pop("is_staff")
        self.client.post(change_url(self.superuser), data)

        self.superuser.refresh_from_db()
        self.assertEqual(self.superuser.first_name, "Root")
        self.assertEqual(self.superuser.email, "new@example.com")
        self.assertEqual(self.superuser.role, ADMIN)
        self.assertTrue(self.superuser.is_active)
        self.assertTrue(self.superuser.is_superuser and self.superuser.is_staff)

    def test_admin_has_no_delete_for_users(self):
        url = reverse("admin:authentication_user_delete", args=[self.contractor.pk])
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 403)
        self.assertNotContains(self.client.get(LIST_URL), "delete_selected")

    def test_other_users_cannot_open_the_page(self):
        for user in (self.contractor, create_user(email="admin@example.com")):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertEqual(self.client.get(LIST_URL).status_code, 302)
