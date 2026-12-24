from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.base.exceptions import CustomException
from apps.base.responses import PaginatedResponse
from apps.base.tests.support import ErrorView, Thing, ThingSerializer


class AnswerTests(SimpleTestCase):
    """Every answer has the same shape, and the user never sees a server error."""

    def get(self, error=None):
        return ErrorView.as_view(error=error)(APIRequestFactory().get("/"))

    def test_success(self):
        self.assertEqual(
            self.get().data,
            {"status": {"code": 200, "message": "Done."}, "data": {"ok": True}},
        )

    def test_business_error_is_shown(self):
        response = self.get(CustomException("Not ready yet.", code="not_ready"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["status"]["message"], "Not ready yet.")
        self.assertEqual(response.data["error"], {"code": "not_ready"})

    @override_settings(SHOW_ERROR_DETAILS=False)
    def test_server_error_is_hidden_in_production(self):
        with self.assertLogs("apps.base.exceptions", "ERROR") as logs:
            response = self.get(KeyError("secret_column"))
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret_column", str(response.data))
        # the real error is not lost: it goes to the log
        self.assertIn("secret_column", logs.output[0])


class PaginatedResponseTests(TestCase):
    """?pagination=false gives every row only on a list that allows it."""

    def setUp(self):
        Thing.objects.create(name="Volt")
        Thing.objects.create(name="Acme")

    def answer(self, **options):
        request = APIRequestFactory().get("/", {"pagination": "false", "limit": 1})
        return PaginatedResponse(
            Thing.objects.all(), ThingSerializer, Request(request), **options
        ).data

    def test_short_list_gives_every_row(self):
        data = self.answer(allow_all_rows=True)
        self.assertIsNone(data["pagination"])
        self.assertEqual(len(data["data"]), 2)

    def test_any_other_list_stays_paged(self):
        data = self.answer()
        self.assertEqual(data["pagination"]["count"], 2)
        self.assertEqual(len(data["data"]), 1)
