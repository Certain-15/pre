import os
import tempfile
import zipfile
from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import patch

import pikepdf
import pytesseract
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.authentication.tests.support import (
    ADMIN,
    CONTRACTOR,
    PROJECT_MANAGER,
    assert_error_response,
    create_user,
)
from apps.base.exceptions import ExternalServiceError
from apps.companies.choices import CompanyKind
from apps.companies.services import CompanyService
from apps.jobs.models import Artwork, SpecFile
from apps.jobs.services import ArtworkService, JobService, SpecFileService
from apps.preflight.choices import CheckCode, CheckLevel, ReadMethod
from apps.preflight.exceptions import FileNotReadable
from apps.preflight.models import CheckRun, Rule
from apps.preflight.readers import ArtworkReader, SpecFileReader
from apps.preflight.services import CheckService, PreflightService, RuleService

STORAGE = "apps.jobs.services.FileStorage"
RULES_URL = "/api/v1/preflight/rules/"
ADMIN_RULES_URL = "/admin/preflight/rule/"
SPEC = {
    "width_in": 348,
    "height_in": 102,
    "bleed_in": 1,
    "scale": 12,
    "colours": [],
    "job_code": "J-1",
}


def write_pdf(path, width_in=29, height_in=8.5, bleed_in=1 / 12, user_unit=1):
    """Make a one-page PDF. By default, a 29 ft x 8.5 ft wall drawn at 1:12."""

    point = 72 / user_unit
    bleed, width, height = bleed_in * point, width_in * point, height_in * point
    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(width + 2 * bleed, height + 2 * bleed))
    page.bleedbox = [0, 0, width + 2 * bleed, height + 2 * bleed]
    page.trimbox = [bleed, bleed, bleed + width, bleed + height]
    if user_unit != 1:
        page.obj["/UserUnit"] = user_unit
    pdf.save(path)


@contextmanager
def temp_pdf(**sizes):
    """Create a temporary PDF file safe for reopening on both Linux and Windows."""

    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        write_pdf(path, **sizes)
        yield path
    finally:
        if os.path.exists(path):
            os.unlink(path)


def write_text_pdf(path, text):
    """Create a minimal single-page PDF containing readable text."""

    pdf = pikepdf.new()
    page = pdf.add_blank_page(page_size=(612, 792))
    font = pikepdf.Dictionary(
        Type=pikepdf.Name("/Font"),
        Subtype=pikepdf.Name("/Type1"),
        BaseFont=pikepdf.Name("/Helvetica"),
    )
    page.obj["/Resources"] = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    safe = text.replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    page.obj["/Contents"] = pdf.make_stream(stream)
    pdf.save(path)


class CheckTests(SimpleTestCase):
    """Reads real PDF files and runs the checks on them. No database."""

    def run_on(self, **sizes):
        with temp_pdf(**sizes) as path:
            page = ArtworkReader.read(path)["pages"][0]
        results = CheckService.run_all(SPEC, page, Rule(), file_name="J-1_wall.pdf")
        by_code = {r["code"]: r for r in results}
        return (
            by_code["size"]["level"],
            by_code["bleed"]["level"],
            by_code["size"]["actual"],
            by_code["bleed"]["actual"],
            len(results),
        )

    def test_each_level(self):
        wall = ("pass", "pass", "348 x 102 in", "1 in", 15)
        self.assertEqual(self.run_on(), wall)
        self.assertEqual(self.run_on(user_unit=10), wall)
        self.assertEqual(self.run_on(width_in=8.5, height_in=29)[0], "warning")
        self.assertEqual(self.run_on(width_in=20)[0], "fail")
        self.assertEqual(self.run_on(bleed_in=0.02)[1], "fail")

    def test_a_file_that_is_not_a_pdf(self):
        with self.assertRaises(FileNotReadable):
            ArtworkReader.read(__file__)
        with temp_pdf() as path:
            bad = path + ".corrupt.pdf"
            with open(bad, "wb") as f:
                f.write(b"not a pdf")
            try:
                with self.assertRaises(FileNotReadable):
                    ArtworkReader.read(bad)
            finally:
                os.unlink(bad)

    def test_zip_with_pdf_and_adobe_report(self):
        with temp_pdf() as pdf_path:
            fd, zip_path = tempfile.mkstemp(suffix=".zip")
            os.close(fd)
            try:
                with zipfile.ZipFile(zip_path, "w") as zf:
                    zf.write(pdf_path, arcname="J-1_wall.pdf")
                    zf.writestr(
                        "preflight_report.txt",
                        "Missing font: Arial\nWidth: -5 in\n",
                    )
                facts = ArtworkReader.read(zip_path)
                self.assertIsNotNone(facts["report"])
                results = CheckService.run_all(
                    SPEC,
                    facts["pages"][0],
                    Rule(),
                    file_name=facts["file_name"],
                    report=facts["report"],
                )
                self.assertEqual(len(results), 18)
                by_code = {r["code"]: r for r in results}
                self.assertEqual(by_code["report_missing"]["level"], "fail")
                self.assertEqual(by_code["report_value"]["level"], "note")
                self.assertEqual(by_code["report_match"]["level"], "pass")
            finally:
                os.unlink(zip_path)


class CheckServiceUnitTests(SimpleTestCase):
    """Covers all 18 check methods with plain fact dictionaries."""

    def test_all_18_checks_and_typo_hint(self):
        spec = {
            **SPEC,
            "colours": ["PANTONE 314 C"],
            "has_print_page": True,
        }
        page = {
            "width_in": 29.0,
            "height_in": 8.5,
            "bleed_in": 1 / 12,
            "spot_colours": [
                {"name": "PANTONE 214 C", "space": "/DeviceRGB"},
                {"name": "BAD SPOT", "space": "/DeviceCMYK"},
            ],
            "has_cmyk": False,
            "has_profile": False,
            "missing_fonts": ["MyFont"],
            "images": [
                {
                    "name": "hero",
                    "pixel_width": 4000,
                    "pixel_height": 3000,
                    "ppi": 600,
                    "uncompressed_gb": 2.5,
                    "is_rgb": True,
                },
                {
                    "name": "logo",
                    "pixel_width": 200,
                    "pixel_height": 200,
                    "ppi": 300,
                    "uncompressed_gb": 0.01,
                    "is_rgb": False,
                },
            ],
            "is_print_page": True,
        }
        report = {
            "missing_fonts": ["Arial"],
            "missing_links": [],
            "mismatches": ["size differs"],
            "negative_values": ["Width: -2 in"],
        }
        results = CheckService.run_all(
            spec, page, Rule(), file_name="wrong_name.pdf", report=report
        )
        self.assertEqual(len(results), 18)
        self.assertEqual(
            [r["code"] for r in results],
            [code for code, _ in CheckCode.get_choices()],
        )
        by_code = {r["code"]: r for r in results}
        self.assertEqual(by_code["spot_missing"]["level"], CheckLevel.get_value("FAIL"))
        self.assertIn("Possible typo", by_code["spot_missing"]["message"])
        self.assertEqual(by_code["spot_extra"]["level"], "warning")
        self.assertEqual(by_code["spot_name"]["level"], "warning")
        self.assertEqual(by_code["spot_rgb"]["level"], "warning")
        self.assertEqual(by_code["colour_mode"]["level"], "warning")
        self.assertEqual(by_code["profile"]["level"], "warning")
        self.assertEqual(by_code["rgb_images"]["level"], "warning")
        self.assertEqual(by_code["main_image_resolution"]["level"], "fail")
        self.assertEqual(by_code["image_resolution"]["level"], "warning")
        self.assertEqual(by_code["fonts"]["level"], "fail")
        self.assertEqual(by_code["large_image"]["level"], "note")
        self.assertEqual(by_code["print_page"]["level"], "pass")
        self.assertEqual(by_code["report_missing"]["level"], "fail")
        self.assertEqual(by_code["report_match"]["level"], "warning")
        self.assertEqual(by_code["report_value"]["level"], "note")
        self.assertEqual(by_code["job_code"]["level"], "note")

        # Without a report, the 3 report checks are omitted (15 results).
        no_report = CheckService.run_all(spec, page, Rule(), file_name="J-1_file.pdf")
        self.assertEqual(len(no_report), 15)


class SpecFileReaderTests(SimpleTestCase):
    """Tests pypdfium2 text extraction and OCR fallback."""

    def test_text_pdf_uses_library_method(self):
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            write_text_pdf(
                path,
                "Size 348 x 102 in Bleed: 1 in Scale 1:12 PANTONE 321 C PANTONE 314 C",
            )
            method, values = SpecFileReader.read(path)
            self.assertEqual(method, ReadMethod.get_value("LIBRARY"))
            self.assertEqual(values["width_in"], 348.0)
            self.assertEqual(values["height_in"], 102.0)
            self.assertEqual(values["bleed_in"], 1.0)
            self.assertEqual(values["scale"], 12)
            self.assertEqual(values["colours"], ["PANTONE 321 C", "PANTONE 314 C"])
        finally:
            os.unlink(path)

    def test_image_only_pdf_uses_ocr_and_handles_missing_tesseract(self):
        with temp_pdf() as path:
            with patch(
                "apps.preflight.readers.pytesseract.image_to_string",
                return_value="348 x 102 in bleed: 1 in 1:12 PANTONE 321 C",
            ):
                method, values = SpecFileReader.read(path)
            self.assertEqual(method, ReadMethod.get_value("OCR"))
            self.assertEqual(values["width_in"], 348.0)

            with patch(
                "apps.preflight.readers.pytesseract.image_to_string",
                side_effect=pytesseract.TesseractNotFoundError,
            ):
                with self.assertRaises(ExternalServiceError):
                    SpecFileReader.read(path)


class PreflightIntegrationTests(TestCase):
    """End-to-end Jobs + real Preflight flow."""

    client_class = APIClient

    @patch(f"{STORAGE}.upload_link", return_value="https://s3.example.com/upload")
    def test_real_checks_and_failure_retry(self, upload_link):
        manager = create_user(email="manager@example.com", role=PROJECT_MANAGER)
        contractor = create_user(email="contractor@example.com", role=CONTRACTOR)
        company = CompanyService.create_company(
            "Wall Co", CompanyKind.get_value("CLIENT")
        )
        job = JobService.create_job(
            "J-1", "Wall", company.pk, contractor.pk, created_by=manager
        )
        spec_file, _ = SpecFileService.start_upload(job, "spec.pdf", manager)
        SpecFile.objects.filter(pk=spec_file.pk).update(
            status="read", read_method="library"
        )
        spec_file.refresh_from_db()
        _, [slot] = SpecFileService.confirm(
            spec_file,
            manager,
            [
                {
                    "number": 1,
                    "width_in": Decimal("348.000"),
                    "height_in": Decimal("102.000"),
                    "bleed_in": Decimal("1.000"),
                    "scale": 12,
                    "colours": [],
                }
            ],
        )

        artwork, _ = ArtworkService.start_upload(slot, "J-1_wall.pdf", contractor)
        ArtworkService.mark_uploaded(artwork)

        with temp_pdf() as pdf_path:
            with patch(
                f"{STORAGE}.download",
                return_value=patch.multiple.__class__ if False else open_ctx(pdf_path),
            ):
                ArtworkService.run_checks(artwork.pk)

        artwork.refresh_from_db()
        self.assertEqual(artwork.status, "checked")
        run = PreflightService.get_latest_run(artwork)
        self.assertIsNotNone(run)
        self.assertTrue(run.facts["pages"])
        self.assertEqual(run.results.count(), 15)

        self.client.force_authenticate(contractor)
        response = self.client.get(f"/api/v1/artworks/{artwork.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["data"]["latest_run"]["results"]), 15)

        # Two queries: run + prefetched results.
        with self.assertNumQueries(2):
            list(PreflightService.get_latest_run(artwork).results.all())

        # Unreadable file marks artwork CHECK_FAILED and leaves no partial CheckRun.
        bad_art, _ = ArtworkService.start_upload(slot, "bad.pdf", contractor)
        ArtworkService.mark_uploaded(bad_art)
        with patch(f"{STORAGE}.download", return_value=open_ctx(__file__)):
            ArtworkService.run_checks(bad_art.pk)
        bad_art.refresh_from_db()
        self.assertEqual(bad_art.status, "check_failed")
        self.assertEqual(CheckRun.objects.filter(artwork=bad_art).count(), 0)

        # Retry is allowed after CHECK_FAILED.
        ArtworkService.mark_uploaded(bad_art)
        bad_art.refresh_from_db()
        self.assertEqual(bad_art.status, "checking")


@contextmanager
def open_ctx(path):
    yield path


class RuleTests(TestCase):
    """The pass marks: only an admin, only above 0, and always one row."""

    client_class = APIClient

    def assert_form_error(self, response, field, text):
        self.assertEqual(response.status_code, 200)
        errors = response.context["adminform"].form.errors
        self.assertIn(text, " ".join(errors.get(field, [])))

    def test_api_and_admin_page(self):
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
