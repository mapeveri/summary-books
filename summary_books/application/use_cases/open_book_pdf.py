from pathlib import Path

from ..book_lookup import require_book
from ..ports import BookRepository, PdfReader


class OpenBookPdf:
    def __init__(self, books: BookRepository, reader: PdfReader):
        self.book_repository = books
        self.reader = reader

    def execute(self, book_id: str) -> Path:
        require_book(self.book_repository, book_id)
        return self.reader.location(book_id)
