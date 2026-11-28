import re
from collections.abc import Iterable
from pathlib import Path

from ..domain import Passage

import pymupdf


def extract_page(path, page):
    with pymupdf.open(path) as source:
        if not 1 <= page <= len(source):
            return None
        with pymupdf.open() as excerpt:
            excerpt.insert_pdf(source, from_page=page - 1, to_page=page - 1, links=False)
            return excerpt.tobytes()


def render_page(path, page):
    with pymupdf.open(path) as source:
        if not 1 <= page <= len(source):
            return None
        pdf_page = source[page - 1]
        scale = 1500 / max(pdf_page.rect.width, pdf_page.rect.height)
        return pdf_page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")


def chapter_headings(path):
    with pymupdf.open(path) as source:
        return sorted({
            page: title
            for level, title, page in source.get_toc()
            if page > 0 and (level == 1 or re.match(r"^\d+[.)]\s", title))
        }.items())


def extract(path):
    passages = []
    missing = []
    with pymupdf.open(path) as document:
        labels_begin = min((rule["startpage"] for rule in document.get_page_labels()), default=len(document))
        for page_number, page in enumerate(document, start=1):
            label = page.get_label() if page_number > labels_begin else ""
            text_blocks = [
                block[4].strip() for block in page.get_text("blocks", sort=True)
                if block[6] == 0 and block[4].strip()
            ]
            if not text_blocks:
                missing.append(page_number)
            for text in text_blocks:
                for start in range(0, len(text), 2400):
                    passages.append(Passage(
                        len(passages) + 1, page_number, label, text[start:start + 2400]
                    ))
    return passages, missing



class LocalPdfDocuments:
    def __init__(self, root: Path):
        self.root = root

    def location(self, book_id: str) -> Path:
        return self.root / f"{book_id}.pdf"

    def save(self, book_id: str, chunks: Iterable[bytes]) -> None:
        path = self.location(book_id)
        temporary = path.with_suffix(".upload")
        try:
            with temporary.open("wb") as output:
                for chunk in chunks:
                    output.write(chunk)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def remove(self, book_id: str) -> None:
        self.location(book_id).unlink(missing_ok=True)

    def extract(self, book_id: str) -> tuple[list[Passage], list[int]]:
        return extract(self.location(book_id))

    def chapters(self, book_id: str) -> list[tuple[int, str]]:
        return chapter_headings(self.location(book_id))

    def page_pdf(self, book_id: str, page: int) -> bytes | None:
        return extract_page(self.location(book_id), page)

    def page_image(self, book_id: str, page: int) -> bytes | None:
        return render_page(self.location(book_id), page)
