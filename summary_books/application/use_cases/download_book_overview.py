from ..book_lookup import require_book
from ..errors import OverviewUnavailable
from ..ports import BookRepository, GuidePdfWriter, GuideRepository


class DownloadBookOverview:
    def __init__(self, books: BookRepository, guides: GuideRepository, writer: GuidePdfWriter):
        self.book_repository = books
        self.guide_repository = guides
        self.writer = writer

    def execute(self, book_id: str) -> bytes:
        book = require_book(self.book_repository, book_id)
        overview = self.guide_repository.overview(book_id)
        if not overview:
            raise OverviewUnavailable("Generate an overview before downloading it.")
        passages = {passage.id: passage for passage in self.book_repository.passages(book_id)}
        return self.writer.write(book.name, overview, passages)
