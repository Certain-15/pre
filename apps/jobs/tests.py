import uuid
from decimal import Decimal
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.authentication.tests.support import (
    CONTRACTOR,
    PROJECT_MANAGER,
    assert_error_response,
    create_user,
)
from apps.companies.choices import CompanyKind
from apps.companies.services import CompanyService
from apps.jobs.choices import ArtworkStatus, JobStatus, SpecFileStatus
from apps.jobs.models import Artwork, ArtworkSlot, Job, SpecFile
from apps.jobs.serializers import ArtworkSerializer, SpecFileSerializer
from apps.jobs.services import ArtworkService, JobService, SpecFileService

CLIENT = CompanyKind.get_value("CLIENT")
JOBS_URL = "/api/v1/jobs/"
SPEC_FILES_URL = "/api/v1/spec-files/"
SLOTS_URL = "/api/v1/artwork-slots/"
ARTWORKS_URL = "/api/v1/artworks/"
ADMIN_URL = "/admin/jobs/job/"
ADMIN_SPEC_FILE_URL = "/admin/jobs/specfile/"
ADMIN_SLOT_URL = "/admin/jobs/artworkslot/"
ADMIN_ARTWORK_URL = "/admin/jobs/artwork/"
UPLOAD_LINK = "https://s3.example.com/presigned-put"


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


def create_slot(job, uploaded_by):
    with patch("apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK):
        spec, _ = SpecFileService.start_upload(job, "spec.pdf", uploaded_by)
    SpecFile.objects.filter(pk=spec.pk).update(status=SpecFileStatus.get_value("READ"))
    spec.refresh_from_db()
    _, [slot] = SpecFileService.confirm(
        spec,
        uploaded_by,
        [
            {
                "number": 1,
                "width_in": Decimal("10.000"),
                "height_in": Decimal("20.000"),
                "bleed_in": Decimal("0.125"),
            }
        ],
    )
    return slot


class ListQueryTests(TestCase):
    """Lists run fixed queries for any number of rows."""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_user(
            email="super@example.com", is_staff=True, is_superuser=True
        )
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.contractor = create_user(email="con@example.com", role=CONTRACTOR)
        cls.company = CompanyService.create_company("Query Co", CLIENT)

    def test_job_lists_run_the_same_queries_for_2_jobs_and_for_20(self):
        api = APIClient()
        api.force_authenticate(self.superuser)
        self.client.force_login(self.superuser)

        for browser, url in ((api, JOBS_URL + "?limit=20"), (self.client, ADMIN_URL)):
            with self.subTest(url=url):
                Job.objects.all().hard_delete()
                create_jobs(self.company, self.contractor, self.pm, 0, 2)
                with CaptureQueriesContext(connection) as two_jobs:
                    self.assertEqual(browser.get(url).status_code, 200)
                create_jobs(self.company, self.contractor, self.pm, 2, 20)
                with self.assertNumQueries(len(two_jobs)):
                    self.assertEqual(browser.get(url).status_code, 200)

    def test_artwork_list_is_one_query(self):
        with patch(
            "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
        ):
            for job in create_jobs(self.company, self.contractor, self.pm, 0, 20):
                slot = create_slot(job, self.pm)
                ArtworkService.start_upload(slot, "art.pdf", self.contractor)

        with self.assertNumQueries(1):
            artworks = ArtworkService.list_artworks(self.pm)
            rows = ArtworkSerializer(artworks, many=True).data
        self.assertEqual(len(rows), 20)

    def test_spec_file_list_is_one_query(self):
        job = create_jobs(self.company, self.contractor, self.pm, 0, 1)[0]
        with patch(
            "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
        ):
            for _ in range(20):
                SpecFileService.start_upload(job, "spec.pdf", self.pm)

        with self.assertNumQueries(1):
            spec_files = SpecFileService.list_spec_files(job)
            rows = SpecFileSerializer(spec_files, many=True).data
        self.assertEqual(len(rows), 20)

    def test_child_admin_lists_run_the_same_queries_for_2_rows_and_for_20(self):
        self.client.force_login(self.superuser)

        def seed(count):
            with patch(
                "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
            ):
                for number in range(count):
                    job = Job.objects.create(
                        job_code=f"CHILD-{number}",
                        name=f"Child {number}",
                        company=self.company,
                        contractor=self.contractor,
                        created_by=self.pm,
                    )
                    slot = create_slot(job, self.pm)
                    ArtworkService.start_upload(slot, "art.pdf", self.contractor)

        for url in (ADMIN_SPEC_FILE_URL, ADMIN_SLOT_URL, ADMIN_ARTWORK_URL):
            with self.subTest(url=url):
                Job.objects.all().hard_delete()
                seed(2)
                with CaptureQueriesContext(connection) as two_rows:
                    self.assertEqual(self.client.get(url).status_code, 200)
                Job.objects.all().hard_delete()
                seed(20)
                with self.assertNumQueries(len(two_rows)):
                    self.assertEqual(self.client.get(url).status_code, 200)


class JobAPITests(TestCase):
    """Jobs API: list, create, retrieve, update, visibility and errors."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con1 = create_user(email="con1@example.com", role=CONTRACTOR)
        cls.con2 = create_user(email="con2@example.com", role=CONTRACTOR)
        cls.company = CompanyService.create_company("API Co", CLIENT)
        cls.job1 = JobService.create_job(
            "J-1", "First Job", cls.company.pk, cls.con1.pk, cls.pm
        )
        cls.job2 = JobService.create_job(
            "J-2", "Second Job", cls.company.pk, cls.con2.pk, cls.pm
        )

    def test_permissions_and_visibility(self):
        self.assertEqual(self.client.get(JOBS_URL).status_code, 401)

        self.client.force_authenticate(self.con1)
        res = self.client.get(JOBS_URL)
        self.assertEqual([j["job_code"] for j in res.data["data"]], ["J-1"])
        assert_error_response(
            self, self.client.get(f"{JOBS_URL}{self.job2.pk}/"), 404, "not_found"
        )
        assert_error_response(
            self,
            self.client.post(JOBS_URL, {}, format="json"),
            403,
            "permission_denied",
        )
        assert_error_response(
            self,
            self.client.patch(f"{JOBS_URL}{self.job1.pk}/", {}, format="json"),
            403,
            "permission_denied",
        )

    def test_create_update_filters_and_pagination(self):
        self.client.force_authenticate(self.pm)

        res = self.client.get(JOBS_URL, {"pagination": "false", "search": "second"})
        self.assertIsNotNone(res.data["pagination"])
        self.assertEqual([j["job_code"] for j in res.data["data"]], ["J-2"])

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
        self.assertEqual(updated.data["data"]["status"], "closed")

        bad = self.client.post(
            JOBS_URL,
            {
                "job_code": "J-BAD",
                "name": "Bad",
                "company_id": str(uuid.uuid4()),
                "contractor_id": str(self.pm.pk),
            },
            format="json",
        )
        assert_error_response(self, bad, 422, "validation_error")

    def test_duplicate_job_code(self):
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
    """Spec file APIs: list, upload link, uploaded callback and confirm."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con = create_user(email="con@example.com", role=CONTRACTOR)
        cls.company = CompanyService.create_company("Spec Co", CLIENT)
        cls.job = JobService.create_job(
            "SPEC-1", "Spec Job", cls.company.pk, cls.con.pk, cls.pm
        )

    def test_spec_file_flow(self):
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
        spec_id = started.data["data"]["spec_file"]["id"]
        self.assertEqual(
            len(self.client.get(f"{JOBS_URL}{self.job.pk}/spec-files/").data["data"]), 1
        )

        with (
            patch("apps.jobs.tasks.read_spec_file_task.delay") as task_delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            uploaded = self.client.post(
                f"{SPEC_FILES_URL}{spec_id}/uploaded/",
                {"file_size": 2048},
                format="json",
            )
        self.assertEqual(uploaded.data["data"]["status"], "reading")
        task_delay.assert_called_once_with(spec_id)

        payload = {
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
                f"{SPEC_FILES_URL}{spec_id}/confirm/", payload, format="json"
            ),
            400,
            "spec_file_not_read",
        )

        SpecFile.objects.filter(pk=spec_id).update(
            status=SpecFileStatus.get_value("READ")
        )
        confirmed = self.client.post(
            f"{SPEC_FILES_URL}{spec_id}/confirm/", payload, format="json"
        )
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(ArtworkSlot.objects.filter(spec_file_id=spec_id).count(), 1)


class ArtworkAPITests(TestCase):
    """Artwork APIs: list, upload link, uploaded, detail, approve and send back."""

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        cls.pm = create_user(email="pm@example.com", role=PROJECT_MANAGER)
        cls.con1 = create_user(email="con1@example.com", role=CONTRACTOR)
        cls.con2 = create_user(email="con2@example.com", role=CONTRACTOR)
        cls.company = CompanyService.create_company("Art Co", CLIENT)
        cls.job = JobService.create_job(
            "ART-1", "Art Job", cls.company.pk, cls.con1.pk, cls.pm
        )
        cls.slot = create_slot(cls.job, cls.pm)

    def test_artwork_flow_and_visibility(self):
        self.client.force_authenticate(self.con1)
        with patch(
            "apps.jobs.services.FileStorage.upload_link", return_value=UPLOAD_LINK
        ):
            v1 = self.client.post(
                f"{SLOTS_URL}{self.slot.pk}/artworks/",
                {"file_name": "wall.pdf"},
                format="json",
            )
        self.assertEqual(v1.status_code, 201)
        art_id = v1.data["data"]["artwork"]["id"]
        self.assertEqual(
            len(self.client.get(f"{SLOTS_URL}{self.slot.pk}/artworks/").data["data"]), 1
        )

        # Another contractor gets 404.
        self.client.force_authenticate(self.con2)
        assert_error_response(
            self, self.client.get(f"{ARTWORKS_URL}{art_id}/"), 404, "not_found"
        )

        # Mark uploaded queues run_checks_task on commit.
        self.client.force_authenticate(self.con1)
        with (
            patch("apps.jobs.tasks.run_checks_task.delay") as task_delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            uploaded = self.client.post(
                f"{ARTWORKS_URL}{art_id}/uploaded/", {"file_size": 4096}, format="json"
            )
        self.assertEqual(uploaded.data["data"]["status"], "checking")
        task_delay.assert_called_once_with(art_id)

        # Decisions require CHECKED status.
        self.client.force_authenticate(self.pm)
        assert_error_response(
            self,
            self.client.post(f"{ARTWORKS_URL}{art_id}/approve/"),
            400,
            "checks_not_finished",
        )

        Artwork.objects.filter(pk=art_id).update(
            status=ArtworkStatus.get_value("CHECKED")
        )
        assert_error_response(
            self,
            self.client.post(f"{ARTWORKS_URL}{art_id}/uploaded/", format="json"),
            400,
            "checks_already_finished",
        )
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
        self.assertEqual(sent_back.data["data"]["status"], "sent_back")

        # Next upload gets version 2 and can be approved once checked.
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
        self.assertEqual(approved.data["data"]["status"], "approved")
