from decimal import Decimal

from django.db import models

from apps.base.models import BaseModel
from apps.preflight.choices import CheckCode, CheckLevel


class Rule(BaseModel):
    """The pass marks. There is one row; RuleService creates it on first use."""

    min_ppi = models.PositiveIntegerField(
        default=100,
        verbose_name="Minimum PPI",
        help_text="An image below this, at the real printed size, is not sharp enough.",
    )
    size_tolerance_in = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        default=Decimal("0.125"),
        verbose_name="Size tolerance (in)",
        help_text="How far the artwork size may be from the spec.",
    )
    large_image_gb = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("2.00"),
        verbose_name="Large image (GB)",
        help_text="An image bigger than this when opened gets a note.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Rule"
        verbose_name_plural = "Rules"

    def __str__(self):
        return f"min_ppi={self.min_ppi}"


class CheckRun(BaseModel):
    """One run of the 18 checks on one artwork."""

    artwork = models.ForeignKey(
        "jobs.Artwork",
        on_delete=models.CASCADE,
        related_name="check_runs",
        verbose_name="Artwork",
        help_text="The artwork that was checked.",
    )
    facts = models.JSONField(
        default=dict,
        blank=True,
        verbose_name="Facts",
        help_text="What the reader found in the file: sizes, inks, fonts, images.",
    )
    duration_ms = models.PositiveIntegerField(
        verbose_name="Duration (ms)",
        help_text="How long reading and checking took.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Check run"
        verbose_name_plural = "Check runs"

    def __str__(self):
        return f"Run {self.pk}"


class CheckResult(BaseModel):
    """The result of one check in one run."""

    run = models.ForeignKey(
        CheckRun,
        on_delete=models.CASCADE,
        related_name="results",
        verbose_name="Run",
        help_text="The run this result belongs to.",
    )
    code = models.CharField(
        max_length=30,
        choices=CheckCode.get_choices(),
        verbose_name="Code",
        help_text=CheckCode.get_help_text(),
    )
    level = models.CharField(
        max_length=10,
        choices=CheckLevel.get_choices(),
        verbose_name="Level",
        help_text=CheckLevel.get_help_text(),
    )
    required = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Required",
        help_text="What the spec asks for.",
    )
    actual = models.CharField(
        max_length=200,
        blank=True,
        verbose_name="Actual",
        help_text="What the artwork has.",
    )
    message = models.CharField(
        max_length=300,
        blank=True,
        verbose_name="Message",
        help_text="An extra hint for the user, for example a likely typo.",
    )

    class Meta(BaseModel.Meta):
        verbose_name = "Check result"
        verbose_name_plural = "Check results"
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.code}: {self.level}"
