import os
from dataclasses import dataclass
from pathlib import Path

from .infrastructure.documents import LocalPdfDocuments
from .infrastructure.sqlite import Library


DEFAULT_DATA_DIRECTORY = "data"


@dataclass(frozen=True)
class LocalLibrary:
    root: Path
    repository: Library
    documents: LocalPdfDocuments

    @classmethod
    def open(cls, data_dir: str | Path | None = None) -> "LocalLibrary":
        root = Path(data_dir or os.environ.get("SUMMARY_BOOKS_DATA", DEFAULT_DATA_DIRECTORY))
        return cls(root, Library(root), LocalPdfDocuments(root))
