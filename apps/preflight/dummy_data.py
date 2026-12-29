"""Dummy answers. Delete this file when the real file reading is ready."""

# One row for each check: code, level, required, actual, message.
DUMMY_CHECK_RESULTS = (
    ("SIZE", "PASS", "348 x 102 in", "348 x 102 in", ""),
    ("BLEED", "PASS", "at least 1 in", "1 in", ""),
    ("SPOT_MISSING", "FAIL", "PANTONE 314 C", "none", "Possible typo: 214 C."),
    ("SPOT_EXTRA", "WARNING", "none", "PANTONE 214 C", ""),
    ("SPOT_NAME", "PASS", "", "", ""),
    ("SPOT_RGB", "PASS", "", "", ""),
    ("COLOUR_MODE", "PASS", "CMYK", "CMYK", ""),
    ("PROFILE", "WARNING", "attached", "none", ""),
    ("RGB_IMAGES", "PASS", "none", "none", ""),
    ("MAIN_IMAGE_RESOLUTION", "PASS", "at least 100 ppi", "112 ppi", ""),
    ("IMAGE_RESOLUTION", "WARNING", "at least 100 ppi", "72 ppi", ""),
    ("FONTS", "PASS", "", "", ""),
    ("LARGE_IMAGE", "NOTE", "up to 2 GB", "2.3 GB", ""),
    ("PRINT_PAGE", "PASS", "", "", ""),
    ("REPORT_MISSING", "PASS", "", "", ""),
    ("REPORT_MATCH", "PASS", "", "", ""),
    ("REPORT_VALUE", "PASS", "", "", ""),
    ("JOB_CODE", "PASS", "", "", ""),
)

# The same names as the fields of ArtworkSlot, so they can be confirmed as they are.
DUMMY_SPEC_VALUES = {
    "width_in": 348,
    "height_in": 102,
    "bleed_in": 1,
    "scale": 12,
    "colours": ["PANTONE 321 C", "PANTONE 314 C"],
}
