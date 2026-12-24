from django.contrib import admin

from apps.base.admin import ServiceAdmin
from apps.companies.forms import CompanyAdminForm
from apps.companies.models import Company
from apps.companies.services import CompanyService


@admin.register(Company)
class CompanyAdmin(ServiceAdmin):
    """List, add and edit companies. Everything goes through CompanyService."""

    service = CompanyService
    form = CompanyAdminForm
    list_display = ("name", "kind", "email", "created_at")
    readonly_fields = ("id", "created_at", "modified_at")

    def get_queryset(self, request):
        return self.service.list_companies()

    def perform_create(self, obj, data):
        company = self.service.create_company(**data)
        obj.pk = company.pk

    def perform_update(self, obj, data):
        company = self.service.get_company(obj.pk)
        self.service.update_company(company, **data)
