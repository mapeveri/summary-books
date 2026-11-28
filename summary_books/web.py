import logging
import os
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analysis import ProviderLimitError, answer_question
from .storage import Library
from .use_cases import (
    AskBook,
    BookNotFound,
    InvalidUpload,
    ListBooks,
    OpenBookPdf,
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

    @app.exception_handler(BookNotFound)
    async def book_not_found(request, error):
        return JSONResponse({"detail": "Book not found"}, status_code=404)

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
    def book_view(request: Request, book_id: UUID, q: str = ""):
        return render(request, "book.html", **view_book.execute(str(book_id), q))

    @app.post("/books/{book_id}/ask")
    def ask(request: Request, book_id: UUID, question: str = Form(min_length=1, max_length=1000)):
        try:
            answer = ask_book.execute(str(book_id), question)
            error = None
        except BookNotFound:
            raise
        except ProviderLimitError as limit:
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
