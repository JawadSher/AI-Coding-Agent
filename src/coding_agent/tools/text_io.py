"""Encoding- and newline-preserving text I/O helpers.

Edits should not silently rewrite a project's files as UTF-8 with Unix line
endings. These helpers detect a practical set of encodings (UTF-8 with or
without BOM, UTF-16/UTF-32 with BOM, and a Windows/legacy fallback), normalize
in-memory text to ``\\n`` for matching/editing, and serialize back using the
original encoding, BOM, and newline convention.
"""

from __future__ import annotations

import codecs
import os
from dataclasses import dataclass
from pathlib import Path
import tempfile

_BOMS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)


@dataclass(frozen=True)
class TextFile:
    """Decoded text plus the metadata needed to write it back consistently."""

    path: Path
    text: str
    encoding: str
    bom: bytes
    newline: str

    @property
    def newline_style(self) -> str:
        return repr(self.newline)


def normalize_newlines(text: str) -> str:
    """Convert CRLF and lone CR line endings to LF."""
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def detect_newline(text: str) -> str:
    """Return the dominant newline convention in decoded text."""
    if "\r\n" in text:
        return "\r\n"
    if "\r" in text:
        return "\r"
    return "\n"


def to_newline(text: str, newline: str) -> str:
    """Convert LF-normalized text to the requested newline convention."""
    normalized = normalize_newlines(text)
    if newline and newline != "\n":
        return normalized.replace("\n", newline)
    return normalized


def decode_bytes(raw: bytes, *, path: Path | None = None) -> TextFile:
    """Decode raw file bytes while detecting encoding, BOM, and newline style."""
    target = Path(path) if path is not None else Path("<memory>")

    bom = b""
    encoding = "utf-8"
    payload = raw
    for candidate_bom, candidate_encoding in _BOMS:
        if raw.startswith(candidate_bom):
            bom = candidate_bom
            encoding = candidate_encoding
            payload = raw[len(candidate_bom) :]
            break

    if not bom:
        try:
            decoded = payload.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            try:
                decoded = payload.decode("cp1252")
                encoding = "cp1252"
            except UnicodeDecodeError:
                decoded = payload.decode("latin-1")
                encoding = "latin-1"
    else:
        decoded = payload.decode(encoding)

    newline = detect_newline(decoded)
    return TextFile(
        path=target,
        text=normalize_newlines(decoded),
        encoding=encoding,
        bom=bom,
        newline=newline,
    )


def encode_text(
    text: str,
    *,
    encoding: str = "utf-8",
    bom: bytes = b"",
    newline: str = "\n",
) -> bytes:
    """Encode LF-normalized text using the given encoding/BOM/newline style."""
    styled = to_newline(text, newline)
    return bom + styled.encode(encoding, errors="strict")


def read_text_file(path: str | Path) -> TextFile:
    """Read a file as text with its encoding/newline metadata."""
    file_path = Path(path)
    return decode_bytes(file_path.read_bytes(), path=file_path)


def text_metadata_for_new_content(content: str) -> tuple[str, bytes, str]:
    """Metadata used when creating a new file (UTF-8, content's newline style)."""
    raw = (content or "").encode("utf-8")
    decoded = decode_bytes(raw)
    return "utf-8", b"", decoded.newline


def write_bytes_atomic(path: str | Path, data: bytes) -> None:
    """Write bytes atomically via a temporary file in the same directory."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{file_path.name}.", suffix=".tmp", dir=str(file_path.parent)
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.replace(temp_path, file_path)
        except OSError:
            # Windows can reject os.replace if another handle currently holds
            # the destination; fall back to a direct write after cleanup.
            temp_path.unlink(missing_ok=True)
            file_path.write_bytes(data)
            return
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
