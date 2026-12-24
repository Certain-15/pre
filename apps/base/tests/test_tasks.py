import re
from unittest.mock import patch

from celery import shared_task
from django.test import SimpleTestCase

from apps.base.exceptions import ExternalServiceError
from apps.base.tasks import BaseTask


@shared_task(base=BaseTask)
def call_outside_service_task():
    raise ExternalServiceError("storage timed out")


class BaseTaskTests(SimpleTestCase):
    # Celery picks a random wait up to the limit; take the limit itself.
    @patch("celery.utils.time.random.randrange", lambda stop: stop - 1)
    def test_outside_service_down_is_retried_for_about_10_minutes(self):
        with self.assertLogs("celery.app.trace", "INFO") as logs:
            result = call_outside_service_task.apply()

        log = "\n".join(logs.output)
        waits = [int(seconds) for seconds in re.findall(r"Retry in (\d+)s", log)]
        self.assertEqual(waits, [20, 40, 80, 160, 320])
        self.assertTrue(result.failed())
