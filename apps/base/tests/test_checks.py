from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from django.core.checks.registry import registry
from django.test import SimpleTestCase

from apps.base.checks import check_only_services_write


class OnlyServicesWriteTests(SimpleTestCase):
    """Only the service layer may write to the database."""

    def check_code(self, file_name, code):
        """Return the lines the check refuses, for this code in a file of an app."""

        with TemporaryDirectory() as folder:
            path = Path(folder, file_name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code)
            app_config = SimpleNamespace(name="apps.jobs", path=folder)
            errors = check_only_services_write([app_config])
        return [error.msg.split("py:")[1] for error in errors]

    def test_every_direct_write_is_refused_outside_a_service(self):
        for code, method in (
            ("job.save()", "save"),
            ("super().save(*args)", "save"),
            ("serializer.save()", "save"),
            ("job.delete()", "delete"),
            ("Job.objects.create(name='A')", "create"),
            ("Job.objects.filter(pk=1).update(name='A')", "update"),
            ("queryset.update(name='A')", "update"),
            ("Job.objects.bulk_create(jobs)", "bulk_create"),
            ("Job.objects.get_or_create(name='A')", "get_or_create"),
        ):
            for file_name in (
                "views.py",
                "admin.py",
                "tasks.py",
                "models.py",
                "management/commands/clean.py",
            ):
                with self.subTest(code=code, file_name=file_name):
                    self.assertEqual(
                        self.check_code(file_name, f"\n{code}\n"),
                        [f"2 calls {method}() outside a service."],
                    )

    def test_a_service_a_manager_a_test_and_a_migration_may_write(self):
        for file_name in (
            "services.py",
            "managers.py",
            "tests.py",
            "tests/test_jobs.py",
            "migrations/0002_fill_names.py",
        ):
            with self.subTest(file_name=file_name):
                self.assertEqual(self.check_code(file_name, "job.save()"), [])

    def test_other_calls_with_the_same_names_are_allowed(self):
        code = "context.update(title='A')\nJobService.create_job(name='A')\n"
        self.assertEqual(self.check_code("views.py", code), [])

    def test_django_runs_it_and_this_project_passes(self):
        self.assertIn(check_only_services_write, registry.get_checks())
        self.assertEqual(check_only_services_write(None), [])
