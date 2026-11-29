from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from ..domain import AnalysisState, Book, Note, Passage, PdfUpload
from ..domain.languages import OVERVIEW_LANGUAGES
from .build_guide import BuildGuide
from .errors import BookNotFound, OverviewGenerationFailed, OverviewUnavailable, PdfPageNotFound, ProviderError
from .ports import Books, Documents, GuideExport, Guides, StudyAI


STUDY_GUIDE_NOTES_PER_PAGE = 12
MAX_QUESTION_EVIDENCE_PASSAGES = 8
FIRST_GUIDE_PAGE = 1


def _require_book(books: Books, book_id: str) -> Book:
    book = books.book(book_id)
    if book is None:
        raise BookNotFound(book_id)
    return book


class ListBooks:
    def __init__(self, books: Books):
        self.books = books

    def execute(self) -> list[Book]:
        return self.books.books()


class UploadBook:
    def __init__(self, books: Books, documents: Documents):
        self.books = books
        self.documents = documents

    def execute(self, stream: BinaryIO, filename: str | None) -> str:
        upload = PdfUpload.receive(filename, stream)
        book = Book(str(uuid4()), upload.name)
        self.documents.save(book.id, upload.chunks())
        try:
            self.books.add(book)
        except Exception:
            self.documents.remove(book.id)
            raise
        return book.id


@dataclass(frozen=True)
class BookView:
    book: Book
    notes: list[Note]
    notes_count: int
    guide_page: int
    guide_pages: int
    overview: list[Note] | None
    overview_error: str | None
    passages: dict[int, Passage]
    results: list[Passage]
    query: str


class ViewBook:
    def __init__(self, books: Books, guides: Guides):
        self.books = books
        self.guides = guides

    def execute(self, book_id: str, query: str = "", guide_page: int = FIRST_GUIDE_PAGE) -> BookView:
        book = _require_book(self.books, book_id)
        notes = self.books.notes(book_id)
        passages = self.books.passages(book_id)
        page_notes, guide_page, guide_pages = self._paginate(notes, guide_page)
        return BookView(
            book, page_notes, len(notes), guide_page, guide_pages,
            self.guides.overview(book_id), self.guides.overview_error(book_id),
            {passage.id: passage for passage in passages},
            self.books.search(book_id, query) if query else [], query,
        )


    @staticmethod
    def _paginate(notes: list[Note], requested: int) -> tuple[list[Note], int, int]:
        page_size = STUDY_GUIDE_NOTES_PER_PAGE
        pages = max(FIRST_GUIDE_PAGE, ceil(len(notes) / page_size))
        page = min(max(FIRST_GUIDE_PAGE, requested), pages)
        start = (page - FIRST_GUIDE_PAGE) * page_size
        return notes[start:start + page_size], page, pages


class AskBook:
    def __init__(self, books: Books, ai: StudyAI):
        self.books = books
        self.ai = ai

    def execute(self, book_id: str, question: str) -> list[Note]:
        _require_book(self.books, book_id)
        passages = self.books.search(book_id, question)
        if not passages:
            return []
        return self.ai.answer_question(passages[:MAX_QUESTION_EVIDENCE_PASSAGES], question)


class OpenBookPdf:
    def __init__(self, books: Books, documents: Documents):
        self.books = books
        self.documents = documents

    def execute(self, book_id: str) -> Path:
        _require_book(self.books, book_id)
        return self.documents.location(book_id)


class RetryBookAnalysis:
    def __init__(self, books: Books):
        self.books = books

    def execute(self, book_id: str) -> None:
        book = _require_book(self.books, book_id)
        retried = book.retry()
        if retried is not book:
            self.books.save_state(retried, book.state)


class OpenBookPage:
    def __init__(self, books: Books, documents: Documents):
        self.books = books
        self.documents = documents

    def execute(self, book_id: str, page: int, preview: bool = False) -> bytes:
        _require_book(self.books, book_id)
        reader = self.documents.page_image if preview else self.documents.page_pdf
        content = reader(book_id, page)
        if content is None:
            raise PdfPageNotFound(page)
        return content


class GenerateBookOverview:
    def __init__(self, books: Books, guides: Guides, documents: Documents, builder: BuildGuide):
        self.books = books
        self.guides = guides
        self.documents = documents
        self.builder = builder

    def execute(self, book_id: str, language_code: str) -> None:
        book = _require_book(self.books, book_id)
        if book.state != AnalysisState.READY:
            raise OverviewUnavailable("The overview is available after analysis finishes.")
        language = OVERVIEW_LANGUAGES.get(language_code)
        if language is None:
            raise OverviewUnavailable("Choose a language for the overview.")
        passages = self.books.passages(book_id)
        if not passages:
            raise OverviewUnavailable("There are no cited notes to summarize.")
        overview = self._build(book_id, passages, language_code, language[1])
        self.guides.save_overview(book_id, overview, language_code)

    def _build(self, book_id: str, passages: list[Passage], language_code: str, language: str) -> list[Note]:
        try:
            overview = self.builder.execute(
                book_id, passages, self.documents.chapters(book_id), language_code, language,
            )
            if not overview:
                raise ProviderError("The AI did not return a usable guide. Try again.")
            return overview
        except Exception as error:
            message = (
                str(error) if isinstance(error, ProviderError)
                else "The AI could not generate the summary. Check the server log for details."
            )
            self.guides.save_overview_error(book_id, message)
            raise OverviewGenerationFailed(message) from error


class DownloadBookOverview:
    def __init__(self, books: Books, guides: Guides, make_pdf: GuideExport):
        self.books = books
        self.guides = guides
        self.make_pdf = make_pdf

    def execute(self, book_id: str) -> bytes:
        book = _require_book(self.books, book_id)
        overview = self.guides.overview(book_id)
        if not overview:
            raise OverviewUnavailable("Generate an overview before downloading it.")
        passages = {passage.id: passage for passage in self.books.passages(book_id)}
        return self.make_pdf(book.name, overview, passages)
