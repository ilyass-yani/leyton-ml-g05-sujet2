"""Document ingestion and project-profile extraction."""

from .documents import (
    UnreadableDocumentError,
    ingest_directory,
    ingest_file,
)
from .profile import RuleBasedProfileExtractor

__all__ = [
    "RuleBasedProfileExtractor",
    "UnreadableDocumentError",
    "ingest_directory",
    "ingest_file",
]
