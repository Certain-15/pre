from rest_framework.permissions import BasePermission

from apps.authentication.choices import RoleChoices


class RolePermission(BasePermission):
    """Allow only logged-in, active users whose role is in `roles`."""

    roles = ()

    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and user.is_active and user.role in self.roles


class IsAdmin(RolePermission):
    roles = (RoleChoices.get_value("ADMIN"),)


class IsAdminOrProjectManager(RolePermission):
    roles = (
        RoleChoices.get_value("ADMIN"),
        RoleChoices.get_value("PROJECT_MANAGER"),
    )
