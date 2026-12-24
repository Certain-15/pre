from django.contrib.auth.models import UserManager

from apps.authentication.choices import RoleChoices
from apps.base.managers import SoftDeleteManager


class CustomUserManager(UserManager, SoftDeleteManager):
    """Custom manager for the custom User model.
    Built on top of UserManager for usual Django user flow and
    SoftDeleteManager for existing soft-delete handling."""

    def _create_user(self, email, first_name, last_name, password, **extra_fields):
        """Create and save a user."""

        if not email:
            raise ValueError("Email address is required.")

        if not first_name:
            raise ValueError("First name is required.")

        if not last_name:
            raise ValueError("Last name is required.")

        # normalize email and full name
        email = email.strip().lower()
        first_name = first_name.strip()
        last_name = last_name.strip()

        user = self.model(
            email=email, first_name=first_name, last_name=last_name, **extra_fields
        )
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_user(self, email, first_name, last_name, password, **extra_fields):
        # Set default values for 'is_staff' and 'is_superuser' for normal users
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)

        # Create the user using _create_user
        return self._create_user(email, first_name, last_name, password, **extra_fields)

    def create_superuser(self, email, first_name, last_name, password, **extra_fields):
        # Ensure that superusers are flagged as is_staff and is_superuser
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", RoleChoices.get_value("ADMIN"))

        # Ensure 'is_staff' and 'is_superuser' are True for a superuser
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        # Create the superuser
        return self._create_user(email, first_name, last_name, password, **extra_fields)

    def get_by_natural_key(self, email):
        """Retrieve a user using case-insensitive lookup on email."""

        return self.get(email=email.strip().lower())
