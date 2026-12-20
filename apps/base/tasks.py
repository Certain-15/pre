from celery import Task

from apps.base.exceptions import ExternalServiceError


class BaseTask(Task):
    """Base for every task. Use in the task decorator like:
    @shared_task(base=BaseTask)

    Retries only when an outside service is down or busy
    (ExternalServiceError): up to 5 times, waiting longer each time, at most
    10 minutes. A business error (CustomException) or a bug fails at once.

    A task can run more than once (retries, a worker restart), so every task
    must be safe to run twice: check "already done" first.
    """

    abstract = True

    autoretry_for = (ExternalServiceError,)
    max_retries = 5
    retry_backoff = True
    retry_backoff_max = 600  # 10 minutes
    retry_jitter = True
