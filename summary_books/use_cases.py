import json
from pathlib import Path
from uuid import uuid4

MAX_PDF_SIZE = 100 * 1024 * 1024


class BookNotFound(LookupError):
    pass


class InvalidUpload(ValueError):
    pass


def require_book(library, book_id):
    book = library.book(book_id)
    if book is None:
        raise BookNotFound(book_id)
    return book


class ListBooks:
    def __init__(self, library):
        self.library = library

    def execute(self):
        return self.library.books()


class UploadBook:
    def __init__(self, library):
        self.library = library

    def execute(self, stream, filename):
        header = stream.read(1024)
        if b"%PDF-" not in header:
            raise InvalidUpload("Select a PDF file.")

        book_id = str(uuid4())
        path = self.library.pdf(book_id)
        size = len(header)
        try:
            with path.open("wb") as output:
                output.write(header)
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_PDF_SIZE:
                        raise InvalidUpload("The PDF exceeds 100 MB.")
                    output.write(chunk)
            self.library.add(book_id, Path(filename or "Book.pdf").name)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return book_id


class ViewBook:
    def __init__(self, library):
        self.library = library

    def execute(self, book_id, query=""):
        book = require_book(self.library, book_id)
        notes = self.library.notes(book_id)
        passages = self.library.passages(book_id)
        return {
            "book": book,
            "notes": notes,
            "passages": {passage.id: passage for passage in passages},
            "results": self.library.search(book_id, query) if query else [],
            "missing": json.loads(book["missing"]),
            "query": query,
        }


class AskBook:
    def __init__(self, library, answer):
        self.library = library
        self.answer = answer

    def execute(self, book_id, question):
        require_book(self.library, book_id)
        passages = self.library.search(book_id, question)
        if not passages:
            return []
        return self.answer(passages[:8], question)


class OpenBookPdf:
    def __init__(self, library):
        self.library = library

    def execute(self, book_id):
        require_book(self.library, book_id)
        return self.library.pdf(book_id)


class RetryBookAnalysis:
    def __init__(self, library):
        self.library = library

    def execute(self, book_id):
        require_book(self.library, book_id)
        self.library.retry(book_id)
