from typing import BinaryIO
from uuid import uuid4

from ...domain import Book, PdfUpload
from ..ports import BookRepository, PdfUploader


class UploadBook:
    def __init__(self, books: BookRepository, uploader: PdfUploader):
        self.book_repository = books
        self.uploader = uploader

    def execute(self, stream: BinaryIO, filename: str | None) -> str:
        upload = PdfUpload.receive(filename, stream)
        book = Book(str(uuid4()), upload.name)
        self.uploader.save(book.id, upload.chunks())
        try:
            self.book_repository.add(book)
        except Exception:
            self.uploader.remove(book.id)
            raise
        return book.id
