import logging

from ..domain import Book, study_batches
from .errors import ProviderError
from .ports import Books, Documents, StudyAI


class AnalyzeNextBook:
    def __init__(self, books: Books, documents: Documents, ai: StudyAI, logger: logging.Logger):
        self.books = books
        self.documents = documents
        self.ai = ai
        self.logger = logger

    def execute(self) -> bool:
        book = self.books.next_book()
        if book is None:
            return False
        running = book.start()
        if not self.books.save_state(running, book.state):
            return True
        try:
            finished = self.analyze(running)
        except ProviderError as error:
            self.logger.warning("Book %s: %s", book.id, error)
            self.fail(running, str(error))
        except Exception:
            self.logger.exception("Could not process book %s", book.id)
            self.fail(running, "Analysis stopped. Check the PDF and AI settings, then try again.")
        else:
            self.books.save_state(finished, running.state)
        return True

    def analyze(self, book: Book) -> Book:
        if book.total:
            batches = study_batches(self.books.passages(book.id))
        else:
            passages, missing = self.documents.extract(book.id)
            if not passages:
                raise ValueError("The PDF has no selectable text.")
            batches = study_batches(passages)
            book = book.indexed(len(batches), missing)
            self.books.save_passages(book, passages)

        for index in range(book.next_batch, len(batches)):
            notes = self.ai.study_notes(batches[index])
            book = book.batch_completed(index)
            self.books.save_notes(book, notes)
        return book.finish()

    def fail(self, book: Book, message: str) -> None:
        self.books.save_state(book.fail(message), book.state)
