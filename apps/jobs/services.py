import uuid
from pathlib import Path

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.authentication.choices import RoleChoices
from apps.authentication.services import UserService
from apps.base.exceptions import CustomException
from apps.base.services import BaseService
from apps.base.storage import FileStorage
from apps.companies.services import CompanyService
from apps.jobs.choices import ArtworkStatus, SpecFileStatus
from apps.jobs.models import Artwork, ArtworkSlot, Job, SpecFile

# MODULE 6, notify(). Is it built? Then remove the # from the lines below.
# from apps.notifications.services import NotificationService
# MODULE 5, preflight. Is it built? Then remove the # from the lines below.
# from apps.preflight.exceptions import FileNotReadable
# from apps.preflight.services import PreflightService

CONTRACTOR = RoleChoices.get_value("CONTRACTOR")


class JobService(BaseService):
    """Creates, updates and lists jobs."""

    # A new filter or search field is one more Job field name here.
    FILTER_FIELDS = ("company_id", "contractor_id", "status")
    SEARCH_FIELDS = ("job_code", "name")

    @classmethod
    def list_jobs(cls, user, filters=None):
        """Return the jobs this user may see, newest first, with search and filters.

        A contractor sees only their own jobs. Every other list of this module asks
        this method, so the rule is written once.
        """

        # The company and the contractor come in the same query, not one per job.
        jobs = Job.objects.select_related("company", "contractor")
        if user.role == CONTRACTOR:
            jobs = jobs.filter(contractor=user)
        return cls.apply_filters(jobs, filters)

    @staticmethod
    def get_job(job_id):
        """Return any job, for Django admin. An API uses get_job_for_user."""

        return Job.objects.get(pk=job_id)

    @classmethod
    def get_job_for_user(cls, user, job_id):
        """Return the job if this user may see it. The API answers 404 if not."""

        return cls.list_jobs(user).get(pk=job_id)

    @staticmethod
    def list_contractors():
        """Return the users a job can be given to: active contractors."""

        return UserService.list_users({"role": CONTRACTOR, "is_active": True})

    @classmethod
    def create_job(cls, job_code, name, company_id, contractor_id, created_by):
        """Create the job and give it to its contractor.

        Raises a validation error (422) on "company_id" or "contractor_id" if there
        is no such company or active contractor. A taken job code is refused by the
        database, and the API error handler answers job_code_taken (400).
        """

        company = CompanyService.list_companies().filter(pk=company_id).first()
        contractor = cls.list_contractors().filter(pk=contractor_id).first()
        errors = {}
        if company is None:
            errors["company_id"] = ["Company not found."]
        if contractor is None:
            errors["contractor_id"] = ["Contractor not found."]
        if errors:
            raise ValidationError(errors)

        return Job.objects.create(
            job_code=job_code,
            name=name,
            company=company,
            contractor=contractor,
            created_by=created_by,
        )

    @classmethod
    def update_job(cls, job, job_code=None, name=None, status=None):
        """Save the sent fields that changed. A field left as None is not touched."""

        cls.save_changes(job, job_code=job_code, name=name, status=status)
        return job


class SpecFileService(BaseService):
    """Handles spec file uploads, reading triggers and slot confirmation."""

    @staticmethod
    def _build_storage_key(job_id, file_name):
        safe_name = Path(file_name).name
        return f"jobs/{job_id}/spec-files/{uuid.uuid4()}-{safe_name}"

    @staticmethod
    def list_spec_files(job):
        """Return spec files for a job, newest first, with uploader and confirmer."""

        return SpecFile.objects.select_related("uploaded_by", "confirmed_by").filter(
            job=job
        )

    @staticmethod
    def get_spec_file(spec_file_id):
        """Return any spec file, for the background task."""

        return SpecFile.objects.select_related("uploaded_by", "confirmed_by").get(
            pk=spec_file_id
        )

    @staticmethod
    def get_spec_file_for_user(user, spec_file_id):
        """Return the spec file if its job is visible to this user."""

        return (
            SpecFile.objects.select_related("uploaded_by", "confirmed_by")
            .filter(job__in=JobService.list_jobs(user))
            .get(pk=spec_file_id)
        )

    @classmethod
    def start_upload(cls, job, file_name, uploaded_by):
        """Create a spec file row in UPLOADING state and return its S3 upload URL."""

        key = cls._build_storage_key(job.pk, file_name)
        upload_url = FileStorage.upload_link(key)
        spec_file = SpecFile.objects.create(
            job=job,
            file_key=key,
            file_name=Path(file_name).name,
            uploaded_by=uploaded_by,
        )
        return spec_file, upload_url

    @classmethod
    def mark_uploaded(cls, spec_file, file_size=None):
        """Mark spec file uploaded and queue the reading task after commit."""

        from apps.jobs.tasks import read_spec_file_task

        retryable = ("UPLOADING", "READING", "READ_FAILED")
        if spec_file.status not in map(SpecFileStatus.get_value, retryable):
            raise CustomException(
                "This spec file has already been read.",
                code="spec_file_already_read",
            )

        cls.save_changes(
            spec_file,
            file_size=file_size,
            status=SpecFileStatus.get_value("READING"),
        )
        transaction.on_commit(lambda: read_spec_file_task.delay(str(spec_file.pk)))
        return spec_file

    @classmethod
    def read_spec_file(cls, spec_file_id):
        """Read a spec file in the background. Safe to run twice."""

        spec_file = cls.get_spec_file(spec_file_id)
        if spec_file.status != SpecFileStatus.get_value("READING"):
            return

        # MODULE 5, preflight. Is it built? Then remove the # from the lines below.
        # try:
        #     with FileStorage.download(spec_file.file_key) as path:
        #         read_method, read_values = PreflightService.read_spec_file(path)
        #     cls.save_changes(
        #         spec_file,
        #         read_method=read_method,
        #         read_values=read_values,
        #         status=SpecFileStatus.get_value("READ"),
        #     )
        # except FileNotReadable:
        #     cls.save_changes(
        #         spec_file, status=SpecFileStatus.get_value("READ_FAILED")
        #     )

    @classmethod
    @transaction.atomic
    def confirm(cls, spec_file, confirmed_by, slots):
        """Confirm a read spec file and create its artwork slots in one bulk insert."""

        if spec_file.status != SpecFileStatus.get_value("READ"):
            raise CustomException(
                "Only a spec file that has been read can be confirmed.",
                code="spec_file_not_read",
            )

        cls.save_changes(
            spec_file,
            status=SpecFileStatus.get_value("CONFIRMED"),
            confirmed_by=confirmed_by,
            confirmed_at=timezone.now(),
        )
        created_slots = ArtworkSlot.objects.bulk_create(
            [ArtworkSlot(spec_file=spec_file, **slot_data) for slot_data in slots]
        )
        return spec_file, created_slots


class ArtworkService(BaseService):
    """Uploads, checks and decides artworks."""

    FILTER_FIELDS = ("slot_id", "status")

    @staticmethod
    def _build_storage_key(slot_id, version, file_name):
        safe_name = Path(file_name).name
        return f"artwork-slots/{slot_id}/v{version}-{uuid.uuid4()}-{safe_name}"

    @staticmethod
    def get_slot_for_user(user, slot_id):
        """Return an artwork slot if its job is visible to this user."""

        return (
            ArtworkSlot.objects.select_related("spec_file__job")
            .filter(spec_file__job__in=JobService.list_jobs(user))
            .get(pk=slot_id)
        )

    @classmethod
    def list_artworks(cls, user, filters=None):
        """Return the artworks of the jobs this user may see, newest first."""

        artworks = Artwork.objects.select_related("slot", "uploaded_by").filter(
            slot__spec_file__job__in=JobService.list_jobs(user)
        )
        return cls.apply_filters(artworks, filters)

    @staticmethod
    def get_artwork(artwork_id):
        """Return any artwork, for the task. An API uses get_artwork_for_user."""

        return Artwork.objects.select_related("slot", "uploaded_by").get(pk=artwork_id)

    @classmethod
    def get_artwork_for_user(cls, user, artwork_id):
        """Return the artwork if this user may see it. The API answers 404 if not."""

        return cls.list_artworks(user).get(pk=artwork_id)

    @classmethod
    def get_artwork_with_checks(cls, user, artwork_id):
        """Return the artwork with its newest check results in latest_run."""

        artwork = cls.get_artwork_for_user(user, artwork_id)
        # MODULE 5, preflight. Is it built? Then remove the # from the lines below.
        # artwork.latest_run = PreflightService.get_latest_run(artwork)
        return artwork

    @classmethod
    def start_upload(cls, slot, file_name, uploaded_by):
        """Reserve the next version under lock and return its S3 upload URL."""

        safe_name = Path(file_name).name
        with transaction.atomic():
            locked_slot = ArtworkSlot.objects.select_for_update().get(pk=slot.pk)
            last_version = (
                Artwork.objects.filter(slot=locked_slot)
                .aggregate(max_version=Max("version"))
                .get("max_version")
                or 0
            )
            next_version = last_version + 1
            key = cls._build_storage_key(locked_slot.pk, next_version, safe_name)
            artwork = Artwork.objects.create(
                slot=locked_slot,
                version=next_version,
                file_key=key,
                file_name=safe_name,
                uploaded_by=uploaded_by,
            )

        upload_url = FileStorage.upload_link(key)
        return artwork, upload_url

    @classmethod
    def mark_uploaded(cls, artwork, file_size=None):
        """The browser finished sending the file to storage: start the checks.

        Calling it again before the checks finish starts them again, so an artwork
        never stays on "checking". After that: checks_already_finished (400).
        """

        # Imported here because tasks.py imports this file.
        from apps.jobs.tasks import run_checks_task

        not_checked = ("UPLOADING", "CHECKING", "CHECK_FAILED")
        if artwork.status not in map(ArtworkStatus.get_value, not_checked):
            raise CustomException(
                "The checks are already finished.", code="checks_already_finished"
            )

        cls.save_changes(
            artwork,
            file_size=file_size,
            status=ArtworkStatus.get_value("CHECKING"),
        )
        # Queued only after the save is final, so the worker always finds it.
        transaction.on_commit(lambda: run_checks_task.delay(str(artwork.pk)))
        return artwork

    @classmethod
    def run_checks(cls, artwork_id):
        """Run the 18 checks on the artwork and tell the uploader.

        Safe to run twice: an artwork that is not waiting for checks is left alone.
        A file that cannot be read becomes check_failed.
        """

        artwork = cls.get_artwork(artwork_id)
        if artwork.status != ArtworkStatus.get_value("CHECKING"):
            return

        # MODULE 5, preflight. Is it built? Then remove the # from the lines below.
        # slot = artwork.slot
        # spec = {
        #     "width_in": float(slot.width_in),
        #     "height_in": float(slot.height_in),
        #     "bleed_in": float(slot.bleed_in),
        #     "scale": slot.scale,
        #     "colours": slot.colours,
        # }
        # try:
        #     with FileStorage.download(artwork.file_key) as path:
        #         PreflightService.run_checks(artwork, spec, path)
        #     status, title = "CHECKED", "The checks on your artwork are ready."
        # except FileNotReadable:
        #     status, title = "CHECK_FAILED", "We could not read your artwork file."
        #
        # # Both are saved or none: the status and the message go together.
        # with transaction.atomic():
        #     cls.save_changes(artwork, status=ArtworkStatus.get_value(status))
        #     # MODULE 6, notify(). Is it built? Then remove the # from the lines below.
        #     # NotificationService.notify(
        #     #     [artwork.uploaded_by], title=title, message=artwork.file_name
        #     # )

    @classmethod
    def approve(cls, artwork, decided_by):
        """Approve the artwork and tell its uploader."""

        return cls._save_decision(
            artwork, "APPROVED", decided_by, title="Your artwork was approved."
        )

    @classmethod
    def send_back(cls, artwork, decided_by, comment):
        """Send the artwork back to its uploader with a comment."""

        return cls._save_decision(
            artwork,
            "SENT_BACK",
            decided_by,
            title="Your artwork was sent back.",
            comment=comment,
        )

    @staticmethod
    def _raise_unless_checked(artwork):
        """Raise checks_not_finished (400) unless the artwork waits for a decision."""

        if artwork.status != ArtworkStatus.get_value("CHECKED"):
            raise CustomException(
                "Only an artwork whose checks are finished can be decided.",
                code="checks_not_finished",
            )

    @classmethod
    def _save_decision(cls, artwork, decision, decided_by, title, comment=""):
        """Save who decided what, and tell the uploader. Both are saved or none."""

        cls._raise_unless_checked(artwork)
        with transaction.atomic():
            cls.save_changes(
                artwork,
                status=ArtworkStatus.get_value(decision),
                decided_by=decided_by,
                decided_at=timezone.now(),
                comment=comment,
            )
            # MODULE 6, notify(). Is it built? Then remove the # from the lines below.
            # NotificationService.notify(
            #     [artwork.uploaded_by], title=title, message=comment or artwork.file_name
            # )
        return artwork
