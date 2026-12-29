from django.contrib import admin

from apps.base.admin import ServiceAdmin
from apps.jobs.forms import JobAdminForm
from apps.jobs.models import Artwork, ArtworkSlot, Job, SpecFile
from apps.jobs.services import (
    ArtworkService,
    ArtworkSlotService,
    JobService,
    SpecFileService,
)


@admin.register(Job)
class JobAdmin(ServiceAdmin):
    """List and edit jobs. A job is created in the app, by a project manager."""

    service = JobService
    form = JobAdminForm
    list_display = ("job_code", "name", "company", "contractor", "status", "created_at")
    readonly_fields = ("id", "company", "contractor", "created_by", "created_at")

    def get_queryset(self, request):
        return self.service.list_jobs(request.user)

    def has_add_permission(self, request):
        return False

    def perform_update(self, obj, data):
        job = self.service.get_job(obj.pk)
        self.service.update_job(job, **data)


@admin.register(SpecFile)
class SpecFileAdmin(ServiceAdmin):
    """List spec files. Uploads happen through SpecFileService in the app."""

    service = SpecFileService
    list_display = (
        "file_name",
        "job",
        "status",
        "read_method",
        "uploaded_by",
        "created_at",
    )

    def get_queryset(self, request):
        return self.service.list_spec_files()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ArtworkSlot)
class ArtworkSlotAdmin(ServiceAdmin):
    """List artwork slots created when confirming a spec file."""

    service = ArtworkSlotService
    list_display = ("spec_file", "number", "label", "width_in", "height_in", "bleed_in")

    def get_queryset(self, request):
        return self.service.list_artwork_slots()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Artwork)
class ArtworkAdmin(ServiceAdmin):
    """List artworks through ArtworkService. Uploads happen in the app."""

    service = ArtworkService
    list_display = (
        "file_name",
        "slot",
        "version",
        "status",
        "uploaded_by",
        "created_at",
    )

    def get_queryset(self, request):
        return self.service.list_artworks(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
