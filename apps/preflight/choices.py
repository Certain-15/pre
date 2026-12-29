from apps.base.choices import ChoiceEnum


class CheckLevel(ChoiceEnum):
    """The result of one check."""

    FAIL = ("fail", "Fail")
    WARNING = ("warning", "Warning")
    NOTE = ("note", "Note")
    PASS = ("pass", "Pass")


class CheckCode(ChoiceEnum):
    """The name of each check."""

    # Size and edges
    SIZE = ("size", "Size")
    BLEED = ("bleed", "Bleed")
    # Colours
    SPOT_MISSING = ("spot_missing", "Spec colour missing")
    SPOT_EXTRA = ("spot_extra", "Extra spot colour")
    SPOT_NAME = ("spot_name", "Spot colour name")
    SPOT_RGB = ("spot_rgb", "Spot colour in RGB")
    COLOUR_MODE = ("colour_mode", "Colour mode")
    PROFILE = ("profile", "Colour profile")
    RGB_IMAGES = ("rgb_images", "RGB images")
    # Images and text
    MAIN_IMAGE_RESOLUTION = ("main_image_resolution", "Main image resolution")
    IMAGE_RESOLUTION = ("image_resolution", "Image resolution")
    FONTS = ("fonts", "Fonts")
    LARGE_IMAGE = ("large_image", "Very large image")
    # File and report
    PRINT_PAGE = ("print_page", "Print page")
    REPORT_MISSING = ("report_missing", "Missing fonts or links")
    REPORT_MATCH = ("report_match", "Report vs file")
    REPORT_VALUE = ("report_value", "Report value corrected")
    JOB_CODE = ("job_code", "Job code")


class ReadMethod(ChoiceEnum):
    """How a spec file was read."""

    LIBRARY = ("library", "Library")
    OCR = ("ocr", "OCR")
    AI = ("ai", "AI")
