from django.db import models
from django.db.models.functions import Lower

from apps.base.models import BaseModel
from apps.companies.choices import CompanyKind


class Company(BaseModel):
    """A company we work for."""

    name = models.CharField(
        max_length=150,
        verbose_name="Company Name",
        help_text="Name of the company.",
    )
    kind = models.CharField(
        max_length=20,
        choices=CompanyKind.get_choices(),
        verbose_name="Kind",
        help_text=CompanyKind.get_help_text(),
    )
    email = models.EmailField(
        max_length=254,
        blank=True,
        verbose_name="Email",
        help_text="Optional contact email address of the company.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Company"
        verbose_name_plural = "Companies"
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="company_name_lower_uniq",
                # the error handler sends these two to the user
                violation_error_message="A company with this name already exists.",
                violation_error_code="company_name_taken",
            )
        ]

    def __str__(self):
        return self.name
