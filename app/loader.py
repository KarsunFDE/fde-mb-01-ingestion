"""GIVEN — multi-format document loader. Working code; do not modify for the crux.

Parsing is NOT the crux — chunking is. This handles txt / md / pdf text extraction so
candidates receive clean `(text, source_meta)` and spend their effort on chunk strategy.

PDF extraction uses `pypdf` if installed; if a .pdf is encountered without pypdf, it
raises a clear error rather than silently returning empty text. txt/md need no deps.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SUPPORTED_EXTS = {".txt", ".md", ".markdown", ".pdf"}


@dataclass
class LoadedDoc:
    """A parsed document handed to the crux `chunk()` function."""

    doc_id: str
    text: str
    source_meta: dict


def _read_text_file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - depends on optional dep
        raise RuntimeError(
            f"Cannot parse {path.name}: pypdf not installed. "
            "Run `pip install -r requirements.txt`."
        ) from exc
    reader = PdfReader(str(path))
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


def load_file(path: str | os.PathLike) -> LoadedDoc:
    """Parse a single supported file into a LoadedDoc."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in SUPPORTED_EXTS:
        raise ValueError(f"Unsupported file type {ext!r} for {p.name}")
    text = _read_pdf(p) if ext == ".pdf" else _read_text_file(p)
    stat = p.stat()
    return LoadedDoc(
        doc_id=p.stem,
        text=text,
        source_meta={
            "source": str(p),
            "filename": p.name,
            "ext": ext,
            "bytes": stat.st_size,
        },
    )


def iter_corpus(path: str | os.PathLike):
    """Yield LoadedDoc for a single file, or every supported file under a directory."""
    p = Path(path)
    if p.is_file():
        yield load_file(p)
        return
    for child in sorted(p.rglob("*")):
        if child.is_file() and child.suffix.lower() in SUPPORTED_EXTS:
            yield load_file(child)
