"""PDF -> clean page texts with PyMuPDF.

Keep native slide text and use local OCR for scans and large embedded screenshots.
Footers and headers that repeat on most pages ("Signals and Systems · Lecture 6", page numbers) are
removed so they don't pollute search and quizzes.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import median

from stressbuddies.notes.text import CJK_RE, language, normalize

MAX_PAGES = 600


@dataclass
class Page:
    number: int  # 1-based, as printed in citations
    text: str  # clean text, one line per visual line; includes the title
    heading: str  # slide title ('' if none)
    lang: str  # en / zh / mixed / none
    needs_ocr: bool = False  # no text, but there is an image or drawing on the page

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ParsedPdf:
    title: str
    pages: list[Page]
    warnings: list[str] = field(default_factory=list)
    ocr_pages: list[int] = field(default_factory=list)

    @property
    def pages_without_text(self) -> list[int]:
        return [p.number for p in self.pages if not p.text]


class PdfError(ValueError):
    """The file is not a usable PDF (not a PDF, encrypted, empty)."""


_BULLET_RE = re.compile(r"^([•●○◦▪▫■□‣⁃∙‧➢➤►▶✓]|(?:[·\-–—*]|\(?\d{1,2}[.)]|\(?[a-z][.)])(?:\s|$))")
_LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})


def _join(a: str, b: str) -> str:
    """Join a wrapped line: no space between Chinese characters, one space otherwise."""
    if a.endswith("-") and b[:1].islower():  # hyphenated word split over two lines
        return a[:-1] + b
    if CJK_RE.match(a[-1:]) and CJK_RE.match(b[:1]):
        return a + b
    return f"{a} {b}"


@dataclass
class _Line:
    x: float
    y: float
    right: float
    bottom: float
    size: float
    text: str
    ocr: bool = False


def _lines(blocks: list[dict], *, ocr: bool = False) -> list[_Line]:
    """Join wraps inside a paragraph, keeping adjacent text boxes and bullet points separate."""
    out: list[_Line] = []
    for block in blocks:
        prev = None
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            if ocr and spans[0]["font"] != "GlyphLessFont":  # partial OCR also returns native text
                continue
            text = "".join(s["text"] for s in line["spans"]).strip().translate(_LIGATURES)
            # PowerPoint often uses Wingdings / Symbol private-use characters for list markers.
            text = re.sub(r"^[\uf0b7\uf0a7\uf0d8\uf0fc‧]\s*", "• ", text).strip()
            x, y, right, bottom = line["bbox"]
            # OCR stretches glyphs to fit words. Its reported font sizes and horizontal
            # bounds can be wildly inflated, particularly for a single Chinese character.
            size = bottom - y if ocr else max(round(s["size"], 1) for s in spans)
            if prev and abs(prev.y - y) < size * 0.4 and prev.x < x <= prev.right + 2 * size and (
                _BULLET_RE.fullmatch(prev.text) or ocr
            ):
                prev.text = _join(prev.text, text)
                prev.right = max(prev.right, right)
                prev.size = max(prev.size, size)
            elif (prev and abs(prev.size - size) <= (size * 0.2 if ocr else 0.6)
                  and prev.bottom - 0.5 * size <= y <= prev.bottom + 0.5 * size
                  and abs(prev.x - x) < 2 * size and not _BULLET_RE.match(text)):
                prev.text = _join(prev.text, text)
                prev.right, prev.bottom = right, bottom
            else:
                prev = _Line(x, y, right, bottom, size, text, ocr)
                out.append(prev)
    return out


def _reading_order(lines: list[_Line], width: float, height: float) -> list[_Line]:
    """Read two side-by-side lists down each column beneath the common slide title."""
    ordered = sorted(lines, key=lambda line: (line.y, line.x))
    if width <= height or len(lines) < 4:
        return ordered
    # Require a clear central gutter and at least two lines on either side. Allow a
    # full-width heading or a short left-aligned title above both columns.
    right = [line for line in ordered if line.x >= 0.46 * width]
    if len(right) < 2:
        return ordered
    start = right[0].y - right[0].size
    top = [line for line in ordered if line.y < start]
    left = [line for line in ordered if line.y >= start and line.x < 0.46 * width]
    if (len(left) < 2 or left[0].y > right[-1].bottom
            or max(line.right for line in left) + width * 0.025 > min(line.x for line in right)):
        return ordered
    return top + left + right


def _garbled(text: str) -> bool:
    """Text from fonts without a Unicode map comes out as private-use or replacement characters."""
    if not text:
        return False
    bad = sum(1 for ch in text if ch == "�" or "" <= ch <= "")
    return bad / len(text) > 0.1


def _heading(lines: list[_Line], page_height: float) -> str:
    """The slide title: lines with the largest font in the top 40% of the page, if that font is clearly
    bigger than the body text; otherwise a short first line."""
    if not lines:
        return ""
    body = median(line.size for line in lines)
    top = [line for line in lines if line.y < 0.4 * page_height and not _BULLET_RE.match(line.text)]
    if top:
        biggest = max(line.size for line in top)
        if biggest >= 1.15 * body or len(lines) == 1:
            return " ".join(line.text for line in top if line.size >= biggest - 0.5)[:200]
    first = lines[0].text
    return first if len(first) <= 80 and not _BULLET_RE.match(first) else ""


def _margin_key(line: _Line, height: float) -> str:
    """Only small marginal text can be boilerplate. Slide builds repeat titles and body content."""
    if ((line.bottom < height * 0.09 and line.size <= height * 0.018)
            or (line.y > height * 0.9 and line.size <= height * 0.035)):
        return re.sub(r"\d+", "#", line.text)
    return ""


def _is_page_number(text: str) -> bool:
    return bool(re.fullmatch(r"(p\.?|page|第)?\s*\d{1,4}\s*((/|of)\s*\d{1,4}|頁)?", text.strip(), re.I))


def _ocr_lines(page, full: bool) -> list[_Line]:
    import tessdata

    folder = Path(os.environ.get("TESSDATA_PREFIX") or tessdata.data_path())
    languages = [lang for lang in ("eng", "chi_tra", "chi_sim") if (folder / f"{lang}.traineddata").is_file()]
    if not languages:
        raise RuntimeError("missing OCR language data")
    # Bound the rendered image even for oversized poster slides.
    dpi = min(180, int(2100 * 72 / max(page.rect.width, page.rect.height)))
    if dpi < 1:
        raise ValueError("page too large for OCR")
    tp = page.get_textpage_ocr(full=full, dpi=dpi, tessdata=str(folder), language="+".join(languages))
    lines = _lines(tp.extractDICT()["blocks"], ocr=True)
    # Diagrams without text can produce a stray character or two.
    return lines if sum(ch.isalpha() for line in lines for ch in line.text) >= 4 else []


def _read_page(page, warnings: list[str]) -> tuple[list[_Line], bool]:
    import pymupdf

    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES & ~pymupdf.TEXT_USE_CID_FOR_UNKNOWN_UNICODE
    blocks = page.get_text("dict", flags=flags)["blocks"]
    native = _lines(blocks)
    lines = [line for line in native if not _garbled(line.text)]
    bad_font = len(lines) != len(native)
    images = page.get_image_info()
    large_image = any(pymupdf.Rect(img["bbox"]).get_area() >= page.rect.get_area() * 0.15 for img in images)
    sparse = not any(line.y < page.cropbox.height * 0.9 and not _is_page_number(line.text) for line in lines)
    visual = bool(images) or bad_font or (sparse and bool(page.get_drawings()))
    has_ocr_layer = any(span["font"] == "GlyphLessFont" or span.get("alpha") == 0 for block in blocks
                        for line in block.get("lines", []) for span in line["spans"])
    if bad_font or (sparse and visual) or (large_image and not has_ocr_layer):
        try:
            lines.extend(_ocr_lines(page, full=not lines))
        except (RuntimeError, ValueError, OSError, pymupdf.mupdf.FzErrorBase) as exc:
            warnings.append(f"page {page.number + 1}: OCR unavailable ({type(exc).__name__})")
    if bad_font:
        warnings.append(f"page {page.number + 1}: some characters could not be decoded")
    return lines, visual


def parse_pdf(source: str | Path | bytes, filename: str | None = None) -> ParsedPdf:
    import pymupdf

    try:
        doc = pymupdf.open(stream=source, filetype="pdf") if isinstance(source, bytes) else pymupdf.open(source)
    except Exception as exc:  # pymupdf raises its own FileDataError etc.
        raise PdfError(f"not a readable PDF: {exc}") from exc
    with doc:
        if doc.needs_pass:
            raise PdfError("the PDF is password-protected")
        if doc.page_count == 0:
            raise PdfError("the PDF has no pages")
        if doc.page_count > MAX_PAGES:
            raise PdfError(f"the PDF has {doc.page_count} pages (max {MAX_PAGES})")
        raw, warnings = [], []
        counts = Counter()
        for page in doc:
            lines, visual = _read_page(page, warnings)
            width, height = page.cropbox.width, page.cropbox.height
            counts.update({_margin_key(line, height) for line in lines} - {""})
            raw.append((page.number + 1, width, height, lines, visual))
        meta_title = (doc.metadata or {}).get("title") or ""

    repeated = {key for key, count in counts.items() if count >= max(3, (len(raw) + 1) // 2)}
    pages, ocr_pages = [], []
    for number, width, height, lines, has_visual in raw:
        kept = [line for line in lines if _margin_key(line, height) not in repeated
                and not ((line.y > height * 0.88 or line.bottom < height * 0.1) and _is_page_number(line.text))]
        kept = _reading_order(kept, width, height)
        # Wraps are already joined. Preserve breaks between Chinese titles and separate text boxes.
        text = "\n".join(normalize(line.text) for line in kept)
        if any(line.ocr for line in kept):
            ocr_pages.append(number)
        heading = normalize(_heading(kept, height)).replace("\n", " ") if text else ""
        pages.append(Page(number=number, text=text, heading=heading, lang=language(text),
                          needs_ocr=not text and has_visual))
    empty = [p.number for p in pages if not p.text]
    if empty:
        scanned = [p.number for p in pages if p.needs_ocr]
        warnings.append(f"{len(empty)} page(s) without text: {_ranges(empty)}"
                        + (f" (no readable OCR text on figures or scans: {_ranges(scanned)})" if scanned else ""))
    if len(empty) == len(pages):
        raise PdfError("no readable text found in the PDF. Try exporting the slides with selectable text.")
    title = meta_title.strip() or (Path(filename).stem if filename else "") or pages[0].heading or "Untitled"
    return ParsedPdf(title=title, pages=pages, warnings=warnings, ocr_pages=ocr_pages)


def _ranges(nums: list[int]) -> str:
    """[1, 2, 3, 7] -> '1-3, 7'."""
    out, start = [], None
    for i, n in enumerate(nums):
        if start is None:
            start = n
        if i + 1 == len(nums) or nums[i + 1] != n + 1:
            out.append(str(start) if start == n else f"{start}-{n}")
            start = None
    return ", ".join(out)
