"""Text extraction: PDF (pdfplumber text + tables, optional OCR), TXT/MD, DOCX (optional)."""
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"} | IMAGE_EXTENSIONS
MIN_TEXT_CHARS = 40  # a page with less real text than this (e.g. only a footer) is treated as scanned


def _render_table(table) -> str:
    rows = []
    for row in table or []:
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _preprocess(img):
    """Binarise and remove ruled table lines (they make Tesseract merge/garble cells), if OpenCV is available."""
    try:
        import cv2  # type: ignore
        import numpy as np
        from PIL import Image
    except ImportError:
        return img.convert("L")
    g = np.array(img.convert("L"))
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    horiz = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(1, g.shape[1] // 25), 1)))
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(1, g.shape[0] // 40))))
    return Image.fromarray(255 - cv2.subtract(bw, cv2.bitwise_or(horiz, vert)))


def _clean_ocr(text: str) -> str:
    out = []
    for line in text.splitlines():
        line = re.sub(r"[~“”‘’\"|_—•©°{}\[\]]+", " ", line)       # stray table/scan artefacts
        line = re.sub(r"(?<=\d)[).;:,]", "", line)                 # "15)" -> "15"
        line = re.sub(r"\s{2,}", "  ", line).strip(" .-:;,=")
        if len(re.sub(r"[^A-Za-z0-9]", "", line)) >= 2:
            out.append(line)
    return "\n".join(out)


def _ocr_image(img) -> str:
    """OCR one PIL image with Tesseract (binary must be installed: brew/apt install tesseract).
    psm 6 keeps each table row on one line, which preserves row/column association."""
    import pytesseract  # type: ignore
    raw = pytesseract.image_to_string(_preprocess(img), config="--psm 6 -c preserve_interword_spaces=1")
    return _clean_ocr(raw)


def _ocr_page(page, page_no: int, name: str) -> str:
    try:
        return _ocr_image(page.to_image(resolution=300).original)  # pdfplumber render, no poppler needed
    except Exception as exc:
        log.warning("OCR failed on page %s of %s: %s", page_no, name, exc)
        return ""


def extract_image(path: Path) -> list[tuple[int, str]]:
    from PIL import Image, ImageSequence

    pages = []
    with Image.open(path) as im:
        for i, frame in enumerate(ImageSequence.Iterator(im), start=1):  # multi-page TIFF => pages
            text = _ocr_image(frame.copy())
            if text:
                pages.append((i, "[OCR]\n" + text))
    if not pages:
        log.warning("OCR found no text in %s", path.name)
    return pages


def extract_pdf(path: Path) -> list[tuple[int, str]]:
    import pdfplumber

    pages: list[tuple[int, str]] = []
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()
            try:
                tables = page.extract_tables() or []
            except Exception as exc:
                log.warning("Table extraction failed on page %s of %s: %s", i, path.name, exc)
                tables = []
            table_txt = [t for t in (_render_table(tb) for tb in tables) if t]
            try:
                coverage = sum((im["x1"] - im["x0"]) * (im["bottom"] - im["top"]) for im in page.images) / (page.width * page.height)
            except Exception:
                coverage = 0.0
            if coverage >= 0.6:  # scanned page: embedded OCR layers are often poor, so re-OCR with Tesseract
                text, table_txt = "", []
            if len(text) < MIN_TEXT_CHARS and not table_txt:
                ocr = _ocr_page(page, i, path.name)
                if ocr:
                    text = (text + "\n" if text else "") + "[OCR]\n" + ocr
            if table_txt:
                text = (text + "\n" if text else "") + "\n".join("[TABLE]\n" + t for t in table_txt)
            if text.strip():
                pages.append((i, text))
            else:
                log.warning("No text extracted from page %s of %s", i, path.name)
    return pages


def extract_text_file(path: Path) -> list[tuple[int, str]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    parts = raw.split("\f") if "\f" in raw else [raw]
    return [(i, p) for i, p in enumerate(parts, start=1) if p.strip()]


def extract_docx(path: Path) -> list[tuple[int, str]]:
    try:
        import docx  # type: ignore
    except ImportError as exc:
        raise ValueError("python-docx not installed; .docx not supported") from exc
    d = docx.Document(str(path))
    lines = [p.text for p in d.paragraphs]
    for t in d.tables:
        lines.append("[TABLE]")
        for row in t.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells))
    text = "\n".join(lines)
    return [(1, text)] if text.strip() else []


def extract_pages(file_path) -> list[tuple[int, str]]:
    """Return list of (page_no, text). Raises ValueError for unsupported/missing files."""
    path = Path(file_path)
    if not path.exists():
        raise ValueError(f"File not found: {path}")
    ext = path.suffix.lower()
    if ext == ".pdf":
        return extract_pdf(path)
    if ext in (".txt", ".md"):
        return extract_text_file(path)
    if ext == ".docx":
        return extract_docx(path)
    if ext in IMAGE_EXTENSIONS:
        return extract_image(path)
    raise ValueError(f"Unsupported file type {ext!r}; supported: {sorted(SUPPORTED_EXTENSIONS)}")
