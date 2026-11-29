from ..book_lookup import require_book
from ..ports import BookRepository


class RetryBookAnalysis:
    def __init__(self, books: BookRepository):
        self.book_repository = books

    def execute(self, book_id: str) -> None:
        book = require_book(self.book_repository, book_id)
        retried = book.retry()
        if retried is not book:
            self.book_repository.save_state(retried, book.state)
