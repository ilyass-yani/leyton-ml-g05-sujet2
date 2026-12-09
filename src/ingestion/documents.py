"""Read, clean, chunk, and persist documents with source offsets."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

from .schemas import IngestedDocument, IngestionResult, Passage


SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown", ".pdf", ".docx"}
DEFAULT_CHUNK_SIZE = 1200
DEFAULT_OVERLAP = 150


class UnsupportedFormatError(ValueError):
    """Raised when a path does not use a supported document format."""


def _read_pages(path: Path) -> list[str]:
    suffix = path.suffix.casefold()
    if suffix in {".txt", ".md", ".markdown"}:
        return [path.read_text(encoding="utf-8-sig")]
    if suffix == ".pdf":
        reader = PdfReader(str(path))
        return [page.extract_text() or "" for page in reader.pages] or [""]
    if suffix == ".docx":
        document = DocxDocument(str(path))
        text = "\n".join(
            paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()
        )
        return [text]
    raise UnsupportedFormatError(f"Unsupported document format: {path.suffix or '(none)'}")


def _normalize_pages(pages: list[str]) -> list[str]:
    candidates: Counter[str] = Counter()
    for page in pages:
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        candidates.update(
            {
                unicodedata.normalize("NFKC", line).casefold()
                for line in lines[:2] + lines[-2:]
            }
        )
    repeated = {line for line, count in candidates.items() if count > 1}
    normalized: list[str] = []
    for page in pages:
        cleaned_lines = []
        for line in page.splitlines():
            compact = unicodedata.normalize("NFKC", line).strip()
            if compact and compact.casefold() in repeated:
                continue
            cleaned_lines.append(line)
        text = "\n".join(cleaned_lines)
        text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        normalized.append(text)
    return normalized


def _chunk_pages(
    doc_id: str,
    pages: list[str],
    chunk_size: int,
    overlap: int,
) -> tuple[str, list[Passage]]:
    passages: list[Passage] = []
    full_text_parts: list[str] = []
    document_offset = 0
    passage_number = 1
    for page_number, text in enumerate(pages, start=1):
        if not text:
            continue
        full_text_parts.append(text)
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            passage_text = text[start:end].strip()
            leading_trim = len(text[start:end]) - len(text[start:end].lstrip())
            if passage_text:
                passages.append(
                    Passage(
                        passage_id=f"{doc_id}-p{passage_number:04d}",
                        doc_id=doc_id,
                        page=page_number,
                        offset=document_offset + start + leading_trim,
                        text=passage_text,
                    )
                )
                passage_number += 1
            if end == len(text):
                break
            start = end - overlap
        document_offset += len(text) + 1
    return "\n".join(full_text_parts), passages


def ingest_file(
    path: str | Path,
    dossier_id: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> IngestedDocument:
    """Extract one supported document, preserving page and character offsets."""
    file_path = Path(path)
    if file_path.suffix.casefold() not in SUPPORTED_SUFFIXES:
        raise UnsupportedFormatError(
            f"Unsupported document format for {file_path.name}: "
            f"{file_path.suffix or '(none)'}"
        )
    if chunk_size < 1:
        raise ValueError("chunk_size must be greater than zero")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between zero and chunk_size - 1")
    pages = _normalize_pages(_read_pages(file_path))
    doc_id = f"{dossier_id}-{file_path.stem}"
    text, passages = _chunk_pages(doc_id, pages, chunk_size, overlap)
    return IngestedDocument(
        doc_id=doc_id,
        path=file_path.as_posix(),
        format=file_path.suffix.casefold().lstrip("."),
        page_count=len(pages),
        text=text,
        passages=passages,
    )


def ingest_directory(
    directory: str | Path,
    dossier_id: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> IngestionResult:
    """Ingest supported files, skipping unsupported formats with a warning."""
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"Dossier directory does not exist: {root}")
    resolved_dossier_id = dossier_id or root.name
    documents = []
    for path in sorted(root.iterdir()):
        if not path.is_file():
            continue
        if path.suffix.casefold() not in SUPPORTED_SUFFIXES:
            print(f"Warning: skipping unsupported file format: {path.name}")
            continue
        document = ingest_file(path, resolved_dossier_id, chunk_size, overlap)
        if not document.text:
            print(f"Warning: skipping document with no extractable text: {path.name}")
            continue
        documents.append(document)
    if not documents:
        raise ValueError(f"No supported documents found in dossier: {root}")
    return IngestionResult(dossier_id=resolved_dossier_id, documents=documents)
