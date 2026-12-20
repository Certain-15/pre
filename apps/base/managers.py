from django.db import models
from django.utils import timezone


class SoftDeleteQuerySet(models.QuerySet):
    """Queryset that provides soft-deletion, permanent deletion and restore."""

    def delete(self):
        now = timezone.now()
        deleted_count = self.filter(is_deleted=False).update(
            is_deleted=True, deleted_at=now, modified_at=now
        )

        if not deleted_count:
            return 0, {}

        return deleted_count, {self.model._meta.label: deleted_count}

    def hard_delete(self):
        return super().delete()

    def restore(self):
        now = timezone.now()

        return self.filter(is_deleted=True).update(
            is_deleted=False, deleted_at=None, modified_at=now, restored_at=now
        )


class SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    """Returns active records only."""

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class AllObjectsManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    """Returns all records including soft deleted."""

    pass
