from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower

from apps.authentication.choices import OTPPurposeChoices, RoleChoices
from apps.authentication.managers import CustomUserManager
from apps.base.models import BaseModel


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """Stores the login and profile information of a user."""

    email = models.EmailField(
        max_length=254,
        unique=True,
        verbose_name="Email",
        help_text="Email address used for login. Stored in lowercase.",
    )
    first_name = models.CharField(
        max_length=100, verbose_name="First name", help_text="First name of the user."
    )
    last_name = models.CharField(
        max_length=100, verbose_name="Last name", help_text="Last name of the user."
    )
    role = models.CharField(
        max_length=20,
        choices=RoleChoices.get_choices(),
        verbose_name="Role",
        help_text=RoleChoices.get_help_text(),
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name="Is active",
        help_text="Indicates whether a user is active.",
    )
    is_staff = models.BooleanField(
        default=False,
        verbose_name="Is staff",
        help_text="Indicates whether user can access Django admin.",
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = CustomUserManager()

    class Meta(BaseModel.Meta):
        verbose_name = "User"
        verbose_name_plural = "Users"
        constraints = [models.UniqueConstraint(Lower("email"), name="uniq_lower_email")]

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class OTPCode(BaseModel):
    """A one-time code emailed to a user. Only its hash is stored."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="otp_codes",
        verbose_name="User",
        help_text="User the code was sent to.",
    )
    purpose = models.CharField(
        max_length=20,
        choices=OTPPurposeChoices.get_choices(),
        verbose_name="Purpose",
        help_text=OTPPurposeChoices.get_help_text(),
    )
    code_hash = models.CharField(
        max_length=128,
        verbose_name="Code hash",
        help_text="The code, hashed with make_password(). Never the code itself.",
    )
    expires_at = models.DateTimeField(
        verbose_name="Expires at",
        help_text="The code stops working at this time.",
    )
    attempts = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Attempts",
        help_text="Number of wrong tries so far.",
    )
    used_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Used at",
        help_text="When the code was used. A used code never works again.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "OTP Code"
        verbose_name_plural = "OTP Codes"
        indexes = [
            models.Index(
                fields=["user", "purpose", "used_at"],
                name="auth_otp_user_purp_used_idx",
            )
        ]

    def __str__(self):
        return f"{self.user_id} - {self.purpose}"
