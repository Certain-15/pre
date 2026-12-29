import re
import time

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.base.services import BaseService
from apps.preflight.choices import CheckCode, CheckLevel
from apps.preflight.models import CheckResult, CheckRun, Rule
from apps.preflight.readers import ArtworkReader, SpecFileReader

VALID_SPOT_NAME_RE = re.compile(r"^PANTONE\s+[A-Z0-9]+\s+[CU]$", re.IGNORECASE)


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


class CheckService:
    """The 18 checks. Each one compares a fact of the file with the spec."""

    # A new check = one method below and its name here.
    CHECKS = (
        "check_size",
        "check_bleed",
        "check_spot_missing",
        "check_spot_extra",
        "check_spot_name",
        "check_spot_rgb",
        "check_colour_mode",
        "check_profile",
        "check_rgb_images",
        "check_main_image_resolution",
        "check_image_resolution",
        "check_fonts",
        "check_large_image",
        "check_print_page",
        "check_report_missing",
        "check_report_match",
        "check_report_value",
        "check_job_code",
    )
    REPORT_CHECKS = ("check_report_missing", "check_report_match", "check_report_value")

    @staticmethod
    def _result(code, level, required="", actual="", message=""):
        return {
            "code": CheckCode.get_value(code),
            "level": CheckLevel.get_value(level),
            "required": required,
            "actual": actual,
            "message": message,
        }

    @staticmethod
    def _one_digit_typo(wanted, candidates):
        """Return candidate if it differs from wanted by a single digit."""

        wanted_digits = re.findall(r"\d+", wanted)
        if len(wanted_digits) != 1:
            return None
        target = wanted_digits[0]
        for candidate in candidates:
            cand_digits = re.findall(r"\d+", candidate)
            if len(cand_digits) != 1 or len(cand_digits[0]) != len(target):
                continue
            diffs = sum(a != b for a, b in zip(target, cand_digits[0]))
            if diffs == 1:
                return candidate
        return None

    @classmethod
    def run_all(cls, spec, page, rules, file_name="", report=None):
        """Return the result of every applicable check, as CheckResult values.

        Report checks run only when an Adobe report is present (15 results without
        one, 18 with one).
        """

        results = []
        for name in cls.CHECKS:
            if name in cls.REPORT_CHECKS and report is None:
                continue
            method = getattr(cls, name)
            results.append(
                method(spec, page, rules, file_name=file_name, report=report)
            )
        return results

    @classmethod
    def check_size(cls, spec, page, rules, **kwargs):
        """Is the artwork the size the spec asks for?"""

        width = round(page["width_in"] * spec["scale"], 3)
        height = round(page["height_in"] * spec["scale"], 3)
        allowed = float(rules.size_tolerance_in)

        def is_size(wanted_width, wanted_height):
            return (
                abs(width - wanted_width) <= allowed
                and abs(height - wanted_height) <= allowed
            )

        if is_size(spec["width_in"], spec["height_in"]):
            level = "PASS"
        elif is_size(spec["height_in"], spec["width_in"]):
            level = "WARNING"  # the right size, but turned on its side
        else:
            level = "FAIL"

        return cls._result(
            "SIZE",
            level,
            required=f'{spec["width_in"]:g} x {spec["height_in"]:g} in',
            actual=f"{width:g} x {height:g} in",
        )

    @classmethod
    def check_bleed(cls, spec, page, rules, **kwargs):
        """Does the artwork have at least the bleed the spec asks for?"""

        # Rounded like the spec, so 0.99999 in is not refused when 1 in is asked.
        bleed = round(page["bleed_in"] * spec["scale"], 3)
        level = "PASS" if bleed >= spec["bleed_in"] else "FAIL"
        return cls._result(
            "BLEED",
            level,
            required=f'at least {spec["bleed_in"]:g} in',
            actual=f"{bleed:g} in",
        )

    @classmethod
    def check_spot_missing(cls, spec, page, rules, **kwargs):
        """Every Pantone colour of the spec must be on the print page."""

        wanted = [c.strip().upper() for c in spec.get("colours", [])]
        found = [s["name"].strip().upper() for s in page.get("spot_colours", [])]
        missing = [c for c in wanted if c not in found]
        if not missing:
            return cls._result("SPOT_MISSING", "PASS")

        hints = []
        for colour in missing:
            typo = cls._one_digit_typo(colour, found)
            if typo:
                hints.append(f"Possible typo: {typo}.")
        return cls._result(
            "SPOT_MISSING",
            "FAIL",
            required=", ".join(missing),
            actual="none",
            message=" ".join(hints),
        )

    @classmethod
    def check_spot_extra(cls, spec, page, rules, **kwargs):
        """Warn on Pantone spot colours that are not in the spec."""

        wanted = {c.strip().upper() for c in spec.get("colours", [])}
        extras = [
            s["name"]
            for s in page.get("spot_colours", [])
            if s["name"].strip().upper() not in wanted
        ]
        if not extras:
            return cls._result("SPOT_EXTRA", "PASS", required="none", actual="none")
        return cls._result(
            "SPOT_EXTRA", "WARNING", required="none", actual=", ".join(extras)
        )

    @classmethod
    def check_spot_name(cls, spec, page, rules, **kwargs):
        """Spot colour names must look like 'PANTONE 214 C' or 'PANTONE 214 U'."""

        bad = [
            s["name"]
            for s in page.get("spot_colours", [])
            if not VALID_SPOT_NAME_RE.match(s["name"].strip())
        ]
        if not bad:
            return cls._result("SPOT_NAME", "PASS")
        return cls._result("SPOT_NAME", "WARNING", actual=", ".join(bad))

    @classmethod
    def check_spot_rgb(cls, spec, page, rules, **kwargs):
        """No Pantone colour may be defined in RGB."""

        rgb_spots = [
            s["name"]
            for s in page.get("spot_colours", [])
            if s.get("space") == "/DeviceRGB"
        ]
        if not rgb_spots:
            return cls._result("SPOT_RGB", "PASS")
        return cls._result("SPOT_RGB", "WARNING", actual=", ".join(rgb_spots))

    @classmethod
    def check_colour_mode(cls, spec, page, rules, **kwargs):
        """The file should use CMYK."""

        has_cmyk = page.get("has_cmyk", False)
        return cls._result(
            "COLOUR_MODE",
            "PASS" if has_cmyk else "WARNING",
            required="CMYK",
            actual="CMYK" if has_cmyk else "non-CMYK",
        )

    @classmethod
    def check_profile(cls, spec, page, rules, **kwargs):
        """The file should have a colour profile attached."""

        has_profile = page.get("has_profile", False)
        return cls._result(
            "PROFILE",
            "PASS" if has_profile else "WARNING",
            required="attached",
            actual="attached" if has_profile else "none",
        )

    @classmethod
    def check_rgb_images(cls, spec, page, rules, **kwargs):
        """No RGB images on a print page."""

        rgb_names = [img["name"] for img in page.get("images", []) if img.get("is_rgb")]
        if not rgb_names:
            return cls._result("RGB_IMAGES", "PASS", required="none", actual="none")
        return cls._result(
            "RGB_IMAGES", "WARNING", required="none", actual=", ".join(rgb_names)
        )

    @classmethod
    def check_main_image_resolution(cls, spec, page, rules, **kwargs):
        """Largest image PPI / scale must meet rules.min_ppi."""

        images = page.get("images", [])
        if not images:
            return cls._result("MAIN_IMAGE_RESOLUTION", "PASS")
        main = max(
            images, key=lambda i: i.get("pixel_width", 0) * i.get("pixel_height", 0)
        )
        effective_ppi = round(main.get("ppi", 0) / max(spec["scale"], 1), 1)
        level = "PASS" if effective_ppi >= rules.min_ppi else "FAIL"
        return cls._result(
            "MAIN_IMAGE_RESOLUTION",
            level,
            required=f"at least {rules.min_ppi} ppi",
            actual=f"{effective_ppi:g} ppi",
        )

    @classmethod
    def check_image_resolution(cls, spec, page, rules, **kwargs):
        """All remaining images must meet rules.min_ppi / scale."""

        images = page.get("images", [])
        if len(images) <= 1:
            return cls._result("IMAGE_RESOLUTION", "PASS")
        main = max(
            images, key=lambda i: i.get("pixel_width", 0) * i.get("pixel_height", 0)
        )
        low = []
        for img in images:
            if img is main:
                continue
            effective_ppi = round(img.get("ppi", 0) / max(spec["scale"], 1), 1)
            if effective_ppi < rules.min_ppi:
                low.append(f'{img["name"]} ({effective_ppi:g} ppi)')
        if not low:
            return cls._result("IMAGE_RESOLUTION", "PASS")
        return cls._result(
            "IMAGE_RESOLUTION",
            "WARNING",
            required=f"at least {rules.min_ppi} ppi",
            actual=", ".join(low),
        )

    @classmethod
    def check_fonts(cls, spec, page, rules, **kwargs):
        """All text must use embedded fonts."""

        missing = page.get("missing_fonts", [])
        if not missing:
            return cls._result("FONTS", "PASS")
        return cls._result("FONTS", "FAIL", actual=", ".join(missing))

    @classmethod
    def check_large_image(cls, spec, page, rules, **kwargs):
        """Flag images at or above rules.large_image_gb when uncompressed."""

        limit = float(rules.large_image_gb)
        large = [
            f'{img["name"]} ({img["uncompressed_gb"]:.2f} GB)'
            for img in page.get("images", [])
            if img.get("uncompressed_gb", 0) >= limit
        ]
        if not large:
            return cls._result("LARGE_IMAGE", "PASS", required=f"up to {limit:g} GB")
        return cls._result(
            "LARGE_IMAGE",
            "NOTE",
            required=f"up to {limit:g} GB",
            actual=", ".join(large),
        )

    @classmethod
    def check_print_page(cls, spec, page, rules, **kwargs):
        """There must be at least one page to print."""

        has_print_page = spec.get("has_print_page", page.get("is_print_page", True))
        return cls._result("PRINT_PAGE", "PASS" if has_print_page else "FAIL")

    @classmethod
    def check_report_missing(cls, spec, page, rules, report=None, **kwargs):
        """Adobe report must list no missing fonts or links."""

        missing = [
            *report.get("missing_fonts", []),
            *report.get("missing_links", []),
        ]
        if not missing:
            return cls._result("REPORT_MISSING", "PASS")
        return cls._result("REPORT_MISSING", "FAIL", actual=", ".join(missing)[:200])

    @classmethod
    def check_report_match(cls, spec, page, rules, report=None, **kwargs):
        """Adobe report facts must match the artwork."""

        mismatches = report.get("mismatches", [])
        if not mismatches:
            return cls._result("REPORT_MATCH", "PASS")
        return cls._result(
            "REPORT_MATCH", "WARNING", actual=", ".join(mismatches)[:200]
        )

    @classmethod
    def check_report_value(cls, spec, page, rules, report=None, **kwargs):
        """Adobe report must contain no impossible values (e.g. negative size)."""

        bad = report.get("negative_values", [])
        if not bad:
            return cls._result("REPORT_VALUE", "PASS")
        return cls._result("REPORT_VALUE", "NOTE", actual=", ".join(bad)[:200])

    @classmethod
    def check_job_code(cls, spec, page, rules, file_name="", **kwargs):
        """Job code should appear in the uploaded file name."""

        job_code = spec.get("job_code", "")
        if not job_code:
            return cls._result("JOB_CODE", "PASS")
        found = job_code.lower() in file_name.lower()
        return cls._result(
            "JOB_CODE",
            "PASS" if found else "NOTE",
            required=job_code,
            actual=file_name[:200],
        )


class PreflightService:
    """Reads a file, runs the checks and saves the results."""

    @staticmethod
    def _pick_print_page(pages):
        """Return the last printable page, or None if none exist."""

        for page in reversed(pages):
            if page.get("is_print_page", True):
                return page
        return None

    @classmethod
    def run_checks(cls, artwork, spec, path):
        """Run every applicable check on the file at path and return the saved run.

        Raises FileNotReadable if the file cannot be opened.
        """

        started = time.monotonic()
        rules = RuleService.get_rules()
        facts = ArtworkReader.read(path)
        pages = facts["pages"]
        if not pages:
            raise ValidationError({"file": ["The artwork file has no pages."]})

        print_page = cls._pick_print_page(pages)
        page = print_page or pages[-1]
        check_spec = {**spec, "has_print_page": print_page is not None}
        results = CheckService.run_all(
            check_spec,
            page,
            rules,
            file_name=getattr(artwork, "file_name", facts.get("file_name", "")),
            report=facts.get("report"),
        )

        # Both are saved or none. The results are one insert, not one per check.
        with transaction.atomic():
            run = CheckRun.objects.create(
                artwork=artwork,
                facts=facts,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            CheckResult.objects.bulk_create(
                CheckResult(run=run, **result) for result in results
            )
        return run

    @staticmethod
    def read_spec_file(path):
        """Read a spec file via pypdfium2 text extraction, falling back to OCR."""

        return SpecFileReader.read(path)

    @staticmethod
    def get_latest_run(artwork):
        """Return the newest run with all its results, in two queries, or None."""

        runs = CheckRun.objects.prefetch_related("results")
        return runs.filter(artwork=artwork).first()
