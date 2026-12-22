"""Read, clean, chunk, and persist documents with source offsets."""

from __future__ import annotations

import io
import logging
import re
import unicodedata
import zipfile
from collections import Counter
from collections.abc import Iterator
from itertools import pairwise
from math import hypot
from pathlib import Path
from typing import NamedTuple

from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PageObject, PdfReader
from pypdf.errors import DependencyError, FileNotDecryptedError

from src.models import IngestedDocument, IngestionResult, Passage


SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown", ".pdf", ".docx"}
DEFAULT_CHUNK_SIZE = 1200
DEFAULT_OVERLAP = 150
MAX_DOCX_UNPACKED_BYTES = 200 * 1024 * 1024
LOGGER = logging.getLogger(__name__)
# Word et PDF sont lus sous la même forme que Markdown : « # » devant un titre, « - » devant un élément de liste.
_HEADING = re.compile(r"(#+)\s+(.+)")
_PDF_BULLET = re.compile(r"[\uf0a7\uf0b7•▪◦‣●■]\s*|[-–—]\s+")
_LIST_ITEM = re.compile(r"-\s|\d+[.)]\s|[a-z]\)\s")
# « 3 », « - 3 - », « Page 3 / 12 », « Page 3 sur 12 »
_PAGE_NUMBER = re.compile(r"[\W_]*(page)?[\W_]*\d*[\W_]*((sur|of)?[\W_]*\d+)?[\W_]*", re.IGNORECASE)


class UnsupportedFormatError(ValueError):
    """Raised when a path does not use a supported document format."""


class UnreadableDocumentError(ValueError):
    """Raised when a document has no usable text; the message is shown to the client."""


class _PdfLine(NamedTuple):
    text: str
    size: float
    bold: bool
    y: float


def _is_title(text: str) -> bool:
    return len(text) <= 150 and text[-1] not in ".;," and re.search(r"[^\W\d_]{3}", text) is not None


def _docx_line(paragraph: Paragraph) -> str:
    text = paragraph.text.strip()
    if not text:
        return ""
    properties = [paragraph._p.pPr]
    style = paragraph.style
    while style is not None:
        if heading := re.fullmatch(r"Heading (\d)", style.name or ""):
            return f"{'#' * int(heading[1])} {' '.join(text.split())}"
        properties.append(style.element.pPr)
        style = style.base_style
    # Beaucoup de documents n'utilisent pas les styles : un paragraphe court, tout en gras, est un titre.
    runs = [run for run in paragraph.runs if run.text.strip()]
    if _is_title(text) and runs and all(run.bold for run in runs):
        return f"{'#' * 10} {' '.join(text.split())}"
    is_item = any(item is not None and item.numPr is not None for item in properties)
    return f"- {text}" if is_item else text


def _pdf_lines(page: PageObject) -> list[_PdfLine]:
    fragments: list[_PdfLine] = []

    def visit(text: str, cm: list[float], tm: list[float], font: dict | None, size: float) -> None:
        fragments.append(
            _PdfLine(
                text,
                round(2 * size * hypot(tm[2], tm[3]) * hypot(cm[2], cm[3])) / 2,
                "bold" in str((font or {}).get("/BaseFont")).casefold(),
                tm[4] * cm[1] + tm[5] * cm[3] + cm[5],
            )
        )

    page.extract_text(visitor_text=visit)
    lines: list[_PdfLine] = []
    line: list[_PdfLine] = []
    for fragment in [*fragments, _PdfLine("\n", 0, False, 0)]:
        for index, part in enumerate(fragment.text.split("\n")):
            if index and line:
                text = "".join(item.text for item in line).strip()
                if bullet := _PDF_BULLET.match(text):
                    text = f"- {text[bullet.end():]}"
                size = max(line, key=lambda item: len(item.text)).size
                bold = all(item.bold for item in line if item.text.strip())
                lines.append(_PdfLine(text, size, bold, line[0].y))
                line = []
            if part.strip() or line:
                line.append(fragment._replace(text=part))
    return lines


def _pdf_pages(reader: PdfReader) -> list[str]:
    """Rebuild paragraphs and titles, which a PDF only stores as lines with a size, a weight and a height."""
    pages = [_pdf_lines(page) for page in reader.pages]
    weights: Counter[tuple[float, bool]] = Counter()
    gaps: Counter[float] = Counter()
    for lines in pages:
        for line in lines:
            weights[line.size, line.bold] += len(line.text)
    if not weights:
        return [""] * len(pages) or [""]
    (body_size, body_bold), _ = weights.most_common(1)[0]
    for lines in pages:
        gaps.update(
            round((above.y - below.y) / body_size, 1)
            for above, below in pairwise(lines)
            if above.size == below.size == body_size and above.y > below.y
        )
    # Interligne courant du document ; à égalité, le plus petit (les écarts entre paragraphes sont plus grands).
    line_gap = min(gaps, key=lambda gap: (-gaps[gap], gap), default=0)

    rebuilt: list[list[_PdfLine]] = []
    for lines in pages:
        widest = max((len(line.text) * line.size for line in lines), default=0)
        paragraphs: list[_PdfLine] = []
        for index, line in enumerate(lines):
            above = lines[index - 1] if index else None
            # Suite du paragraphe : même police, interligne normal, et la ligne du dessus remplit la largeur.
            if (
                above
                and (above.size, above.bold) == (line.size, line.bold)
                and 0 < above.y - line.y <= 1.15 * line_gap * line.size
                and len(above.text) >= 40
                and len(above.text) * above.size >= 0.7 * widest
                and not _LIST_ITEM.match(line.text)
            ):
                # Le retour à la ligne après « - » est gardé : _normalize_pages recolle le mot coupé.
                separator = "\n" if above.text.endswith("-") else " "
                line = line._replace(text=paragraphs.pop().text + separator + line.text)
            paragraphs.append(line)
        rebuilt.append(paragraphs)

    title_sizes = sorted(
        {line.size for lines in rebuilt for line in lines if line.size > 1.1 * body_size and _is_title(line.text)},
        reverse=True,
    )

    def render(line: _PdfLine) -> str:
        if not _is_title(line.text) or line.text.startswith("- "):
            return line.text
        if line.size in title_sizes:
            return f"{'#' * (title_sizes.index(line.size) + 1)} {line.text}"
        if line.bold and not body_bold and line.size >= body_size:
            return f"{'#' * (len(title_sizes) + 1)} {line.text}"
        return line.text

    return ["\n".join(render(line) for line in lines) for lines in rebuilt]


def _read_pages(path: Path) -> list[str]:
    suffix = path.suffix.casefold()
    if suffix in {".txt", ".md", ".markdown"}:
        return [path.read_text(encoding="utf-8-sig")]
    if suffix == ".pdf":
        return _pdf_pages(PdfReader(str(path)))
    if suffix == ".docx":
        # Lu en mémoire : python-docx garde le fichier ouvert après un échec, Windows refuse alors de le supprimer.
        content = io.BytesIO(path.read_bytes())
        # Un DOCX est une archive : 20 Mo peuvent en cacher des Go, à refuser avant de les décompresser.
        with zipfile.ZipFile(content) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_DOCX_UNPACKED_BYTES:
                raise ValueError("DOCX trop volumineux une fois décompressé")
        lines: list[str] = []
        for block in DocxDocument(content).iter_inner_content():
            if isinstance(block, Table):
                # Une cellule fusionnée sur plusieurs colonnes est rendue plusieurs fois : on la garde une fois.
                lines.extend(
                    " | ".join(cell.text.strip() for cell in dict.fromkeys(row.cells) if cell.text.strip())
                    for row in block.rows
                )
            else:
                lines.append(_docx_line(block))
        return ["\n".join(line for line in lines if line.strip())]
    raise UnsupportedFormatError(f"Unsupported document format: {path.suffix or '(none)'}")


def _read_pages_or_explain(path: Path) -> list[str]:
    """Read pages, turning any parser failure into a message the client can act on."""
    try:
        return _read_pages(path)
    except (OSError, UnsupportedFormatError):
        raise
    # shortcut: un PDF chiffré en AES mais lisible sans mot de passe est refusé aussi ; installer pypdf[crypto] si
    # les clients en déposent souvent.
    except (FileNotDecryptedError, DependencyError) as error:
        raise UnreadableDocumentError(
            f"{path.name} : document protégé. Déposez une copie sans mot de passe ni restriction."
        ) from error
    # Un fichier abîmé peut faire lever n'importe quelle exception à pypdf, python-docx ou zipfile.
    except Exception as error:
        LOGGER.warning("Lecture impossible : %s", path.name, exc_info=True)
        raise UnreadableDocumentError(
            f"{path.name} : document abîmé, impossible à lire. Exportez-le à nouveau puis déposez-le."
        ) from error


def _has_text(page: str) -> bool:
    """False for a page that is empty or only carries its page number (typically a scan)."""
    lines = [line for line in page.splitlines() if line.strip()]
    return len(lines) > 2 or any(not _PAGE_NUMBER.fullmatch(line) for line in lines)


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
        # Certains PDF séparent la lettre et son accent : « é » en deux caractères ne serait jamais reconnu.
        for line in unicodedata.normalize("NFC", page).splitlines():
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


def _sections(pages: list[str]) -> Iterator[tuple[int, str | None, str]]:
    """Split pages at each title, as (page number, title path, text); a section may run over several pages."""
    path: list[tuple[int, str]] = []
    for page_number, page in enumerate(pages, start=1):
        blocks: list[tuple[str | None, list[str]]] = [(_section_name(path), [])]
        for line in page.split("\n"):
            if heading := _HEADING.fullmatch(line):
                level = len(heading[1])
                path = [title for title in path if title[0] < level] + [(level, heading[2])]
                blocks.append((_section_name(path), [heading[2]]))
            else:
                blocks[-1][1].append(line)
        for section, lines in blocks:
            if text := "\n".join(lines).strip():
                yield page_number, section, text


def _section_name(path: list[tuple[int, str]]) -> str | None:
    return " > ".join(title for _, title in path) or None


def _chunk_sections(
    doc_id: str,
    sections: Iterator[tuple[int | None, str | None, str]],
    chunk_size: int,
    overlap: int,
) -> tuple[str, list[Passage]]:
    passages: list[Passage] = []
    full_text_parts: list[str] = []
    document_offset = 0
    for page_number, section, text in sections:
        full_text_parts.append(text)
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            passage_text = text[start:end].strip()
            leading_trim = len(text[start:end]) - len(text[start:end].lstrip())
            if passage_text:
                passages.append(
                    Passage(
                        passage_id=f"{doc_id}-p{len(passages) + 1:04d}",
                        origin="document",
                        source_id=doc_id,
                        page=page_number,
                        section=section,
                        offset=document_offset + start + leading_trim,
                        text=passage_text,
                    )
                )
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
    """Extract one supported document, preserving page (PDF only), section and character offsets.

    Raises UnreadableDocumentError when it is protected, damaged or without any text; pages without
    text in an otherwise readable document are listed in `empty_pages`.
    """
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
    pages = _normalize_pages(_read_pages_or_explain(file_path))
    empty_pages = [number for number, page in enumerate(pages, start=1) if not _has_text(page)]
    if len(empty_pages) == len(pages):
        raise UnreadableDocumentError(
            f"{file_path.name} : aucun texte lisible. Si c'est un scan, déposez le document d'origine "
            "ou une version avec reconnaissance de texte (OCR)."
        )
    # Avec l'extension : « spec.pdf » et « spec.docx » sont deux documents.
    doc_id = f"{dossier_id}-{file_path.name}"
    is_paginated = file_path.suffix.casefold() == ".pdf"
    sections = (
        (number if is_paginated else None, section, text) for number, section, text in _sections(pages)
    )
    text, passages = _chunk_sections(doc_id, sections, chunk_size, overlap)
    return IngestedDocument(
        doc_id=doc_id,
        path=file_path.as_posix(),
        format=file_path.suffix.casefold().lstrip("."),
        page_count=len(pages),
        empty_pages=empty_pages,
        text=text,
        passages=passages,
    )


def ingest_directory(
    directory: str | Path,
    dossier_id: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> IngestionResult:
    """Ingest supported files, skipping unsupported formats with a warning.

    One unreadable document stops the whole dossier: it is never processed without it silently.
    """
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
        documents.append(ingest_file(path, resolved_dossier_id, chunk_size, overlap))
    if not documents:
        raise ValueError(f"No supported documents found in dossier: {root}")
    return IngestionResult(dossier_id=resolved_dossier_id, documents=documents)
