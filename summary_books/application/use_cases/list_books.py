from ...domain import Book
from ..ports import BookRepository


class ListBooks:
    def __init__(self, books: BookRepository):
        self.book_repository = books

    def execute(self) -> list[Book]:
        return self.book_repository.books()
