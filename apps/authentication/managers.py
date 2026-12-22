from django.contrib.auth.models import UserManager

from apps.authentication.choices import RoleChoices
from apps.base.managers import SoftDeleteManager


class CustomUserManager(UserManager, SoftDeleteManager):
    """Creates users who log in with their email. Deleted users are left out."""

    def _create_user(self, email, first_name, last_name, password, **extra_fields):
        if not email:
            raise ValueError("Email address is required.")
        user = self.model(
            email=email.strip().lower(),
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, first_name, last_name, password, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, first_name, last_name, password, **extra_fields)

    def create_superuser(self, email, first_name, last_name, password, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        # Without a role the new admin could open Django admin but no API.
        extra_fields.setdefault("role", RoleChoices.get_value("ADMIN"))
        return self._create_user(email, first_name, last_name, password, **extra_fields)

    def get_by_natural_key(self, email):
        return self.get(email=email.strip().lower())
