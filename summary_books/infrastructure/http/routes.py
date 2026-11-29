import logging
from http import HTTPStatus
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ...application.errors import (
    BookNotFound, OverviewGenerationFailed, OverviewUnavailable, PdfPageNotFound, ProviderError,
)
from ...application.ports import BookRepository, GuidePdfWriter, GuideRepository, PdfReader, PdfUploader, StudyEditor
from ...domain import InvalidUpload
from ...domain.languages import OVERVIEW_LANGUAGES
from ...application.use_cases.ask_book import AskBook
from ...application.use_cases.download_book_overview import DownloadBookOverview
from ...application.use_cases.generate_book_overview import GenerateBookOverview
from ...application.use_cases.list_books import ListBooks
from ...application.use_cases.open_book_page import OpenBookPage
from ...application.use_cases.open_book_pdf import OpenBookPdf
from ...application.use_cases.retry_book_analysis import RetryBookAnalysis
from ...application.use_cases.upload_book import UploadBook
from ...application.use_cases.view_book import FIRST_GUIDE_PAGE, ViewBook

HTTP_ASSETS_DIRECTORY = Path(__file__).parent
TEMPLATES_DIRECTORY = HTTP_ASSETS_DIRECTORY / "templates"
STATIC_DIRECTORY = HTTP_ASSETS_DIRECTORY / "static"
QUESTION_MIN_LENGTH = 1
QUESTION_MAX_LENGTH = 1000
PDF_MEDIA_TYPE = "application/pdf"
PAGE_IMAGE_MEDIA_TYPE = "image/png"

templates = Jinja2Templates(directory=TEMPLATES_DIRECTORY)


def create_web_app(
    books: BookRepository,
    guides: GuideRepository,
    reader: PdfReader,
    uploader: PdfUploader,
    editor: StudyEditor,
    writer: GuidePdfWriter,
) -> FastAPI:
    app = FastAPI(title="Summary Books")
    app.mount("/static", StaticFiles(directory=STATIC_DIRECTORY), name="static")
    list_books = ListBooks(books)
    upload_book = UploadBook(books, uploader)
    view_book = ViewBook(books, guides)
    ask_book = AskBook(books, editor)
    open_pdf = OpenBookPdf(books, reader)
    retry_analysis = RetryBookAnalysis(books)
    open_page = OpenBookPage(books, reader)
    logger = logging.getLogger("uvicorn.error")
    generate_overview = GenerateBookOverview(books, guides, reader, editor, logger)
    download_overview = DownloadBookOverview(books, guides, writer)

    def book_context(book_id, query="", guide_page=FIRST_GUIDE_PAGE):
        view = view_book.execute(str(book_id), query, guide_page)
        return {**vars(view), "missing": view.book.missing, "overview_languages": OVERVIEW_LANGUAGES}

    @app.exception_handler(BookNotFound)
    async def book_not_found(request, error):
        return JSONResponse({"detail": "Book not found"}, status_code=HTTPStatus.NOT_FOUND)

    @app.exception_handler(PdfPageNotFound)
    async def page_not_found(request, error):
        return JSONResponse({"detail": "PDF page not found"}, status_code=HTTPStatus.NOT_FOUND)

    def render(request, name, **context):
        return templates.TemplateResponse(request=request, name=name, context=context)

    @app.get("/")
    def home(request: Request):
        return render(request, "home.html", books=list_books.execute())

    @app.post("/books")
    def upload(request: Request, file: UploadFile = File(...)):
        try:
            book_id = upload_book.execute(file.file, file.filename)
        except InvalidUpload as error:
            return render(request, "home.html", books=list_books.execute(), error=str(error))
        return RedirectResponse(f"/books/{book_id}", status_code=HTTPStatus.SEE_OTHER)

    @app.get("/books/{book_id}")
    def book_view(request: Request, book_id: UUID, q: str = "", guide_page: int = FIRST_GUIDE_PAGE):
        return render(request, "book.html", **book_context(book_id, q, guide_page))

    @app.post("/books/{book_id}/ask")
    def ask(request: Request, book_id: UUID, question: str = Form(min_length=QUESTION_MIN_LENGTH, max_length=QUESTION_MAX_LENGTH)):
        try:
            answer = ask_book.execute(str(book_id), question)
            error = None
        except BookNotFound:
            raise
        except ProviderError as limit:
            answer = None
            error = str(limit)
        except Exception:
            logging.exception("Could not answer question for book %s", book_id)
            answer = None
            error = "The AI could not answer. Try again."
        return render(
            request, "book.html", **book_context(book_id),
            question=question, answer=answer, error=error,
        )

    @app.post("/books/{book_id}/overview")
    def overview(request: Request, book_id: UUID, language: str = Form(...)):
        try:
            generate_overview.execute(str(book_id), language)
        except OverviewUnavailable as error:
            context = book_context(book_id)
            context["overview_error"] = str(error)
            return render(request, "book.html", **context)
        except OverviewGenerationFailed as error:
            logging.getLogger("uvicorn.error").warning("Summary for %s failed: %s", book_id, error)
            if not isinstance(error.__cause__, ProviderError):
                logging.exception("Could not generate summary for %s", book_id)
            return render(request, "book.html", **book_context(book_id))
        return RedirectResponse(f"/books/{book_id}#overview", status_code=HTTPStatus.SEE_OTHER)

    @app.get("/books/{book_id}/overview.pdf")
    def download_overview_pdf(book_id: UUID):
        try:
            content = download_overview.execute(str(book_id))
        except OverviewUnavailable as error:
            return JSONResponse({"detail": str(error)}, status_code=HTTPStatus.NOT_FOUND)
        return Response(
            content, media_type=PDF_MEDIA_TYPE,
            headers={"Content-Disposition": 'attachment; filename="book-overview.pdf"'},
        )

    @app.get("/books/{book_id}/pages/{page}.pdf")
    def pdf_page(book_id: UUID, page: int):
        return Response(
            open_page.execute(str(book_id), page), media_type=PDF_MEDIA_TYPE,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/books/{book_id}/pages/{page}.png")
    def pdf_page_preview(book_id: UUID, page: int):
        return Response(
            open_page.execute(str(book_id), page, preview=True), media_type=PAGE_IMAGE_MEDIA_TYPE,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/books/{book_id}/pdf")
    def pdf(book_id: UUID):
        return FileResponse(
            open_pdf.execute(str(book_id)), media_type=PDF_MEDIA_TYPE,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.post("/books/{book_id}/retry")
    def retry(book_id: UUID):
        retry_analysis.execute(str(book_id))
        return RedirectResponse(f"/books/{book_id}", status_code=HTTPStatus.SEE_OTHER)

    return app
