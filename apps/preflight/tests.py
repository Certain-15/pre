from contextlib import nullcontext
from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from apps.authentication.tests.support import (
    ADMIN,
    CONTRACTOR,
    PROJECT_MANAGER,
    assert_error_response,
    create_user,
)
from apps.companies.choices import CompanyKind
from apps.companies.services import CompanyService
from apps.jobs.services import ArtworkService, JobService, SpecFileService
from apps.preflight.choices import CheckCode, CheckLevel
from apps.preflight.dummy_data import DUMMY_CHECK_RESULTS, DUMMY_SPEC_VALUES
from apps.preflight.models import Rule
from apps.preflight.services import PreflightService, RuleService

STORAGE = "apps.jobs.services.FileStorage"
RULES_URL = "/api/v1/preflight/rules/"
ADMIN_RULES_URL = "/admin/preflight/rule/"


@patch(f"{STORAGE}.upload_link", return_value="https://s3.example.com/upload")
@patch(f"{STORAGE}.download", return_value=nullcontext("file.pdf"))
class DummyDataTests(TestCase):
    """The whole flow works with dummy data: spec file, artwork and results."""

    client_class = APIClient

    def test_from_the_spec_file_to_the_results(self, download, upload_link):
        manager = create_user(email="manager@example.com", role=PROJECT_MANAGER)
        contractor = create_user(email="contractor@example.com", role=CONTRACTOR)
        company = CompanyService.create_company(
            "Query Co", CompanyKind.get_value("CLIENT")
        )
        job = JobService.create_job(
            "J-1", "Wall", company.pk, contractor.pk, created_by=manager
        )

        # The dummy values are read, and can be confirmed as they are.
        spec_file, _ = SpecFileService.start_upload(job, "spec.pdf", manager)
        SpecFileService.mark_uploaded(spec_file)
        SpecFileService.read_spec_file(spec_file.pk)
        spec_file.refresh_from_db()
        self.assertEqual((spec_file.status, spec_file.read_method), ("read", "library"))
        self.assertEqual(spec_file.read_values, DUMMY_SPEC_VALUES)
        slots = [{"number": 1, **spec_file.read_values}]
        _, [slot] = SpecFileService.confirm(spec_file, manager, slots)

        # Artwork detail before any run works and returns latest_run = None.
        artwork, _ = ArtworkService.start_upload(slot, "wall.pdf", contractor)
        self.client.force_authenticate(contractor)
        before = self.client.get(f"/api/v1/artworks/{artwork.pk}/")
        self.assertIsNone(before.data["data"]["latest_run"])

        # The artwork gets 18 results: one for each check, in order, of every level.
        ArtworkService.mark_uploaded(artwork)
        ArtworkService.run_checks(artwork.pk)
        response = self.client.get(f"/api/v1/artworks/{artwork.pk}/")
        self.assertEqual(response.data["data"]["status"], "checked")
        results = response.data["data"]["latest_run"]["results"]
        self.assertEqual(len(results), 18)
        self.assertEqual(
            [result["code"] for result in results],
            [code for code, _ in CheckCode.get_choices()],
        )
        self.assertEqual(
            {result["level"] for result in results},
            {level for level, _ in CheckLevel.get_choices()},
        )
        self.assertEqual(
            [
                (
                    r["code"],
                    r["level"],
                    r["required"],
                    r["actual"],
                    r["message"],
                )
                for r in results
            ],
            [
                (
                    CheckCode.get_value(code),
                    CheckLevel.get_value(level),
                    required,
                    actual,
                    message,
                )
                for code, level, required, actual, message in DUMMY_CHECK_RESULTS
            ],
        )

        # One query for the run and one for its 18 results.
        with self.assertNumQueries(2):
            list(PreflightService.get_latest_run(artwork).results.all())


class RuleTests(TestCase):
    """The pass marks: only an admin, only above 0, and always one row."""

    client_class = APIClient

    def assert_form_error(self, response, field, text):
        self.assertEqual(response.status_code, 200)
        errors = response.context["adminform"].form.errors
        self.assertIn(text, " ".join(errors.get(field, [])))

    def test_api_and_admin_page(self):
        # Unauthenticated -> 401
        self.assertEqual(self.client.get(RULES_URL).status_code, 401)

        manager = create_user(email="manager@example.com", role=PROJECT_MANAGER)
        self.client.force_authenticate(manager)
        assert_error_response(
            self, self.client.get(RULES_URL), 403, "permission_denied"
        )

        contractor = create_user(email="contractor@example.com", role=CONTRACTOR)
        self.client.force_authenticate(contractor)
        assert_error_response(
            self, self.client.get(RULES_URL), 403, "permission_denied"
        )

        admin = create_user(
            email="admin@example.com", role=ADMIN, is_staff=True, is_superuser=True
        )
        self.client.force_authenticate(admin)
        defaults = self.client.get(RULES_URL).data["data"]
        self.assertEqual(defaults["min_ppi"], 100)
        self.assertEqual(defaults["size_tolerance_in"], "0.125")
        self.assertEqual(defaults["large_image_gb"], "2.00")
        self.assertEqual(Rule.objects.count(), 1)

        # Calling again reuses the same single Rule row.
        RuleService.get_rules()
        self.assertEqual(Rule.objects.count(), 1)

        saved = self.client.patch(RULES_URL, {"min_ppi": 120}, format="json")
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.data["data"]["min_ppi"], 120)

        for value in (0, -5):
            refused = self.client.patch(RULES_URL, {"min_ppi": value}, format="json")
            body = assert_error_response(self, refused, 422, "validation_error")
            self.assertIn("min_ppi", body["error"]["fields"])

        self.client.force_authenticate(None)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(ADMIN_RULES_URL).status_code, 200)
        self.assertEqual(self.client.get(f"{ADMIN_RULES_URL}add/").status_code, 403)
        page = f"{ADMIN_RULES_URL}{RuleService.get_rules().pk}/change/"
        marks = {"min_ppi": 0, "size_tolerance_in": "0.125", "large_image_gb": "2"}
        self.assert_form_error(
            self.client.post(page, marks), "min_ppi", "Must be greater than 0."
        )
