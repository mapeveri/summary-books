from ..book_lookup import require_book
from ..errors import PdfPageNotFound
from ..ports import BookRepository, PdfReader


class OpenBookPage:
    def __init__(self, books: BookRepository, reader: PdfReader):
        self.book_repository = books
        self.reader = reader

    def execute(self, book_id: str, page: int, preview: bool = False) -> bytes:
        require_book(self.book_repository, book_id)
        reader = self.reader.page_image if preview else self.reader.page_pdf
        content = reader(book_id, page)
        if content is None:
            raise PdfPageNotFound(page)
        return content
