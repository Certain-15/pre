import uuid
from decimal import Decimal
from unittest.mock import patch

from django.db import IntegrityError, connection, transaction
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
from apps.jobs.choices import ArtworkStatus, JobStatus, SpecFileStatus
from apps.jobs.models import Artwork, ArtworkSlot, Job, SpecFile
from apps.jobs.serializers import ArtworkSerializer
from apps.jobs.services import ArtworkService, JobService, SpecFileService
from apps.jobs.tasks import read_spec_file_task, run_checks_task

CLIENT = CompanyKind.get_value("CLIENT")
JOBS_URL = "/api/v1/jobs/"
SPEC_FILES_URL = "/api/v1/spec-files/"
SLOTS_URL = "/api/v1/artwork-slots/"
ARTWORKS_URL = "/api/v1/artworks/"
ADMIN_URL = "/admin/jobs/job/"
ADMIN_ADD_URL = "/admin/jobs/job/add/"
UPLOAD_LINK = "https://s3.example.com/presigned-put"


def create_company(name="Acme Signs"):
    return CompanyService.create_company(name=name, kind=CLIENT, email="hi@acme.test")


def create_jobs(company, contractor, created_by, first, last):
    return Job.objects.bulk_create(
        [
            Job(
                job_code=f"JOB-{number}",
                name=f"Job {number}",
                company=company,
                contractor=contractor,
                created_by=created_by,
            )
            for number in range(first, last)
        ]
    )


def create_spec_file(job, uploaded_by, status=SpecFileStatus.get_value("UPLOADING")):
    return SpecFile.objects.create(
        job=job,
        file_key=f"jobs/{job.pk}/spec.pdf",
        file_name="spec.pdf",
        uploaded_by=uploaded_by,
        status=status,
    )


def create_slot(spec_file, number=1):
    return ArtworkSlot.objects.create(
        spec_file=spec_file,
        number=number,
        label="Front",
        width_in=Decimal("10.000"),
        height_in=Decimal("20.000"),
        bleed_in=Decimal("0.125"),
        scale=1,
        colours=["PANTONE 321 C"],
    )


def create_artwork(
    job, uploaded_by, version=1, status=ArtworkStatus.get_value("UPLOADING")
):
    spec_file = create_spec_file(job, uploaded_by)
    slot = create_slot(spec_file)
    return Artwork.objects.create(
        slot=slot,
        version=version,
        file_key=f"artworks/{slot.pk}/v{version}.pdf",
        file_name=f"art_v{version}.pdf",
        uploaded_by=uploaded_by,
        status=status,
    )


class ListQueryTests(TestCase):
    """The lists never run one query per row."""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(
            email="super@example.com", is_staff=True, is_superuser=True
        )
        cls.manager = create_user(email="manager@example.com", role=PROJECT_MANAGER)
        cls.contractor = create_user(email="contractor@example.com", role=CONTRACTOR)
        cls.company = create_company("Query Co")

    def test_job_lists_run_the_same_queries_for_2_jobs_and_for_20(self):
        api = APIClient()
        api.force_authenticate(self.superuser)
        self.client.force_login(self.superuser)

        for browser, url in ((api, JOBS_URL + "?limit=20"), (self.client, ADMIN_URL)):
            with self.subTest(url=url):
                Job.objects.all().hard_delete()
                create_jobs(self.company, self.contractor, self.manager, 0, 2)
                with CaptureQueriesContext(connection) as two_jobs:
                    self.assertEqual(browser.get(url).status_code, 200)
                create_jobs(self.company, self.contractor, self.manager, 2, 20)
                with self.assertNumQueries(len(two_jobs)):
                    self.assertEqual(browser.get(url).status_code, 200)

    def test_artwork_list_is_one_query(self):
        for job in create_jobs(self.company, self.contractor, self.manager, 0, 20):
            create_artwork(job, self.contractor)
        with self.assertNumQueries(1):
            artworks = ArtworkService.list_artworks(self.manager)
            rows = ArtworkSerializer(artworks, many=True).data
        self.assertEqual(len(rows), 20)


class JobModelTests(TestCase):
    """Model constraints, defaults and ordering."""

    @classmethod
    def setUpTestData(cls):
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.contractor = create_user(email="con@example.com", role=CONTRACTOR)
        cls.company = create_company("Model Co")

    def test_job_code_unique_case_insensitive_and_default_status(self):
        job = Job.objects.create(
            job_code="J-100",
            name="Banner",
            company=self.company,
            contractor=self.contractor,
            created_by=self.pm,
        )
        self.assertEqual(job.status, JobStatus.get_value("OPEN"))
        self.assertEqual(str(job), "J-100")
        with self.assertRaises(IntegrityError):
            Job.objects.create(
                job_code="j-100",
                name="Duplicate",
                company=self.company,
                contractor=self.contractor,
                created_by=self.pm,
            )

    def test_slot_and_artwork_unique_constraints(self):
        job = Job.objects.create(
            job_code="J-101",
            name="Poster",
            company=self.company,
            contractor=self.contractor,
            created_by=self.pm,
        )
        spec = create_spec_file(job, self.pm)
        slot = create_slot(spec, number=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            create_slot(spec, number=1)

        Artwork.objects.create(
            slot=slot,
            version=1,
            file_key="k1",
            file_name="a.pdf",
            uploaded_by=self.contractor,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            Artwork.objects.create(
                slot=slot,
                version=1,
                file_key="k2",
                file_name="b.pdf",
                uploaded_by=self.contractor,
            )


class JobAPITests(TestCase):
    """Job CRUD, filters, pagination, permissions and contractor visibility."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.admin = create_user(email="admin@example.com", role=ADMIN)
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con1 = create_user(email="con1@example.com", role=CONTRACTOR)
        cls.con2 = create_user(email="con2@example.com", role=CONTRACTOR)
        cls.inactive_con = create_user(
            email="off@example.com", role=CONTRACTOR, is_active=False
        )
        cls.company = create_company("API Co")
        cls.job1 = JobService.create_job(
            "J-1", "First Job", cls.company.pk, cls.con1.pk, cls.pm
        )
        cls.job2 = JobService.create_job(
            "J-2", "Second Job", cls.company.pk, cls.con2.pk, cls.pm
        )

    def test_permissions_and_contractor_visibility(self):
        self.assertEqual(self.client.get(JOBS_URL).status_code, 401)

        self.client.force_authenticate(self.con1)
        res = self.client.get(JOBS_URL)
        self.assertEqual(res.status_code, 200)
        self.assertEqual([j["job_code"] for j in res.data["data"]], ["J-1"])
        # Contractor gets 404 for another contractor's job.
        assert_error_response(
            self, self.client.get(f"{JOBS_URL}{self.job2.pk}/"), 404, "not_found"
        )
        # Contractor cannot create or update jobs.
        assert_error_response(
            self,
            self.client.post(
                JOBS_URL,
                {
                    "job_code": "J-9",
                    "name": "Nope",
                    "company_id": str(self.company.pk),
                    "contractor_id": str(self.con1.pk),
                },
                format="json",
            ),
            403,
            "permission_denied",
        )
        assert_error_response(
            self,
            self.client.patch(
                f"{JOBS_URL}{self.job1.pk}/", {"name": "Nope"}, format="json"
            ),
            403,
            "permission_denied",
        )

    def test_create_update_filters_and_always_paginated(self):
        self.client.force_authenticate(self.pm)

        # ?pagination=false is ignored on jobs.
        res = self.client.get(JOBS_URL, {"pagination": "false"})
        self.assertIsNotNone(res.data["pagination"])

        filtered = self.client.get(
            JOBS_URL,
            {
                "search": "second",
                "company_id": str(self.company.pk),
                "contractor_id": str(self.con2.pk),
                "status": JobStatus.get_value("OPEN"),
            },
        )
        self.assertEqual([j["job_code"] for j in filtered.data["data"]], ["J-2"])

        created = self.client.post(
            JOBS_URL,
            {
                "job_code": "J-3",
                "name": "Third Job",
                "company_id": str(self.company.pk),
                "contractor_id": str(self.con1.pk),
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        job_id = created.data["data"]["id"]

        updated = self.client.patch(
            f"{JOBS_URL}{job_id}/",
            {"name": "Third Updated", "status": JobStatus.get_value("CLOSED")},
            format="json",
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["data"]["name"], "Third Updated")
        self.assertEqual(updated.data["data"]["status"], "closed")

        # Unknown company / inactive contractor / non-contractor -> 422
        bad = self.client.post(
            JOBS_URL,
            {
                "job_code": "J-BAD",
                "name": "Bad",
                "company_id": str(uuid.uuid4()),
                "contractor_id": str(self.inactive_con.pk),
            },
            format="json",
        )
        body = assert_error_response(self, bad, 422, "validation_error")
        self.assertIn("company_id", body["error"]["fields"])
        self.assertIn("contractor_id", body["error"]["fields"])

    def test_duplicate_job_code_returns_job_code_taken(self):
        self.client.force_authenticate(self.pm)
        dup = self.client.post(
            JOBS_URL,
            {
                "job_code": "j-1",
                "name": "Dup",
                "company_id": str(self.company.pk),
                "contractor_id": str(self.con1.pk),
            },
            format="json",
        )
        assert_error_response(self, dup, 400, "job_code_taken")


class SpecFileAPITests(TestCase):
    """Spec file upload link, uploaded callback and slot confirmation."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con = create_user(email="con@example.com", role=CONTRACTOR)
        cls.company = create_company("Spec Co")
        cls.job = JobService.create_job(
            "SPEC-1", "Spec Job", cls.company.pk, cls.con.pk, cls.pm
        )

    def test_upload_mark_uploaded_and_confirm_creates_slots(self):
        self.client.force_authenticate(self.pm)

        with patch(
            "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
        ):
            started = self.client.post(
                f"{JOBS_URL}{self.job.pk}/spec-files/",
                {"file_name": "brief.pdf"},
                format="json",
            )
        self.assertEqual(started.status_code, 201)
        self.assertEqual(started.data["data"]["upload_url"], UPLOAD_LINK)
        spec_id = started.data["data"]["spec_file"]["id"]

        listed = self.client.get(f"{JOBS_URL}{self.job.pk}/spec-files/")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data["data"]), 1)

        with (
            patch("apps.jobs.tasks.read_spec_file_task.delay") as task_delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            uploaded = self.client.post(
                f"{SPEC_FILES_URL}{spec_id}/uploaded/",
                {"file_size": 2048},
                format="json",
            )
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(uploaded.data["data"]["status"], "reading")
        task_delay.assert_called_once_with(spec_id)

        # Cannot confirm before status is READ.
        slot_payload = {
            "slots": [
                {
                    "number": 1,
                    "label": "Left wall",
                    "width_in": "10.000",
                    "height_in": "20.000",
                    "bleed_in": "0.125",
                    "scale": 12,
                    "colours": ["PANTONE 321 C"],
                }
            ]
        }
        assert_error_response(
            self,
            self.client.post(
                f"{SPEC_FILES_URL}{spec_id}/confirm/", slot_payload, format="json"
            ),
            400,
            "spec_file_not_read",
        )

        # Simulate Module 5 completing the read.
        SpecFile.objects.filter(pk=spec_id).update(
            status=SpecFileStatus.get_value("READ")
        )
        confirmed = self.client.post(
            f"{SPEC_FILES_URL}{spec_id}/confirm/", slot_payload, format="json"
        )
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(confirmed.data["data"]["spec_file"]["status"], "confirmed")
        self.assertEqual(len(confirmed.data["data"]["slots"]), 1)
        self.assertEqual(ArtworkSlot.objects.filter(spec_file_id=spec_id).count(), 1)


class ArtworkAPITests(TestCase):
    """Artwork upload, task queue, visibility, approve and send back."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con1 = create_user(email="con1@example.com", role=CONTRACTOR)
        cls.con2 = create_user(email="con2@example.com", role=CONTRACTOR)
        cls.company = create_company("Art Co")
        cls.job = JobService.create_job(
            "ART-1", "Art Job", cls.company.pk, cls.con1.pk, cls.pm
        )
        cls.spec = create_spec_file(
            cls.job, cls.pm, status=SpecFileStatus.get_value("CONFIRMED")
        )
        cls.slot = create_slot(cls.spec, number=1)

    def test_upload_mark_uploaded_visibility_and_decisions(self):
        # Contractor 1 uploads v1.
        self.client.force_authenticate(self.con1)
        with patch(
            "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
        ):
            started = self.client.post(
                f"{SLOTS_URL}{self.slot.pk}/artworks/",
                {"file_name": "wall.pdf"},
                format="json",
            )
        self.assertEqual(started.status_code, 201)
        self.assertEqual(started.data["data"]["artwork"]["version"], 1)
        art_id = started.data["data"]["artwork"]["id"]

        # Contractor 2 gets 404.
        self.client.force_authenticate(self.con2)
        assert_error_response(
            self, self.client.get(f"{ARTWORKS_URL}{art_id}/"), 404, "not_found"
        )

        # Contractor 1 marks uploaded -> queues run_checks_task on commit.
        self.client.force_authenticate(self.con1)
        with (
            patch("apps.jobs.tasks.run_checks_task.delay") as task_delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            uploaded = self.client.post(
                f"{ARTWORKS_URL}{art_id}/uploaded/", {"file_size": 4096}, format="json"
            )
        self.assertEqual(uploaded.status_code, 200)
        self.assertEqual(uploaded.data["data"]["status"], "checking")
        task_delay.assert_called_once_with(art_id)

        # Decision before CHECKED -> checks_not_finished (400).
        self.client.force_authenticate(self.pm)
        assert_error_response(
            self,
            self.client.post(f"{ARTWORKS_URL}{art_id}/approve/"),
            400,
            "checks_not_finished",
        )

        # Simulate Module 5 completing checks.
        Artwork.objects.filter(pk=art_id).update(
            status=ArtworkStatus.get_value("CHECKED")
        )
        # Uploaded after checks finished -> checks_already_finished (400).
        assert_error_response(
            self,
            self.client.post(f"{ARTWORKS_URL}{art_id}/uploaded/", format="json"),
            400,
            "checks_already_finished",
        )

        # Send back requires comment.
        assert_error_response(
            self,
            self.client.post(f"{ARTWORKS_URL}{art_id}/send-back/", {}, format="json"),
            422,
            "validation_error",
        )

        sent_back = self.client.post(
            f"{ARTWORKS_URL}{art_id}/send-back/",
            {"comment": "Increase bleed"},
            format="json",
        )
        self.assertEqual(sent_back.status_code, 200)
        self.assertEqual(sent_back.data["data"]["status"], "sent_back")
        self.assertEqual(sent_back.data["data"]["comment"], "Increase bleed")

        # Next upload gets version 2 and approve works once CHECKED.
        with patch(
            "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
        ):
            v2 = self.client.post(
                f"{SLOTS_URL}{self.slot.pk}/artworks/",
                {"file_name": "wall_v2.pdf"},
                format="json",
            )
        self.assertEqual(v2.data["data"]["artwork"]["version"], 2)
        v2_id = v2.data["data"]["artwork"]["id"]
        Artwork.objects.filter(pk=v2_id).update(
            status=ArtworkStatus.get_value("CHECKED")
        )
        approved = self.client.post(f"{ARTWORKS_URL}{v2_id}/approve/")
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.data["data"]["status"], "approved")


class JobTaskTests(TestCase):
    """Tasks delegate directly to services and are safe to run twice."""

    def test_tasks_delegate_to_services(self):
        with patch.object(SpecFileService, "read_spec_file") as read_mock:
            read_spec_file_task("spec-123")
            read_mock.assert_called_once_with("spec-123")

        with patch.object(ArtworkService, "run_checks") as check_mock:
            run_checks_task("art-123")
            check_mock.assert_called_once_with("art-123")


class JobAdminTests(TestCase):
    """The jobs page of Django admin: list and edit only."""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(
            email="super@example.com", is_staff=True, is_superuser=True
        )
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con = create_user(email="con@example.com", role=CONTRACTOR)
        cls.company = create_company("Admin Co")
        cls.job = JobService.create_job(
            "ADM-1", "Admin Job", cls.company.pk, cls.con.pk, cls.pm
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_list_edit_and_add_delete_disabled(self):
        self.assertEqual(self.client.get(ADMIN_URL).status_code, 200)
        self.assertEqual(self.client.get(ADMIN_ADD_URL).status_code, 403)
        self.assertEqual(
            self.client.get(f"{ADMIN_URL}{self.job.pk}/delete/").status_code, 403
        )

        with patch.object(
            JobService, "update_job", wraps=JobService.update_job
        ) as update_spy:
            self.assertRedirects(
                self.client.post(
                    f"{ADMIN_URL}{self.job.pk}/change/",
                    {
                        "job_code": "ADM-1",
                        "name": "Admin Job Updated",
                        "status": JobStatus.get_value("CLOSED"),
                    },
                ),
                ADMIN_URL,
            )
            update_spy.assert_called_once()

        self.job.refresh_from_db()
        self.assertEqual(self.job.name, "Admin Job Updated")
        self.assertEqual(self.job.status, "closed")
