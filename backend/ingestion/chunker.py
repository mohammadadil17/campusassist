"""Section-aware chunking.

Headings are detected at line starts, e.g. "7.2 Minimum Attendance", "Section 3 Fees",
"Clause 7.2 ...". The current section is carried across page breaks. Each section is
chunked independently (two sections are never merged into one chunk), with windows of at
most CHUNK_SIZE characters and CHUNK_OVERLAP characters overlap for long sections.
"""
import re
from dataclasses import dataclass

from backend.core.config import CHUNK_OVERLAP, CHUNK_SIZE

NUM_HEADING = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+([A-Z][^\n]{2,})$")
WORD_HEADING = re.compile(r"^\s*(?:Section|Clause|SECTION|CLAUSE|Article|ARTICLE)\s+(\d+(?:\.\d+)*)\b[\s:.\-–—]*([^\n]*)$")
PREAMBLE = "Preamble"
MAX_HEADING_LEN = 90


@dataclass
class Chunk:
    text: str          # text stored/embedded (with context prefix)
    raw_text: str      # text without prefix
    page: int
    section: str
    section_title: str
    chunk_index: int


def _num_key(num: str) -> tuple:
    return tuple(int(x) for x in num.split("."))


def detect_heading(line: str, current: str | None = None) -> tuple[str, str] | None:
    """Return (section_number, heading_title) if the line is a heading, else None.

    For plain numbered headings we require: short line, no sentence-ending punctuation, and
    a section number greater than the current one (so numbered procedure steps "1. Apply..."
    inside section 9.2 are not mistaken for headings).
    """
    s = line.strip()
    if not s:
        return None
    m = WORD_HEADING.match(s)
    if m:
        return m.group(1), m.group(2).strip(" :.-–—")
    m = NUM_HEADING.match(s)
    if not m:
        return None
    num, title = m.group(1), m.group(2).strip()
    if len(s) > MAX_HEADING_LEN or s.endswith((".", ";", ",")) or "|" in s:
        return None
    if current and current != PREAMBLE:
        try:
            if _num_key(num) <= _num_key(current):
                return None
        except ValueError:
            pass
    return num, title


def split_sections(pages: list[tuple[int, str]]) -> list[dict]:
    """Group page text into sections: [{section, title, parts: [(page, text)]}]."""
    sections: list[dict] = []
    cur = {"section": PREAMBLE, "title": "", "parts": []}
    for page_no, text in pages:
        buf: list[str] = []
        for line in text.splitlines():
            h = detect_heading(line, cur["section"])
            if h:
                if buf:
                    cur["parts"].append((page_no, "\n".join(buf)))
                    buf = []
                carry = []
                body = "\n".join(t for _, t in cur["parts"]).strip().splitlines()
                if cur["section"] != PREAMBLE and len(body) <= 1:
                    # heading-only parent section (e.g. "7 Attendance") -> fold into next section
                    carry = body
                elif cur["parts"]:
                    sections.append(cur)
                cur = {"section": h[0], "title": h[1], "parts": []}
                buf.extend(carry)
            buf.append(line)
        if buf and "\n".join(buf).strip():
            cur["parts"].append((page_no, "\n".join(buf)))
    if cur["parts"]:
        sections.append(cur)
    return sections


def _windows(text: str, size: int, overlap: int) -> list[tuple[int, str]]:
    """Split text into (start_offset, piece) windows, preferring newline/space boundaries."""
    if len(text) <= size:
        return [(0, text)]
    out, start = [], 0
    n = len(text)
    while start < n:
        end = min(start + size, n)
        if end < n:
            cut = text.rfind("\n", start + size // 2, end)
            if cut == -1:
                cut = text.rfind(" ", start + size // 2, end)
            if cut != -1:
                end = cut
        out.append((start, text[start:end]))
        if end >= n:
            break
        nxt = max(end - overlap, start + 1)
        # start next window at a word boundary
        sp = text.find(" ", nxt, end)
        start = sp + 1 if sp != -1 else nxt
    return out


def chunk_pages(pages: list[tuple[int, str]], title: str = "",
                size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[Chunk]:
    chunks: list[Chunk] = []
    for sec in split_sections(pages):
        # concatenate the section's parts, remembering which offset belongs to which page
        text, offsets = "", []
        for page_no, part in sec["parts"]:
            if text:
                text += "\n"
            offsets.append((len(text), page_no))
            text += part.strip("\n")
        for start, piece in _windows(text, size, overlap):
            piece = piece.strip()
            if not piece:
                continue
            page = offsets[0][1]
            for off, p in offsets:
                if off <= start:
                    page = p
            label = sec["section"] + (f" {sec['title']}" if sec["title"] else "")
            prefix = f"[{title} | section {label}]" if title else f"[section {label}]"
            chunks.append(Chunk(text=f"{prefix}\n{piece}", raw_text=piece, page=page,
                                section=sec["section"], section_title=sec["title"],
                                chunk_index=len(chunks)))
    return chunks
