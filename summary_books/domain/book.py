from dataclasses import dataclass, replace
from enum import Enum
from pathlib import PurePath
from typing import BinaryIO, Iterator

from .guide import Passage


BYTES_PER_MEBIBYTE = 1024 * 1024
PDF_HEADER_BYTES = 1024
PDF_UPLOAD_CHUNK_BYTES = BYTES_PER_MEBIBYTE
MAX_PDF_UPLOAD_MEBIBYTES = 100
MAX_PDF_UPLOAD_BYTES = MAX_PDF_UPLOAD_MEBIBYTES * BYTES_PER_MEBIBYTE
PDF_SIGNATURE = b"%PDF-"
DEFAULT_PDF_FILENAME = "Book.pdf"
STUDY_BATCH_MAX_CHARACTERS = 9000


class AnalysisState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    FAILED = "failed"
    READY = "ready"


@dataclass(frozen=True)
class Book:
    id: str
    name: str
    state: AnalysisState = AnalysisState.QUEUED
    error: str | None = None
    total: int = 0
    next_batch: int = 0
    missing: tuple[int, ...] = ()

    def start(self) -> "Book":
        if self.state not in (AnalysisState.QUEUED, AnalysisState.RUNNING):
            raise ValueError("Only queued or interrupted analyses can start.")
        return replace(self, state=AnalysisState.RUNNING, error=None)

    def indexed(self, batches: int, missing: list[int]) -> "Book":
        if self.state != AnalysisState.RUNNING or self.total or batches < 1:
            raise ValueError("A running analysis can index the book once.")
        return replace(self, total=batches, missing=tuple(missing))

    def batch_completed(self, index: int) -> "Book":
        if self.state != AnalysisState.RUNNING or index != self.next_batch or index >= self.total:
            raise ValueError("Analysis batches must be completed in order.")
        return replace(self, next_batch=index + 1)

    def finish(self) -> "Book":
        if self.state != AnalysisState.RUNNING or not self.total or self.next_batch != self.total:
            raise ValueError("All analysis batches must finish before the book is ready.")
        return replace(self, state=AnalysisState.READY)

    def fail(self, error: str) -> "Book":
        if self.state != AnalysisState.RUNNING:
            raise ValueError("Only a running analysis can fail.")
        return replace(self, state=AnalysisState.FAILED, error=error)

    def retry(self) -> "Book":
        if self.state != AnalysisState.FAILED:
            return self
        return replace(self, state=AnalysisState.QUEUED, error=None)


class InvalidUpload(ValueError):
    pass


@dataclass(frozen=True)
class PdfUpload:
    name: str
    stream: BinaryIO

    @classmethod
    def receive(cls, filename: str | None, stream: BinaryIO) -> "PdfUpload":
        return cls(PurePath(filename or DEFAULT_PDF_FILENAME).name, stream)

    def chunks(self) -> Iterator[bytes]:
        header = self.stream.read(PDF_HEADER_BYTES)
        if PDF_SIGNATURE not in header:
            raise InvalidUpload("Select a PDF file.")
        size = len(header)
        yield header
        while chunk := self.stream.read(PDF_UPLOAD_CHUNK_BYTES):
            size += len(chunk)
            if size > MAX_PDF_UPLOAD_BYTES:
                raise InvalidUpload(f"The PDF exceeds {MAX_PDF_UPLOAD_MEBIBYTES} MB.")
            yield chunk


def study_batches(passages: list[Passage]) -> list[list[Passage]]:
    batches: list[list[Passage]] = []
    current: list[Passage] = []
    length = 0
    for passage in passages:
        if current and length + len(passage.text) > STUDY_BATCH_MAX_CHARACTERS:
            batches.append(current)
            current = []
            length = 0
        current.append(passage)
        length += len(passage.text)
    if current:
        batches.append(current)
    return batches
