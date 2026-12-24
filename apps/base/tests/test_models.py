from django.test import TestCase

from apps.base.services import BaseService
from apps.base.tests.support import Thing, ThingService


class BaseModelAndServiceTests(TestCase):
    def setUp(self):
        self.volt = Thing.objects.create(name="Volt")
        Thing.objects.create(name="Acme")

    def test_delete_hides_the_row_and_restore_brings_it_back(self):
        self.volt.delete()
        self.assertFalse(Thing.objects.filter(pk=self.volt.pk).exists())
        self.assertTrue(Thing.all_objects.filter(pk=self.volt.pk).exists())
        self.volt.restore()
        self.assertTrue(Thing.objects.filter(pk=self.volt.pk).exists())

    def test_save_changes_saves_only_what_changed(self):
        changed = BaseService.save_changes(self.volt, name="Volt", note="new")
        self.assertEqual(changed, ["note"])
        with self.assertNumQueries(0):
            BaseService.save_changes(self.volt, name="Volt")

    def test_apply_filters_searches_in_any_letter_case(self):
        found = ThingService.apply_filters(Thing.objects.all(), {"search": "VOL"})
        self.assertEqual([thing.name for thing in found], ["Volt"])
