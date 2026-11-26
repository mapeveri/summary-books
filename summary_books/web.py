import json
import logging
import os
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analysis import answer_question
from .storage import Library

ROOT = Path(__file__).parent
MAX_PDF_SIZE = 100 * 1024 * 1024
templates = Jinja2Templates(directory=ROOT / "templates")


def create_app(data_dir=None):
    app = FastAPI(title="Summary Books")
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    library = Library(data_dir or os.environ.get("SUMMARY_BOOKS_DATA", "data"))

    def find_book(book_id):
        book = library.book(str(book_id))
        if book is None:
            raise HTTPException(404, "Libro no encontrado")
        return book

    def render(request, name, **context):
        return templates.TemplateResponse(request=request, name=name, context=context)

    @app.get("/")
    def home(request: Request):
        return render(request, "home.html", books=library.books())

    @app.post("/books")
    def upload(request: Request, file: UploadFile = File(...)):
        book_id = str(uuid4())
        path = library.pdf(book_id)
        try:
            header = file.file.read(1024)
            if b"%PDF-" not in header:
                raise ValueError("Selecciona un archivo PDF.")
            size = len(header)
            with path.open("wb") as output:
                output.write(header)
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_PDF_SIZE:
                        raise ValueError("El PDF supera los 100 MB.")
                    output.write(chunk)
            library.add(book_id, Path(file.filename or "Libro.pdf").name)
        except ValueError as error:
            path.unlink(missing_ok=True)
            return render(request, "home.html", books=library.books(), error=str(error))
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return RedirectResponse(f"/books/{book_id}", status_code=303)

    @app.get("/books/{book_id}")
    def book_view(request: Request, book_id: UUID, q: str = ""):
        return show_book(request, book_id, q)

    def show_book(request, book_id, query="", question="", answer=None, error=None):
        book = find_book(book_id)
        key = str(book_id)
        return render(
            request, "book.html", book=book, notes=library.notes(key),
            passages={p.id: p for p in library.passages(key)},
            results=library.search(key, query) if query else [],
            missing=json.loads(book["missing"]), query=query, question=question,
            answer=answer, error=error,
        )

    @app.post("/books/{book_id}/ask")
    def ask(request: Request, book_id: UUID, question: str = Form(min_length=1, max_length=1000)):
        find_book(book_id)
        passages = library.search(str(book_id), question)
        if not passages:
            return show_book(request, book_id, question=question, answer=[])
        try:
            notes = answer_question(passages[:8], question)
        except Exception:
            logging.exception("Could not answer question for book %s", book_id)
            return show_book(request, book_id, question=question, error="La IA no pudo responder. Inténtalo de nuevo.")
        return show_book(request, book_id, question=question, answer=notes)

    @app.get("/books/{book_id}/pdf")
    def pdf(book_id: UUID):
        find_book(book_id)
        return FileResponse(library.pdf(str(book_id)), media_type="application/pdf",
                            headers={"X-Content-Type-Options": "nosniff"})

    @app.post("/books/{book_id}/retry")
    def retry(book_id: UUID):
        find_book(book_id)
        library.retry(str(book_id))
        return RedirectResponse(f"/books/{book_id}", status_code=303)

    return app
