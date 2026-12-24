from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.base.tests.support import Thing, ThingService


class ServiceAdminTests(TestCase):
    """A Django admin page on ServiceAdmin does everything through its service."""

    def setUp(self):
        self.volt = Thing.objects.create(name="Volt", note="red")
        Thing.objects.create(name="Acme", note="blue")
        user_model = get_user_model()
        admin_user = user_model.objects.create(
            **{user_model.USERNAME_FIELD: "admin@example.com"},
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(admin_user)

    def test_search_and_side_filter_go_through_the_service(self):
        list_url = reverse("admin:base_thing_changelist")
        for query, shown in (({"q": "VOL"}, ["Volt"]), ({"note": "blue"}, ["Acme"])):
            with self.subTest(query=query):
                rows = self.client.get(list_url, query).context["cl"].queryset
                self.assertEqual([thing.name for thing in rows], shown)

    def test_list_runs_the_same_queries_for_any_number_of_rows(self):
        list_url = reverse("admin:base_thing_changelist")
        with CaptureQueriesContext(connection) as few_rows:
            self.client.get(list_url)
        Thing.objects.bulk_create(Thing(name=f"Thing {number}") for number in range(20))
        with self.assertNumQueries(len(few_rows)):
            self.client.get(list_url)

    def test_add_and_edit_call_the_service_and_delete_is_off(self):
        with patch.object(
            ThingService, "create_thing", wraps=ThingService.create_thing
        ) as create_thing:
            self.client.post(reverse("admin:base_thing_add"), {"name": "Zap"})
        create_thing.assert_called_once_with(name="Zap", note="")

        change_url = reverse("admin:base_thing_change", args=[self.volt.pk])
        with patch.object(
            ThingService, "update_thing", wraps=ThingService.update_thing
        ) as update_thing:
            self.client.post(change_url, {"name": "Volt", "note": "green"})
        update_thing.assert_called_once()
        self.volt.refresh_from_db()
        self.assertEqual(self.volt.note, "green")

        delete_url = reverse("admin:base_thing_delete", args=[self.volt.pk])
        with self.assertLogs("django.request", "WARNING"):
            self.assertEqual(self.client.get(delete_url).status_code, 403)
