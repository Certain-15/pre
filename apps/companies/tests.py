import uuid
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.authentication.tests.support import (
    ADMIN,
    CONTRACTOR,
    PROJECT_MANAGER,
    assert_error_response,
    create_user,
)
from apps.companies.choices import CompanyKind
from apps.companies.models import Company
from apps.companies.services import CompanyService

CLIENT = CompanyKind.get_value("CLIENT")
URL = "/api/v1/companies/"
ADMIN_URL = "/admin/companies/company/"
ADMIN_ADD_URL = "/admin/companies/company/add/"


def create_companies(first, last):
    Company.objects.bulk_create(
        Company(name=f"Company {number}", kind=CLIENT) for number in range(first, last)
    )


class CompanyListQueryTests(TestCase):
    """Both the API list and the admin list run fixed queries."""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(is_staff=True, is_superuser=True)

    def test_lists_run_the_same_queries_for_2_companies_and_for_20(self):
        api = APIClient()
        api.force_authenticate(self.superuser)
        self.client.force_login(self.superuser)

        for browser, url in ((api, URL + "?limit=20"), (self.client, ADMIN_URL)):
            with self.subTest(url=url):
                Company.objects.all().hard_delete()
                create_companies(0, 2)
                with CaptureQueriesContext(connection) as two_companies:
                    self.assertEqual(browser.get(url).status_code, 200)
                create_companies(2, 20)
                with self.assertNumQueries(len(two_companies)):
                    self.assertEqual(browser.get(url).status_code, 200)


class CompanyAPITests(TestCase):
    """Admins and project managers list, add and edit companies through the API."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.admin = create_user(email="admin@example.com", role=ADMIN)
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.contractor = create_user(email="con@example.com", role=CONTRACTOR)
        cls.acme = CompanyService.create_company(
            name="Acme Signs", kind=CLIENT, email="hello@acme.com"
        )
        cls.volt = CompanyService.create_company(
            name="Volt Print", kind=CLIENT, email="team@volt.io"
        )

    def edit(self, company_id, **data):
        return self.client.patch(f"{URL}{company_id}/", data, format="json")

    def test_permissions_list_and_filters(self):
        self.assertEqual(self.client.get(URL).status_code, 401)

        self.client.force_authenticate(self.contractor)
        assert_error_response(self, self.client.get(URL), 403, "permission_denied")

        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(URL).status_code, 200)

        self.client.force_authenticate(self.pm)
        page = self.client.get(URL, {"limit": 1, "offset": 0})
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(page.data["data"]), 1)
        self.assertEqual(page.data["pagination"]["count"], 2)

        all_rows = self.client.get(URL, {"pagination": "false"})
        self.assertEqual(len(all_rows.data["data"]), 2)
        self.assertIsNone(all_rows.data["pagination"])

        searched = self.client.get(URL, {"search": "acme", "kind": CLIENT})
        self.assertEqual([c["name"] for c in searched.data["data"]], ["Acme Signs"])

        assert_error_response(
            self, self.client.get(URL, {"kind": "unknown"}), 422, "validation_error"
        )

    def test_create_update_and_not_found(self):
        self.client.force_authenticate(self.admin)

        created = self.client.post(
            URL,
            {"name": "Nova Graphics", "kind": CLIENT, "email": "hi@nova.test"},
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        company_id = created.data["data"]["id"]

        updated = self.edit(company_id, email="new@nova.test")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["data"]["name"], "Nova Graphics")
        self.assertEqual(updated.data["data"]["email"], "new@nova.test")

        assert_error_response(
            self, self.edit(uuid.uuid4(), name="Ghost"), 404, "not_found"
        )

    def test_duplicate_name_returns_company_name_taken(self):
        self.client.force_authenticate(self.admin)
        duplicate = self.client.post(
            URL, {"name": "acme signs", "kind": CLIENT}, format="json"
        )
        assert_error_response(self, duplicate, 400, "company_name_taken")


class CompanyAdminTests(TestCase):
    """The companies page of Django admin."""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(
            email="super@example.com", is_staff=True, is_superuser=True
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def form_data(self, **changes):
        return {"name": "Admin Co", "kind": CLIENT, "email": "admin@co.test", **changes}

    def assert_form_error(self, response, field, text):
        self.assertEqual(response.status_code, 200)
        errors = response.context["adminform"].form.errors
        self.assertIn(text, " ".join(errors.get(field, [])))

    def test_admin_list_create_update_and_no_delete(self):
        self.assertEqual(self.client.get(ADMIN_URL).status_code, 200)

        with patch.object(
            CompanyService, "create_company", wraps=CompanyService.create_company
        ) as create_spy:
            self.assertRedirects(
                self.client.post(ADMIN_ADD_URL, self.form_data()), ADMIN_URL
            )
            create_spy.assert_called_once()

        company = Company.objects.get(name="Admin Co")
        with patch.object(
            CompanyService, "update_company", wraps=CompanyService.update_company
        ) as update_spy:
            self.assertRedirects(
                self.client.post(
                    f"{ADMIN_URL}{company.pk}/change/",
                    self.form_data(name="Admin Co Updated", email="u@co.test"),
                ),
                ADMIN_URL,
            )
            update_spy.assert_called_once()

        company.refresh_from_db()
        self.assertEqual(company.name, "Admin Co Updated")

        dup_res = self.client.post(
            ADMIN_ADD_URL, self.form_data(name="admin co updated", email="")
        )
        self.assert_form_error(
            dup_res, "__all__", "A company with this name already exists."
        )

        self.assertEqual(
            self.client.get(f"{ADMIN_URL}{company.pk}/delete/").status_code, 403
        )
