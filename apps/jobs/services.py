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
from apps.preflight.exceptions import FileNotReadable
from apps.preflight.services import PreflightService

CONTRACTOR = RoleChoices.get_value("CONTRACTOR")
MAX_SMALL_INT = 32767
MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024  # 2 GB


class JobService(BaseService):
    """Creates, updates and lists jobs."""

    # A new filter or search field is one more Job field name here.
    FILTER_FIELDS = ("company_id", "contractor_id", "status")
    SEARCH_FIELDS = ("job_code", "name")

    @staticmethod
    def build_storage_key(folder, file_name):
        """Return a unique S3 storage key inside folder."""

        safe_name = Path(file_name).name
        return f"{folder}/{uuid.uuid4()}-{safe_name}"

    @staticmethod
    def validate_file_size(file_size):
        """Raise a validation error (422) if file_size is negative or exceeds 2 GB."""

        if file_size is not None and not (0 <= file_size <= MAX_FILE_SIZE):
            raise ValidationError(
                {"file_size": ["File size must be between 0 bytes and 2 GB."]}
            )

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
    """Handles spec file uploads, reading and slot confirmation."""

    @staticmethod
    def list_spec_files(job=None):
        """Return the spec files, newest first. With a job, only the files of that job."""

        spec_files = SpecFile.objects.select_related(
            "job", "uploaded_by", "confirmed_by"
        )
        return spec_files.filter(job=job) if job else spec_files

    @staticmethod
    def get_spec_file(spec_file_id):
        """Return spec file, for the background task."""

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
        """Create a spec file row with uploading status and return s3 upload url."""

        key = JobService.build_storage_key(f"jobs/{job.pk}/spec-files", file_name)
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
        """Spec file uploaded and queue the reading task."""

        from apps.jobs.tasks import read_spec_file_task

        JobService.validate_file_size(file_size)

        retry = ("UPLOADING", "READING", "READ_FAILED")
        with transaction.atomic():
            spec_file = SpecFile.objects.select_for_update().get(pk=spec_file.pk)
            if spec_file.status not in map(SpecFileStatus.get_value, retry):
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

        try:
            with FileStorage.download(spec_file.file_key) as path:
                read_method, read_values = PreflightService.read_spec_file(path)
            cls.save_changes(
                spec_file,
                read_method=read_method,
                read_values=read_values,
                status=SpecFileStatus.get_value("READ"),
            )
        except FileNotReadable:
            with transaction.atomic():
                cls.save_changes(
                    spec_file, status=SpecFileStatus.get_value("READ_FAILED")
                )
                # MODULE 6, notify(). Is it built? Then remove the # from the lines below.
                # NotificationService.notify(
                #     [spec_file.uploaded_by],
                #     title="We could not read your spec file.",
                #     message=spec_file.file_name,
                # )

    @staticmethod
    def _validate_slots(slots):
        """Validate artwork slot numbers, scales and dimensions."""

        slot_errors = []
        has_errors = False
        for slot in slots:
            errors = {}
            number = slot.get("number")
            scale = slot.get("scale", 1)
            if number is None or not (1 <= number <= MAX_SMALL_INT):
                errors["number"] = [f"Must be between 1 and {MAX_SMALL_INT}."]
            if scale is None or not (1 <= scale <= MAX_SMALL_INT):
                errors["scale"] = [f"Must be between 1 and {MAX_SMALL_INT}."]
            if slot["width_in"] <= 0:
                errors["width_in"] = ["Must be greater than 0."]
            if slot["height_in"] <= 0:
                errors["height_in"] = ["Must be greater than 0."]
            if slot["bleed_in"] < 0:
                errors["bleed_in"] = ["Must be 0 or greater."]
            slot_errors.append(errors)
            if errors:
                has_errors = True

        if has_errors:
            raise ValidationError({"slots": slot_errors})

    @classmethod
    @transaction.atomic
    def confirm(cls, spec_file, confirmed_by, slots):
        """Confirm a read spec file and create its artwork slot."""

        spec_file = SpecFile.objects.select_for_update().get(pk=spec_file.pk)
        if spec_file.status != SpecFileStatus.get_value("READ"):
            raise CustomException(
                "Only a spec file that has been read can be confirmed.",
                code="spec_file_not_read",
            )

        cls._validate_slots(slots)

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


class ArtworkSlotService(BaseService):
    """Lists artwork slots."""

    SEARCH_FIELDS = ("label",)

    @staticmethod
    def list_artwork_slots():
        """Return every slot with its spec file, for Django admin."""

        return ArtworkSlot.objects.select_related("spec_file")


class ArtworkService(BaseService):
    """Checks and decides artworks."""

    FILTER_FIELDS = ("slot_id", "status")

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

        return Artwork.objects.select_related(
            "slot__spec_file__job", "uploaded_by"
        ).get(pk=artwork_id)

    @classmethod
    def get_artwork_for_user(cls, user, artwork_id):
        """Return the artwork if this user may see it. The API answers 404 if not."""

        return cls.list_artworks(user).get(pk=artwork_id)

    @classmethod
    def get_artwork_with_checks(cls, user, artwork_id):
        """Return the artwork with its newest check results in latest_run."""

        artwork = cls.get_artwork_for_user(user, artwork_id)
        artwork.latest_run = PreflightService.get_latest_run(artwork)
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
            key = JobService.build_storage_key(
                f"artwork-slots/{locked_slot.pk}/v{next_version}", safe_name
            )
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

        JobService.validate_file_size(file_size)

        not_checked = ("UPLOADING", "CHECKING", "CHECK_FAILED")
        with transaction.atomic():
            artwork = Artwork.objects.select_for_update().get(pk=artwork.pk)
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

        slot = artwork.slot
        spec = {
            "width_in": float(slot.width_in),
            "height_in": float(slot.height_in),
            "bleed_in": float(slot.bleed_in),
            "scale": slot.scale,
            "colours": slot.colours,
            "job_code": slot.spec_file.job.job_code,
        }
        try:
            with FileStorage.download(artwork.file_key) as path:
                PreflightService.run_checks(artwork, spec, path)
            status, title = "CHECKED", "The checks on your artwork are ready."
        except FileNotReadable:
            status, title = "CHECK_FAILED", "We could not read your artwork file."

        # Both are saved or none: the status and the message go together.
        with transaction.atomic():
            locked = Artwork.objects.select_for_update().get(pk=artwork.pk)
            if locked.status != ArtworkStatus.get_value("CHECKING"):
                return
            cls.save_changes(locked, status=ArtworkStatus.get_value(status))
            # MODULE 6, notify(). Is it built? Then remove the # from the lines below.
            # NotificationService.notify(
            #     [locked.uploaded_by], title=title, message=locked.file_name
            # )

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

        with transaction.atomic():
            artwork = Artwork.objects.select_for_update().get(pk=artwork.pk)
            cls._raise_unless_checked(artwork)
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
