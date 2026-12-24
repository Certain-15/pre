from functools import partial

from django.contrib import admin
from django.contrib.admin.options import IncorrectLookupParameters
from django.core.exceptions import ValidationError


class ServiceFilter(admin.SimpleListFilter):
    """The side filter of one field in the service's FILTER_FIELDS."""

    def __init__(self, field_name, request, params, model, model_admin):
        self.service = model_admin.service
        self.parameter_name = field_name
        self.field = model._meta.get_field(field_name)
        self.title = self.field.verbose_name
        super().__init__(request, params, model, model_admin)

    def lookups(self, request, model_admin):
        """Return the options: the choices, the related rows or the values in use."""

        if self.field.choices:
            return self.field.choices

        if self.field.is_relation:
            # The related model's own admin page, so its rows come from its service.
            page = model_admin.admin_site.get_model_admin(self.field.related_model)
            return [(row.pk, row) for row in page.get_queryset(request)]

        name = self.parameter_name
        rows = model_admin.get_queryset(request).order_by(name)
        return rows.values_list(name, name).distinct()

    def queryset(self, request, queryset):
        try:
            return self.service.apply_filters(
                queryset, {self.parameter_name: self.value()}
            )
        except ValidationError as error:
            # A wrong id typed in the address: Django goes back to the full list.
            raise IncorrectLookupParameters(error) from error


class ServiceAdmin(admin.ModelAdmin):
    """A Django admin page that does everything through its service. No delete.

    Each page sets service, get_queryset, perform_create and perform_update.
    Search and side filters come from the service's SEARCH_FIELDS and FILTER_FIELDS.
    """

    service = None
    list_per_page = 50

    def get_list_filter(self, request):
        return [partial(ServiceFilter, name) for name in self.service.FILTER_FIELDS]

    def get_search_fields(self, request):
        return self.service.SEARCH_FIELDS

    def get_search_results(self, request, queryset, search_term):
        return self.service.apply_filters(queryset, {"search": search_term}), False

    def save_model(self, request, obj, form, change):
        # Django would save obj itself here. obj already holds the new values.
        if change:
            self.perform_update(obj, form.cleaned_data)
        else:
            self.perform_create(obj, form.cleaned_data)

    def perform_create(self, obj, data):
        raise NotImplementedError(
            "Override perform_create() and call the required service."
        )

    def perform_update(self, obj, data):
        raise NotImplementedError(
            "Override perform_update() and call the required service."
        )

    def has_delete_permission(self, request, obj=None):
        return False
