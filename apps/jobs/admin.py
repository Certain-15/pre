from django.contrib import admin

from apps.base.admin import ServiceAdmin
from apps.jobs.forms import JobAdminForm
from apps.jobs.models import Job
from apps.jobs.services import JobService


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
