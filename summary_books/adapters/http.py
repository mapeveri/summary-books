import logging
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..application.build_guide import BuildGuide
from ..application.errors import (
    BookNotFound, OverviewGenerationFailed, OverviewUnavailable, PdfPageNotFound, ProviderError,
)
from ..application.ports import Books, Documents, GuideExport, Guides, StudyAI
from ..domain import InvalidUpload
from ..domain.languages import OVERVIEW_LANGUAGES
from ..application.use_cases import (
    AskBook,
    DownloadBookOverview,
    GenerateBookOverview,
    ListBooks,
    OpenBookPage,
    OpenBookPdf,
    RetryBookAnalysis,
    UploadBook,
    ViewBook,
)

ROOT = Path(__file__).parent.parent
templates = Jinja2Templates(directory=ROOT / "templates")


def create_web_app(
    books: Books, guides: Guides, documents: Documents, ai: StudyAI, export: GuideExport,
) -> FastAPI:
    app = FastAPI(title="Summary Books")
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    list_books = ListBooks(books)
    upload_book = UploadBook(books, documents)
    view_book = ViewBook(books, guides)
    ask_book = AskBook(books, ai)
    open_pdf = OpenBookPdf(books, documents)
    retry_analysis = RetryBookAnalysis(books)
    open_page = OpenBookPage(books, documents)
    logger = logging.getLogger("uvicorn.error")
    generate_overview = GenerateBookOverview(books, guides, documents, BuildGuide(ai, guides, logger))
    download_overview = DownloadBookOverview(books, guides, export)

    def book_context(book_id, query="", guide_page=1):
        view = view_book.execute(str(book_id), query, guide_page)
        return {**vars(view), "missing": view.book.missing, "overview_languages": OVERVIEW_LANGUAGES}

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
        return render(request, "book.html", **book_context(book_id, q, guide_page))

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
            open_page.execute(str(book_id), page, preview=True), media_type="image/png",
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
