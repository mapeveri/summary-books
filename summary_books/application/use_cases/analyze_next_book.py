import logging

from ...domain import Book, Passage, study_batches
from ..errors import ProviderError
from ..ports import BookRepository, PdfReader, StudyEditor


class AnalyzeNextBook:
    def __init__(self, books: BookRepository, reader: PdfReader, ai: StudyEditor, logger: logging.Logger):
        self.book_repository = books
        self.reader = reader
        self.ai = ai
        self.logger = logger

    def execute(self) -> bool:
        book = self.book_repository.next_book()
        if book is None:
            return False
        running = book.start()
        if not self.book_repository.save_state(running, book.state):
            return True
        try:
            finished = self._analyze(running)
        except ProviderError as error:
            self.logger.warning("Book %s: %s", book.id, error)
            self._fail(running, str(error))
        except Exception:
            self.logger.exception("Could not process book %s", book.id)
            self._fail(running, "Analysis stopped. Check the PDF and AI settings, then try again.")
        else:
            self.book_repository.save_state(finished, running.state)
        return True

    def _analyze(self, book: Book) -> Book:
        if not book.total:
            book, batches = self._index(book)
        else:
            batches = study_batches(self.book_repository.passages(book.id))

        for index in range(book.next_batch, len(batches)):
            notes = self.ai.study_notes(batches[index])
            book = book.batch_completed(index)
            self.book_repository.save_notes(book, notes)
        return book.finish()

    def _index(self, book: Book) -> tuple[Book, list[list[Passage]]]:
        passages, missing = self.reader.extract(book.id)
        if not passages:
            raise ValueError("The PDF has no selectable text.")
        batches = study_batches(passages)
        indexed = book.indexed(len(batches), missing)
        self.book_repository.save_passages(indexed, passages)
        return indexed, batches

    def _fail(self, book: Book, message: str) -> None:
        self.book_repository.save_state(book.fail(message), book.state)
