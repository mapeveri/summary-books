import os
from dataclasses import dataclass
from pathlib import Path

from .infrastructure.documents import LocalPdfReader, LocalPdfUploader
from .infrastructure.sqlite_library_repository import SQLiteLibraryRepository


DEFAULT_DATA_DIRECTORY = "data"


@dataclass(frozen=True)
class LocalLibrary:
    root: Path
    repository: SQLiteLibraryRepository
    reader: LocalPdfReader
    uploader: LocalPdfUploader

    @classmethod
    def open(cls, data_dir: str | Path | None = None) -> "LocalLibrary":
        root = Path(data_dir or os.environ.get("SUMMARY_BOOKS_DATA", DEFAULT_DATA_DIRECTORY))
        return cls(root, SQLiteLibraryRepository(root), LocalPdfReader(root), LocalPdfUploader(root))
