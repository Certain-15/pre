from django.contrib import admin, messages

from apps.authentication.forms import UserAdminForm
from apps.authentication.models import User
from apps.authentication.services import UserService
from apps.base.admin import ServiceAdmin


@admin.register(User)
class UserAdmin(ServiceAdmin):
    """List, add and edit the users of every role."""

    service = UserService
    form = UserAdminForm
    list_display = (
        "email",
        "first_name",
        "last_name",
        "role",
        "is_active",
        "is_superuser",
        "last_login",
    )
    readonly_fields = ("id", "last_login", "created_at", "modified_at")

    def get_queryset(self, request):
        return self.service.list_users()

    def get_readonly_fields(self, request, obj=None):
        # You can't lock yourself out by accident.
        if obj == request.user:
            own_fields = ("role", "is_active", "is_superuser", "is_staff")
            return (*self.readonly_fields, *own_fields)
        return self.readonly_fields

    def perform_create(self, obj, data):
        user, email_sent = self.service.create_user(**data)
        obj.pk = user.pk
        # Only for response_add. Never saved.
        obj.email_sent = email_sent

    def perform_update(self, obj, data):
        user = self.service.get_user(obj.pk)
        self.service.update_user(user, **data)

    def response_add(self, request, obj, post_url_continue=None):
        if not obj.email_sent:
            self.message_user(
                request,
                "The email with the password was not sent. Open the user, set a new "
                "password and give it to them.",
                messages.WARNING,
            )
        return super().response_add(request, obj, post_url_continue)
