import logging
import os
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analysis import ProviderError, answer_question, summarize_book
from .pdf_reader import chapter_headings, extract_page, render_page
from .pdf_export import overview_pdf
from .storage import Library
from .use_cases import (
    AskBook,
    BookNotFound,
    DownloadBookOverview,
    GenerateBookOverview,
    InvalidUpload,
    ListBooks,
    OpenBookPage,
    OpenBookPdf,
    OverviewGenerationFailed,
    OverviewUnavailable,
    PdfPageNotFound,
    RetryBookAnalysis,
    UploadBook,
    ViewBook,
)

ROOT = Path(__file__).parent
templates = Jinja2Templates(directory=ROOT / "templates")


def create_app(data_dir=None):
    app = FastAPI(title="Summary Books")
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    library = Library(data_dir or os.environ.get("SUMMARY_BOOKS_DATA", "data"))
    list_books = ListBooks(library)
    upload_book = UploadBook(library)
    view_book = ViewBook(library)
    ask_book = AskBook(library, answer_question)
    open_pdf = OpenBookPdf(library)
    retry_analysis = RetryBookAnalysis(library)
    open_page = OpenBookPage(library, extract_page)
    preview_page = OpenBookPage(library, render_page)
    generate_overview = GenerateBookOverview(library, summarize_book, chapter_headings)
    download_overview = DownloadBookOverview(library, overview_pdf)

    @app.exception_handler(BookNotFound)
    async def book_not_found(request, error):
        return JSONResponse({"detail": "Book not found"}, status_code=404)

    @app.exception_handler(PdfPageNotFound)
    async def page_not_found(request, error):
        return JSONResponse({"detail": "PDF page not found"}, status_code=404)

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
        return RedirectResponse(f"/books/{book_id}", status_code=303)

    @app.get("/books/{book_id}")
    def book_view(request: Request, book_id: UUID, q: str = "", guide_page: int = 1):
        return render(request, "book.html", **view_book.execute(str(book_id), q, guide_page))

    @app.post("/books/{book_id}/ask")
    def ask(request: Request, book_id: UUID, question: str = Form(min_length=1, max_length=1000)):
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
            request, "book.html", **view_book.execute(str(book_id)),
            question=question, answer=answer, error=error,
        )

    @app.post("/books/{book_id}/overview")
    def overview(request: Request, book_id: UUID, language: str = Form(...)):
        try:
            generate_overview.execute(str(book_id), language)
        except OverviewUnavailable as error:
            context = view_book.execute(str(book_id))
            context["overview_error"] = str(error)
            return render(request, "book.html", **context)
        except OverviewGenerationFailed as error:
            logging.getLogger("uvicorn.error").warning("Summary for %s failed: %s", book_id, error)
            if not isinstance(error.__cause__, ProviderError):
                logging.exception("Could not generate summary for %s", book_id)
            return render(request, "book.html", **view_book.execute(str(book_id)))
        return RedirectResponse(f"/books/{book_id}#overview", status_code=303)

    @app.get("/books/{book_id}/overview.pdf")
    def download_overview_pdf(book_id: UUID):
        try:
            content = download_overview.execute(str(book_id))
        except OverviewUnavailable as error:
            return JSONResponse({"detail": str(error)}, status_code=404)
        return Response(
            content, media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="book-overview.pdf"'},
        )

    @app.get("/books/{book_id}/pages/{page}.pdf")
    def pdf_page(book_id: UUID, page: int):
        return Response(
            open_page.execute(str(book_id), page), media_type="application/pdf",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/books/{book_id}/pages/{page}.png")
    def pdf_page_preview(book_id: UUID, page: int):
        return Response(
            preview_page.execute(str(book_id), page), media_type="image/png",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/books/{book_id}/pdf")
    def pdf(book_id: UUID):
        return FileResponse(
            open_pdf.execute(str(book_id)), media_type="application/pdf",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.post("/books/{book_id}/retry")
    def retry(book_id: UUID):
        retry_analysis.execute(str(book_id))
        return RedirectResponse(f"/books/{book_id}", status_code=303)

    return app
