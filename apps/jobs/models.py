from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

from apps.base.models import BaseModel
from apps.jobs.choices import ArtworkStatus, JobStatus, SpecFileStatus
from apps.preflight.choices import ReadMethod


class Job(BaseModel):
    """One piece of work for a company, done by one contractor."""

    job_code = models.CharField(
        max_length=50,
        verbose_name="Job code",
        help_text="The team's code for the job. No two jobs share one.",
    )
    name = models.CharField(
        max_length=200, verbose_name="Name", help_text="Name of the job."
    )
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.PROTECT,
        related_name="jobs",
        verbose_name="Company",
        help_text="The company this job is for.",
    )
    contractor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contractor_jobs",
        verbose_name="Contractor",
        help_text="The contractor who makes the artworks. Chosen when the job is created.",
    )
    status = models.CharField(
        max_length=20,
        choices=JobStatus.get_choices(),
        default=JobStatus.get_value("OPEN"),
        verbose_name="Status",
        help_text=JobStatus.get_help_text(),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_jobs",
        verbose_name="Created by",
        help_text="User who created the job.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Job"
        verbose_name_plural = "Jobs"
        constraints = [
            models.UniqueConstraint(
                Lower("job_code"),
                name="job_code_lower_uniq",
                violation_error_message="A job with this code already exists.",
                violation_error_code="job_code_taken",
            )
        ]
        indexes = [
            models.Index(
                fields=["contractor", "status"], name="job_contractor_status_idx"
            )
        ]

    def __str__(self):
        return self.job_code


class SpecFile(BaseModel):
    """A file from the project manager that says what to make."""

    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        related_name="spec_files",
        verbose_name="Job",
        help_text="The job this spec file belongs to.",
    )
    file_key = models.CharField(
        max_length=500,
        verbose_name="File key",
        help_text="Where the file is in storage.",
    )
    file_name = models.CharField(
        max_length=255,
        verbose_name="File name",
        help_text="The name the file was uploaded with.",
    )
    file_size = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        verbose_name="File size",
        help_text="Size in bytes. Filled when the upload finishes.",
    )
    status = models.CharField(
        max_length=20,
        choices=SpecFileStatus.get_choices(),
        default=SpecFileStatus.get_value("UPLOADING"),
        verbose_name="Status",
        help_text=SpecFileStatus.get_help_text(),
    )
    read_method = models.CharField(
        max_length=10,
        choices=ReadMethod.get_choices(),
        blank=True,
        verbose_name="Read method",
        help_text=ReadMethod.get_help_text(),
    )
    read_values = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Read values",
        help_text="What the app read: sizes, bleed, scale and colours, before anyone confirms them.",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_spec_files",
        verbose_name="Uploaded by",
        help_text="User who uploaded the file.",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="confirmed_spec_files",
        verbose_name="Confirmed by",
        help_text="Project manager who confirmed what was read.",
    )
    confirmed_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Confirmed at",
        help_text="When it was confirmed.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Spec file"
        verbose_name_plural = "Spec files"

    def __str__(self):
        return self.file_name


class ArtworkSlot(BaseModel):
    """One artwork that a spec file needs, and what that artwork must be."""

    spec_file = models.ForeignKey(
        SpecFile,
        on_delete=models.CASCADE,
        related_name="slots",
        verbose_name="Spec file",
        help_text="The spec file this artwork is made for.",
    )
    number = models.PositiveSmallIntegerField(
        verbose_name="Number",
        help_text="1 for the first artwork of the spec file.",
    )
    label = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Label",
        help_text="Optional name, for example Left wall.",
    )
    width_in = models.DecimalField(
        max_digits=9,
        decimal_places=3,
        verbose_name="Width (in)",
        help_text="Real printed width.",
    )
    height_in = models.DecimalField(
        max_digits=9,
        decimal_places=3,
        verbose_name="Height (in)",
        help_text="Real printed height.",
    )
    bleed_in = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        verbose_name="Bleed (in)",
        help_text="Smallest bleed allowed.",
    )
    scale = models.PositiveSmallIntegerField(
        default=1,
        verbose_name="Scale",
        help_text="12 means the file is drawn at 1:12.",
    )
    colours = models.JSONField(
        default=list,
        blank=True,
        verbose_name="Colours",
        help_text='The Pantone inks the artwork must use, for example ["PANTONE 321 C"].',
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Artwork slot"
        verbose_name_plural = "Artwork slots"
        ordering = ("number",)
        constraints = [
            models.UniqueConstraint(
                fields=["spec_file", "number"],
                name="artwork_slot_exists",
                violation_error_message="The spec file already has an artwork with this number.",
                violation_error_code="artwork_slot_exists",
            )
        ]

    def __str__(self):
        return f"{self.spec_file_id} #{self.number}"


class Artwork(BaseModel):
    """One uploaded version of an artwork."""

    slot = models.ForeignKey(
        ArtworkSlot,
        on_delete=models.CASCADE,
        related_name="artworks",
        verbose_name="Slot",
        help_text="The slot this file was uploaded for.",
    )
    version = models.PositiveSmallIntegerField(
        default=1,
        verbose_name="Version",
        help_text="1 for the first upload, 2 after it was sent back once.",
    )
    file_key = models.CharField(
        max_length=500,
        verbose_name="File key",
        help_text="Where the file is in storage.",
    )
    file_name = models.CharField(
        max_length=255,
        verbose_name="File name",
        help_text="The name the file was uploaded with.",
    )
    file_size = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        verbose_name="File size",
        help_text="Size in bytes. Filled when the upload finishes.",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_artworks",
        verbose_name="Uploaded by",
        help_text="User who uploaded the file.",
    )
    status = models.CharField(
        max_length=20,
        choices=ArtworkStatus.get_choices(),
        default=ArtworkStatus.get_value("UPLOADING"),
        verbose_name="Status",
        help_text=ArtworkStatus.get_help_text(),
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="decided_artworks",
        verbose_name="Decided by",
        help_text="User who approved it or sent it back.",
    )
    decided_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Decided at",
        help_text="When it was approved or sent back.",
    )
    comment = models.TextField(
        blank=True,
        verbose_name="Comment",
        help_text="Why it was sent back.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Artwork"
        verbose_name_plural = "Artworks"
        constraints = [
            models.UniqueConstraint(
                fields=["slot", "version"],
                name="artwork_version_exists",
                violation_error_message="This version of the artwork was already uploaded.",
                violation_error_code="artwork_version_exists",
            )
        ]

    def __str__(self):
        return f"{self.file_name} (v{self.version})"
