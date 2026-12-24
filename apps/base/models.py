import uuid

from django.db import models

from apps.base.managers import AllObjectsManager, SoftDeleteManager


class BaseModel(models.Model):
    """Abstract base model providing UUID, timestamps and soft deletion."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        verbose_name="ID",
        help_text="Unique identifier for the record.",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Created at",
        help_text="Date and time when the record was created.",
    )
    modified_at = models.DateTimeField(
        auto_now=True,
        verbose_name="Modified at",
        help_text="Date and time when the record was last modified.",
    )
    is_deleted = models.BooleanField(
        default=False,
        verbose_name="Is deleted",
        help_text="Indicates whether the record has been deleted.",
    )
    deleted_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Deleted at",
        help_text="Date and time when the record was last deleted, if ever.",
    )
    restored_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Restored at",
        help_text="Date and time when the record was last restored, if ever.",
    )

    objects = SoftDeleteManager()
    all_objects = AllObjectsManager()

    def delete(self, using=None, keep_parents=False):
        """Soft delete this instance through the custom QuerySet."""

        queryset = self.__class__.objects.filter(pk=self.pk)

        result = queryset.delete()

        if result[0]:
            self.refresh_from_db(
                using=using,
                fields=[
                    "is_deleted",
                    "deleted_at",
                    "modified_at",
                ],
            )

        return result

    def hard_delete(self, using=None, keep_parents=False):
        """Permanently delete this instance."""

        return super().delete(using=using, keep_parents=keep_parents)

    def restore(self, using=None):
        """Restore this instance through the custom QuerySet."""

        queryset = self.__class__.all_objects.filter(pk=self.pk)

        restored_count = queryset.restore()

        if restored_count:
            self.refresh_from_db(
                using=using,
                fields=[
                    "is_deleted",
                    "deleted_at",
                    "modified_at",
                    "restored_at",
                ],
            )

        return self

    class Meta:
        abstract = True
        ordering = ("-created_at",)
