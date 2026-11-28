import json
from functools import partial
from math import ceil
from pathlib import Path
from uuid import uuid4

from .analysis import ProviderError

MAX_PDF_SIZE = 100 * 1024 * 1024
OVERVIEW_LANGUAGES = {
    "es": ("Español", "Spanish"),
    "en": ("English", "English"),
    "pt": ("Português", "Portuguese"),
    "fr": ("Français", "French"),
    "it": ("Italiano", "Italian"),
    "de": ("Deutsch", "German"),
}


class BookNotFound(LookupError):
    pass


class OverviewUnavailable(ValueError):
    pass


class OverviewGenerationFailed(RuntimeError):
    pass


class PdfPageNotFound(LookupError):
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


def compact_overview(notes):
    return notes or None


class ViewBook:
    def __init__(self, library):
        self.library = library

    def execute(self, book_id, query="", guide_page=1):
        book = require_book(self.library, book_id)
        notes = self.library.notes(book_id)
        passages = self.library.passages(book_id)
        page_size = 12
        guide_pages = max(1, ceil(len(notes) / page_size))
        guide_page = min(max(1, guide_page), guide_pages)
        start = (guide_page - 1) * page_size
        return {
            "book": book,
            "notes": notes[start:start + page_size],
            "notes_count": len(notes),
            "guide_page": guide_page,
            "guide_pages": guide_pages,
            "overview": compact_overview(self.library.overview(book_id)),
            "overview_languages": OVERVIEW_LANGUAGES,
            "overview_error": self.library.overview_error(book_id),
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


class OpenBookPage:
    def __init__(self, library, extract_page):
        self.library = library
        self.extract_page = extract_page

    def execute(self, book_id, page):
        require_book(self.library, book_id)
        content = self.extract_page(self.library.pdf(book_id), page)
        if content is None:
            raise PdfPageNotFound(page)
        return content


class GenerateBookOverview:
    def __init__(self, library, summarize, chapters):
        self.library = library
        self.summarize = summarize
        self.chapters = chapters

    def execute(self, book_id, language_code):
        book = require_book(self.library, book_id)
        if book["state"] != "ready":
            raise OverviewUnavailable("The overview is available after analysis finishes.")
        language = OVERVIEW_LANGUAGES.get(language_code)
        if language is None:
            raise OverviewUnavailable("Choose a language for the overview.")
        passages = self.library.passages(book_id)
        if not passages:
            raise OverviewUnavailable("There are no cited notes to summarize.")
        try:
            overview = self.summarize(
                passages, self.chapters(self.library.pdf(book_id)), language[1],
                self.library.overview_groups(book_id, language_code),
                partial(self.library.save_overview_group, book_id, language_code),
                partial(self.library.overview_steps, book_id, language_code),
                partial(self.library.save_overview_step, book_id, language_code),
            )
            if not compact_overview(overview):
                raise ProviderError("The AI did not return a usable guide. Try again.")
        except ProviderError as error:
            self.library.save_overview_error(book_id, str(error))
            raise OverviewGenerationFailed(str(error)) from error
        except Exception as error:
            message = "The AI could not generate the summary. Check the server log for details."
            self.library.save_overview_error(book_id, message)
            raise OverviewGenerationFailed(message) from error
        self.library.save_overview(book_id, overview, language_code)


class DownloadBookOverview:
    def __init__(self, library, make_pdf):
        self.library = library
        self.make_pdf = make_pdf

    def execute(self, book_id):
        book = require_book(self.library, book_id)
        overview = compact_overview(self.library.overview(book_id))
        if not overview:
            raise OverviewUnavailable("Generate an overview before downloading it.")
        passages = {passage.id: passage for passage in self.library.passages(book_id)}
        return self.make_pdf(book["name"], overview, passages)
