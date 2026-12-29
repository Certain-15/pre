from django.core.exceptions import ValidationError
from django.db import transaction

from apps.base.services import BaseService
from apps.preflight.choices import CheckCode, CheckLevel, ReadMethod
from apps.preflight.dummy_data import DUMMY_CHECK_RESULTS, DUMMY_SPEC_VALUES
from apps.preflight.models import CheckResult, CheckRun, Rule


class RuleService(BaseService):
    """Reads and changes the pass marks."""

    @staticmethod
    def get_rules():
        """Return the one row of pass marks, made with the defaults on first use."""

        return Rule.objects.first() or Rule.objects.create()

    @classmethod
    def list_rules(cls):
        """Return the one row as a list, for Django admin."""

        return Rule.objects.filter(pk=cls.get_rules().pk)

    @staticmethod
    def validate_pass_marks(**pass_marks):
        """Raise a validation error (422) on every pass mark that is 0 or less."""

        errors = {
            field: ["Must be greater than 0."]
            for field, value in pass_marks.items()
            if value is not None and value <= 0
        }
        if errors:
            raise ValidationError(errors)

    @classmethod
    def update_rules(cls, **pass_marks):
        """Save the sent pass marks that changed, and return the row.

        pass_marks are Rule fields: update_rules(min_ppi=120).
        """

        cls.validate_pass_marks(**pass_marks)
        rules = cls.get_rules()
        cls.save_changes(rules, **pass_marks)
        return rules


class PreflightService:
    """Checks an artwork and reads a spec file. Dummy answers for now."""

    @staticmethod
    def run_checks(artwork, spec, path):
        """Save the 18 dummy results as one run and return it.

        spec and path are not used yet. The real checks will need them.
        """

        # Both are saved or none. The results are one insert, not one per check.
        with transaction.atomic():
            run = CheckRun.objects.create(artwork=artwork, duration_ms=0)
            CheckResult.objects.bulk_create(
                CheckResult(
                    run=run,
                    code=CheckCode.get_value(code),
                    level=CheckLevel.get_value(level),
                    required=required,
                    actual=actual,
                    message=message,
                )
                for code, level, required, actual, message in DUMMY_CHECK_RESULTS
            )
        return run

    @staticmethod
    def read_spec_file(path):
        """Return how the spec file was read and the dummy values.

        path is not used yet. The real reading will need it.
        """

        return ReadMethod.get_value("LIBRARY"), DUMMY_SPEC_VALUES

    @staticmethod
    def get_latest_run(artwork):
        """Return the newest run with all its results, in two queries, or None."""

        runs = CheckRun.objects.prefetch_related("results")
        return runs.filter(artwork=artwork).first()
