import os
from dataclasses import dataclass
from pathlib import Path

from .adapters.documents import LocalPdfDocuments
from .adapters.sqlite import Library


@dataclass(frozen=True)
class LocalLibrary:
    root: Path
    repository: Library
    documents: LocalPdfDocuments

    @classmethod
    def open(cls, data_dir: str | Path | None = None) -> "LocalLibrary":
        root = Path(data_dir or os.environ.get("SUMMARY_BOOKS_DATA", "data"))
        return cls(root, Library(root), LocalPdfDocuments(root))
