from django.conf import settings
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.authentication.choices import RoleChoices


class IsAPIUser(BasePermission):
    """Allow access only to active users of the API login (settings.LOGINS)."""

    roles = settings.LOGINS["api"]["roles"]

    def has_permission(self, request, view):
        user = request.user

        return user.is_authenticated and user.is_active and user.role in self.roles


class IsAdmin(IsAPIUser):
    """Only the Admin role."""

    roles = [RoleChoices.get_value("ADMIN")]


class IsAdminOrProjectManager(IsAPIUser):
    """The Admin and Project Manager roles."""

    roles = [RoleChoices.get_value("ADMIN"), RoleChoices.get_value("PROJECT_MANAGER")]


class IsSuperuserOrReadOnly(IsAdmin):
    """Every admin may read. Only a superuser may add or edit."""

    def has_permission(self, request, view):
        is_admin = super().has_permission(request, view)
        return is_admin and (
            request.method in SAFE_METHODS or request.user.is_superuser
        )
