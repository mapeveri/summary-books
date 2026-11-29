from ..domain import Book
from .errors import BookNotFound
from .ports import BookRepository


def require_book(books: BookRepository, book_id: str) -> Book:
    book = books.book(book_id)
    if book is None:
        raise BookNotFound(book_id)
    return book
