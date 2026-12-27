from celery import shared_task

from apps.base.tasks import BaseTask
from apps.jobs.services import ArtworkService, SpecFileService


@shared_task(base=BaseTask)
def read_spec_file_task(spec_file_id):
    """Read one uploaded spec file."""

    SpecFileService.read_spec_file(spec_file_id)


@shared_task(base=BaseTask)
def run_checks_task(artwork_id):
    """Run the 18 checks on one uploaded artwork."""

    ArtworkService.run_checks(artwork_id)
