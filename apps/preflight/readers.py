import re
import tempfile
import zipfile
from pathlib import Path

import pikepdf
import pypdfium2 as pdfium
import pytesseract
from PIL import Image

from apps.base.exceptions import ExternalServiceError
from apps.preflight.choices import ReadMethod
from apps.preflight.exceptions import FileNotReadable

NON_PRINT_MARKERS = ("RENDER", "DO NOT PRINT")
SPEC_SIZE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:x|×)\s*(\d+(?:\.\d+)?)\s*(?:in|\"|inches)?",
    re.IGNORECASE,
)
SPEC_BLEED_RE = re.compile(
    r"bleed[:\s]+(\d+(?:\.\d+)?)\s*(?:in|\"|inches)?", re.IGNORECASE
)
SPEC_SCALE_RE = re.compile(r"(?:scale[:\s]+)?1\s*[:/]\s*(\d+)", re.IGNORECASE)
PANTONE_RE = re.compile(r"\bPANTONE\s+[A-Za-z0-9 ]+?\s+[CU]\b", re.IGNORECASE)
REPORT_NUMBER_RE = re.compile(r"(-?\d+(?:\.\d+)?)")


class ArtworkReader:
    """Turns an artwork file into plain facts. Only this file uses the PDF libraries."""

    @classmethod
    def read(cls, path):
        """Open the file once and return its facts as a plain dict.

        Supports PDF, PDF-compatible .ai, and .zip archives containing a PDF/.ai
        artwork (plus an optional Adobe report .txt).
        Raises FileNotReadable for a file that cannot be opened or has no artwork.
        """

        file_path = Path(path)
        suffix = file_path.suffix.lower()

        if suffix == ".zip":
            return cls._read_zip(file_path)

        if suffix not in (".pdf", ".ai"):
            raise FileNotReadable(f"Unsupported artwork file type: {suffix or 'none'}.")

        facts = cls._read_pdf(file_path)
        facts["file_name"] = file_path.name
        facts["report"] = None
        return facts

    @classmethod
    def _read_zip(cls, zip_path):
        """Extract artwork PDF/.ai and optional Adobe report from a ZIP safely."""

        try:
            with zipfile.ZipFile(zip_path) as archive:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    target_root = Path(tmp_dir).resolve()
                    artwork_path = None
                    report_text = None

                    for member in archive.infolist():
                        if member.is_dir():
                            continue
                        member_name = member.filename
                        dest = (target_root / member_name).resolve()
                        if not str(dest).startswith(str(target_root)):
                            raise FileNotReadable("Unsafe archive path detected.")

                        suffix = Path(member_name).suffix.lower()
                        if suffix in (".pdf", ".ai") and artwork_path is None:
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            with archive.open(member) as src, open(dest, "wb") as out:
                                while chunk := src.read(1024 * 1024):
                                    out.write(chunk)
                            artwork_path = dest
                        elif suffix == ".txt" and report_text is None:
                            if "report" in Path(member_name).name.lower():
                                with archive.open(member) as src:
                                    report_text = src.read(1024 * 1024).decode(
                                        "utf-8", errors="replace"
                                    )

                    if artwork_path is None:
                        raise FileNotReadable("ZIP contains no PDF or AI artwork.")

                    facts = cls._read_pdf(artwork_path)
                    facts["file_name"] = artwork_path.name
                    facts["report"] = (
                        cls._parse_adobe_report(report_text) if report_text else None
                    )
                    return facts
        except (zipfile.BadZipFile, OSError) as error:
            raise FileNotReadable(str(error)) from error

    @classmethod
    def _read_pdf(cls, path):
        """Read page geometry, colours, fonts, images and text from a PDF file."""

        try:
            with pikepdf.open(path) as pdf:
                has_output_intent_profile = cls._pdf_has_output_intent(pdf)
                pages = [
                    cls._read_page(page, index + 1, has_output_intent_profile)
                    for index, page in enumerate(pdf.pages)
                ]
        except (pikepdf.PdfError, OSError, ValueError) as error:
            raise FileNotReadable(str(error)) from error

        texts = cls._extract_page_texts(path)
        for index, page in enumerate(pages):
            text = texts[index] if index < len(texts) else ""
            upper = text.upper()
            page["text"] = text
            page["is_print_page"] = not any(
                marker in upper for marker in NON_PRINT_MARKERS
            )

        return {"pages": pages}

    @staticmethod
    def _pdf_has_output_intent(pdf):
        root = pdf.Root
        if "/OutputIntents" not in root:
            return False
        for intent in root["/OutputIntents"]:
            if "/DestOutputProfile" in intent:
                return True
        return False

    @classmethod
    def _read_page(cls, page, page_number, has_output_intent_profile=False):
        """Return size, bleed, colours, fonts and images of one PDF page."""

        # A PDF inch is 72 points. A very big page says how many times bigger it is.
        points_per_inch = 72 / float(page.get("/UserUnit", 1))
        trim = page.trimbox if "/TrimBox" in page else page.mediabox
        bleed_raw = page.bleedbox if "/BleedBox" in page else trim

        left, bottom, right, top = (float(side) for side in trim)
        bleed_box = [float(side) for side in bleed_raw]
        # the smallest of the four sides counts
        bleed = min(
            left - bleed_box[0],
            bottom - bleed_box[1],
            bleed_box[2] - right,
            bleed_box[3] - top,
        )

        spot_colours, has_cmyk, has_profile = cls._read_colours(page)
        has_profile = has_profile or has_output_intent_profile
        missing_fonts = cls._read_missing_fonts(page)
        images = cls._read_images(page, points_per_inch)

        return {
            "page_number": page_number,
            "width_in": (right - left) / points_per_inch,
            "height_in": (top - bottom) / points_per_inch,
            "bleed_in": bleed / points_per_inch,
            "spot_colours": spot_colours,
            "has_cmyk": has_cmyk,
            "has_profile": has_profile,
            "missing_fonts": missing_fonts,
            "images": images,
        }

    @staticmethod
    def _decode_pdf_name(obj):
        return str(obj).lstrip("/")

    @classmethod
    def _colours_from_space(cls, space):
        """Inspect a PDF colour space array/name for spot inks, CMYK and ICC profiles."""

        spot_colours = []
        has_cmyk = False
        has_profile = False

        if isinstance(space, pikepdf.Name):
            if str(space) == "/DeviceCMYK":
                has_cmyk = True
            return spot_colours, has_cmyk, has_profile

        if not isinstance(space, pikepdf.Array) or len(space) == 0:
            return spot_colours, has_cmyk, has_profile

        kind = str(space[0])
        if kind == "/DeviceCMYK":
            has_cmyk = True
        elif kind == "/ICCBased" and len(space) > 1:
            has_profile = True
            if int(space[1].get("/N", 0)) == 4:
                has_cmyk = True
        elif kind == "/Separation" and len(space) >= 3:
            name = cls._decode_pdf_name(space[1])
            alt_space = str(space[2])
            if isinstance(space[2], pikepdf.Array) and len(space[2]) > 0:
                alt_space = str(space[2][0])
            if name.lower() not in ("all", "none"):
                spot_colours.append({"name": name, "space": alt_space})
            if alt_space == "/DeviceCMYK":
                has_cmyk = True
        elif kind == "/DeviceN" and len(space) >= 3:
            alt_space = str(space[2])
            if isinstance(space[2], pikepdf.Array) and len(space[2]) > 0:
                alt_space = str(space[2][0])
            for raw_name in space[1]:
                name = cls._decode_pdf_name(raw_name)
                if name.lower() not in (
                    "cyan",
                    "magenta",
                    "yellow",
                    "black",
                    "all",
                    "none",
                ):
                    spot_colours.append({"name": name, "space": alt_space})
            if alt_space == "/DeviceCMYK":
                has_cmyk = True

        return spot_colours, has_cmyk, has_profile

    @classmethod
    def _read_colours(cls, page):
        spot_colours = []
        has_cmyk = False
        has_profile = False
        resources = page.get("/Resources") or {}
        color_spaces = resources.get("/ColorSpace") or {}
        for _, space in color_spaces.items():
            spots, cmyk, profile = cls._colours_from_space(space)
            spot_colours.extend(spots)
            has_cmyk = has_cmyk or cmyk
            has_profile = has_profile or profile
        return spot_colours, has_cmyk, has_profile

    @classmethod
    def _read_missing_fonts(cls, page):
        missing = []
        resources = page.get("/Resources") or {}
        fonts = resources.get("/Font") or {}
        for _, font in fonts.items():
            base_font = cls._decode_pdf_name(font.get("/BaseFont", "unknown"))
            descriptor = font.get("/FontDescriptor")
            if descriptor is None:
                descendants = font.get("/DescendantFonts")
                if descendants:
                    descriptor = descendants[0].get("/FontDescriptor")
            if descriptor is None:
                continue
            embedded = any(
                key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3")
            )
            if not embedded and base_font not in missing:
                missing.append(base_font)
        return missing

    @classmethod
    def _is_rgb_space(cls, space):
        if isinstance(space, pikepdf.Name):
            return str(space) == "/DeviceRGB"
        if isinstance(space, pikepdf.Array) and len(space) > 1:
            if str(space[0]) == "/ICCBased":
                return int(space[1].get("/N", 0)) == 3
        return False

    @classmethod
    def _read_images(cls, page, points_per_inch):
        images = []
        resources = page.get("/Resources") or {}
        xobjects = resources.get("/XObject") or {}
        for name, obj in xobjects.items():
            if str(obj.get("/Subtype", "")) != "/Image":
                continue
            px_w = int(obj.get("/Width", 0))
            px_h = int(obj.get("/Height", 0))
            space = obj.get("/ColorSpace")
            is_rgb = cls._is_rgb_space(space)
            channels = 3 if is_rgb else 4
            if isinstance(space, pikepdf.Array) and len(space) > 1:
                if str(space[0]) == "/ICCBased":
                    channels = int(space[1].get("/N", channels))
            bpc = int(obj.get("/BitsPerComponent", 8))
            uncompressed_gb = (px_w * px_h * channels * (bpc / 8)) / (1024**3)
            # Estimate native PPI against the page trim size when placement matrix is absent.
            trim = page.trimbox if "/TrimBox" in page else page.mediabox
            page_w_in = max((float(trim[2]) - float(trim[0])) / points_per_inch, 0.001)
            ppi = round(px_w / page_w_in, 2) if px_w else 0
            images.append(
                {
                    "name": cls._decode_pdf_name(name),
                    "pixel_width": px_w,
                    "pixel_height": px_h,
                    "ppi": ppi,
                    "uncompressed_gb": round(uncompressed_gb, 4),
                    "is_rgb": is_rgb,
                }
            )
        return images

    @staticmethod
    def _extract_page_texts(path):
        """Extract text from each page using pypdfium2."""

        try:
            doc = pdfium.PdfDocument(str(path))
            try:
                texts = []
                for index in range(len(doc)):
                    page = doc[index]
                    textpage = page.get_textpage()
                    try:
                        texts.append(textpage.get_text_range() or "")
                    finally:
                        textpage.close()
                        page.close()
                return texts
            finally:
                doc.close()
        except Exception as error:
            raise FileNotReadable(str(error)) from error

    @staticmethod
    def _parse_adobe_report(text):
        """Parse an Adobe preflight report text into structured plain facts."""

        missing_fonts = []
        missing_links = []
        negative_values = []

        for line in text.splitlines():
            lower = line.lower()
            if "missing font" in lower:
                missing_fonts.append(line.strip())
            if "missing link" in lower:
                missing_links.append(line.strip())
            if "width" in lower or "height" in lower or "bleed" in lower:
                for match in REPORT_NUMBER_RE.findall(line):
                    if float(match) < 0:
                        negative_values.append(line.strip())

        return {
            "missing_fonts": missing_fonts,
            "missing_links": missing_links,
            "negative_values": negative_values,
            "mismatches": [],
        }


class SpecFileReader:
    """Reads structured spec values from a spec PDF using pypdfium2, then OCR."""

    @classmethod
    def read(cls, path):
        """Return (read_method, spec_values).

        Tries pypdfium2 text extraction first, falling back to Tesseract OCR when
        the PDF contains only images. AI fallback is not yet configured.
        """

        try:
            doc = pdfium.PdfDocument(str(path))
        except Exception as error:
            raise FileNotReadable(str(error)) from error

        try:
            text_parts = []
            for index in range(len(doc)):
                page = doc[index]
                textpage = page.get_textpage()
                try:
                    text_parts.append(textpage.get_text_range() or "")
                finally:
                    textpage.close()
                    page.close()
            raw_text = "\n".join(text_parts).strip()

            if raw_text:
                method = ReadMethod.get_value("LIBRARY")
            else:
                method = ReadMethod.get_value("OCR")
                raw_text = cls._ocr_document(doc)
        finally:
            doc.close()

        # AI fallback: provider is not chosen yet in the project architecture.
        values = cls._parse_spec_text(raw_text)
        return method, values

    @staticmethod
    def _ocr_document(doc):
        """Render each page and extract text via Tesseract OCR."""

        ocr_parts = []
        try:
            for index in range(len(doc)):
                page = doc[index]
                try:
                    bitmap = page.render(scale=2)
                    image = bitmap.to_pil()
                    if not isinstance(image, Image.Image):
                        raise FileNotReadable("Could not render page image for OCR.")
                    ocr_parts.append(pytesseract.image_to_string(image))
                finally:
                    page.close()
        except pytesseract.TesseractNotFoundError as error:
            raise ExternalServiceError("Tesseract OCR is not installed.") from error
        except OSError as error:
            raise ExternalServiceError(f"OCR failed: {error}") from error

        return "\n".join(ocr_parts).strip()

    @staticmethod
    def _parse_spec_text(text):
        """Extract only values actually present in the spec text."""

        values = {}
        size_match = SPEC_SIZE_RE.search(text)
        if size_match:
            values["width_in"] = float(size_match.group(1))
            values["height_in"] = float(size_match.group(2))

        bleed_match = SPEC_BLEED_RE.search(text)
        if bleed_match:
            values["bleed_in"] = float(bleed_match.group(1))

        scale_match = SPEC_SCALE_RE.search(text)
        if scale_match:
            values["scale"] = int(scale_match.group(1))

        colours = list(
            dict.fromkeys(
                re.sub(r"\s+", " ", match.strip().upper())
                for match in PANTONE_RE.findall(text)
            )
        )
        if colours:
            values["colours"] = colours

        return values
