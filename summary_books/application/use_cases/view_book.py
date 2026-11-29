from dataclasses import dataclass
from math import ceil

from ...domain import Book, Note, Passage
from ..book_lookup import require_book
from ..ports import BookRepository, GuideRepository


STUDY_GUIDE_NOTES_PER_PAGE = 12
FIRST_GUIDE_PAGE = 1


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
    def __init__(self, books: BookRepository, guides: GuideRepository):
        self.book_repository = books
        self.guide_repository = guides

    def execute(self, book_id: str, query: str = "", guide_page: int = FIRST_GUIDE_PAGE) -> BookView:
        book = require_book(self.book_repository, book_id)
        notes = self.book_repository.notes(book_id)
        passages = self.book_repository.passages(book_id)
        page_notes, guide_page, guide_pages = self._paginate(notes, guide_page)
        return BookView(
            book, page_notes, len(notes), guide_page, guide_pages,
            self.guide_repository.overview(book_id), self.guide_repository.overview_error(book_id),
            {passage.id: passage for passage in passages},
            self.book_repository.search(book_id, query) if query else [], query,
        )

    @staticmethod
    def _paginate(notes: list[Note], requested: int) -> tuple[list[Note], int, int]:
        page_size = STUDY_GUIDE_NOTES_PER_PAGE
        pages = max(FIRST_GUIDE_PAGE, ceil(len(notes) / page_size))
        page = min(max(FIRST_GUIDE_PAGE, requested), pages)
        start = (page - FIRST_GUIDE_PAGE) * page_size
        return notes[start:start + page_size], page, pages
