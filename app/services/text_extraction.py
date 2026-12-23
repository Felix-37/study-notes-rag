import codecs
import json
import logging
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings
from app.services import pdf_worker

logger = logging.getLogger(__name__)

PDF_WORKER = Path(pdf_worker.__file__)
_pdf_slots = threading.BoundedSemaphore(2)  # each one can use up to 1 GB


class UnreadableFileError(Exception):
    """The file is damaged, encrypted or not what its extension says."""


class FileTooComplexError(Exception):
    """The file is small enough to upload but too expensive to process."""


class PdfReaderBusyError(Exception):
    """Other PDFs are being read and none finished in time."""


class PdfReaderError(Exception):
    """The PDF process itself failed, which is not the fault of the file."""


@dataclass(frozen=True)
class Piece:
    text: str
    page: int | None


def extract_text(filename: str, raw_bytes: bytes) -> list[Piece]:
    """Return one piece per PDF page, or a single piece for plain text."""
    if filename.lower().endswith(".pdf"):
        pages = _extract_pdf(raw_bytes)
    else:
        pages = [Piece(_decode(raw_bytes), None)]
    if sum(len(page.text) for page in pages) > settings.max_note_chars:
        raise FileTooComplexError("too much text")
    return [Piece(_storable(page.text), page.page) for page in pages]


def _storable(text: str) -> str:
    """Drop NUL, which PostgreSQL rejects, and repair half characters, which UTF-8 rejects."""
    joined = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return joined.replace("\x00", "")


def _decode(raw_bytes: bytes) -> str:
    if raw_bytes.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:
            return raw_bytes.decode("utf-16")
        except UnicodeDecodeError:
            raise UnreadableFileError("broken UTF-16") from None
    try:
        return raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        # What older Windows editors write.
        return raw_bytes.decode("cp1252", errors="replace")


def _extract_pdf(raw_bytes: bytes) -> list[Piece]:
    command = [sys.executable, "-I", str(PDF_WORKER)]
    limits = [str(settings.max_pdf_pages), str(settings.max_note_chars)]
    # What Python may need to start on Windows and on Linux. Nothing else is passed on.
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "LD_LIBRARY_PATH") if key in os.environ}
    if not _pdf_slots.acquire(timeout=settings.max_pdf_seconds):
        raise PdfReaderBusyError
    try:
        done = subprocess.run(  # noqa: S603 (fixed command, the file goes through stdin)
            command + limits,
            input=raw_bytes,
            capture_output=True,
            timeout=settings.max_pdf_seconds,
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise FileTooComplexError("took too long") from None
    finally:
        _pdf_slots.release()
    if done.returncode == pdf_worker.UNREADABLE:
        raise UnreadableFileError("damaged or encrypted")
    # Negative: killed by a signal, which on Linux is how running out of memory can end.
    if done.returncode == pdf_worker.TOO_COMPLEX or done.returncode < 0:
        raise FileTooComplexError(f"worker exit code {done.returncode}")
    if done.returncode != 0:
        # Only the exception's type: its message could quote the file.
        last_line = done.stderr.decode(errors="replace").strip().rpartition("\n")[2]
        error_type = last_line.partition(":")[0][:80]
        logger.error("PDF process failed with code %s: %s", done.returncode, error_type)
        raise PdfReaderError
    return [Piece(text, number) for number, text in enumerate(json.loads(done.stdout), start=1)]


def split_pieces(pages: list[Piece], size: int, overlap: int) -> list[Piece]:
    """Chunks never cross a page, so every citation can name the right one."""
    return [
        Piece(chunk, page.page) for page in pages for chunk in split_text(page.text, size, overlap)
    ]


def split_text(text: str, size: int, overlap: int) -> list[str]:
    """Join whole paragraphs up to `size`; only a paragraph that does not fit is cut."""
    chunks: list[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if current and len(current) + 2 + len(paragraph) <= size:
            current += "\n\n" + paragraph
            continue
        if current:
            chunks.append(current)
        if len(paragraph) <= size:
            current = paragraph
        else:
            chunks.extend(_split_long(paragraph, size, overlap))
            current = ""
    if current:
        chunks.append(current)
    return chunks


_SENTENCE_END = re.compile(r"[.!?](?=\s)|[。！？\n]")


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    chunks = []
    start = 0
    while len(text) - start > size:
        end = start + _best_cut(text[start : start + size])
        chunks.append(text[start:end].strip())
        start = end - overlap
        # Begin on a whole word when there is one inside the overlap.
        space = text.find(" ", start, end)
        if overlap and space != -1:
            start = space + 1
    chunks.append(text[start:].strip())
    return [chunk for chunk in chunks if chunk]


def _best_cut(window: str) -> int:
    """Last sentence end in the second half, else the last space there, else a hard cut."""
    half = len(window) // 2
    ends = [match.end() for match in _SENTENCE_END.finditer(window, half)]
    if ends:
        return ends[-1]
    space = window.rfind(" ", half)
    return space + 1 if space != -1 else len(window)
