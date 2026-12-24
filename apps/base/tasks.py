from celery import Task

from apps.base.exceptions import ExternalServiceError


class BaseTask(Task):
    """Base for every task. Use in the task decorator like:
    @shared_task(base=BaseTask)

    Retries only when an outside service is down or busy
    (ExternalServiceError): up to 5 times, waiting longer each time, about 10
    minutes in total at most. A business error (CustomException) or a bug
    fails at once.

    Work that is useless after a few minutes, like emailing a login code, sets
    a shorter wait: @shared_task(base=BaseTask, retry_backoff=5)

    A task can run more than once (retries, a worker restart), so every task
    must be safe to run twice: check "already done" first.
    """

    abstract = True

    autoretry_for = (ExternalServiceError,)
    max_retries = 5
    retry_backoff = 20  # seconds, doubled each time: 20, 40, 80, 160, 320
    retry_jitter = True  # random wait up to that, so tasks don't all return at once
