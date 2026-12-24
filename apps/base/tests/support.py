"""A small test-only model, service and admin that use base like a real module would.

The model's table exists only in the test database (apps.base has no migrations).
"""

from django import forms
from django.contrib import admin
from django.db import models
from rest_framework import serializers
from rest_framework.permissions import AllowAny

from apps.base.admin import ServiceAdmin
from apps.base.models import BaseModel
from apps.base.responses import SuccessResponse
from apps.base.services import BaseService
from apps.base.views import CustomAPIView


class Thing(BaseModel):
    """A table that exists only while the tests run. Base has no table of its own."""

    name = models.CharField(max_length=50)
    note = models.CharField(max_length=50, blank=True)


class ThingSerializer(serializers.Serializer):
    name = serializers.CharField()


class ThingService(BaseService):
    SEARCH_FIELDS = ("name",)
    FILTER_FIELDS = ("note",)

    @classmethod
    def list_things(cls):
        return Thing.objects.all()

    @classmethod
    def get_thing(cls, thing_id):
        return Thing.objects.get(pk=thing_id)

    @classmethod
    def create_thing(cls, name, note):
        return Thing.objects.create(name=name, note=note)

    @classmethod
    def update_thing(cls, thing, name, note):
        return cls.save_changes(thing, name=name, note=note)


class ThingAdminForm(forms.ModelForm):
    class Meta:
        model = Thing
        fields = ("name", "note")


@admin.register(Thing)
class ThingAdmin(ServiceAdmin):
    service = ThingService
    form = ThingAdminForm
    list_display = ("name", "note", "created_at")

    def get_queryset(self, request):
        return self.service.list_things()

    def perform_create(self, obj, data):
        thing = self.service.create_thing(**data)
        obj.pk = thing.pk

    def perform_update(self, obj, data):
        self.service.update_thing(self.service.get_thing(obj.pk), **data)


class ErrorView(CustomAPIView):
    """Raises the error it was given, like a view or a service would."""

    permission_classes = [AllowAny]
    error = None

    def get(self, request):
        if self.error:
            raise self.error
        return SuccessResponse(data={"ok": True}, message="Done.")
