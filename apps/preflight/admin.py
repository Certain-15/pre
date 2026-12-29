from django.contrib import admin

from apps.base.admin import ServiceAdmin
from apps.preflight.forms import RuleAdminForm
from apps.preflight.models import Rule
from apps.preflight.services import RuleService


@admin.register(Rule)
class RuleAdmin(ServiceAdmin):
    """Edit the one row of pass marks. RuleService makes the row, so there is no add."""

    service = RuleService
    form = RuleAdminForm
    list_display = ("min_ppi", "size_tolerance_in", "large_image_gb", "modified_at")
    readonly_fields = ("id", "modified_at")

    def get_queryset(self, request):
        return self.service.list_rules()

    def has_add_permission(self, request):
        return False

    def perform_update(self, obj, data):
        self.service.update_rules(**data)
