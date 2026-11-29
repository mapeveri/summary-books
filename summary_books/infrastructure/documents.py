import re
from collections.abc import Iterable
from pathlib import Path

from ..application.ports import PdfReader, PdfUploader
from ..domain import Passage

import pymupdf


FIRST_PDF_PAGE = 1
ROOT_BOOKMARK_LEVEL = 1
PAGE_PREVIEW_MAX_PIXELS = 1500
PASSAGE_MAX_CHARACTERS = 2400
TEXT_BLOCK_CONTENT_INDEX = 4
TEXT_BLOCK_TYPE_INDEX = 6
TEXT_BLOCK_TYPE = 0
NUMBERED_CHAPTER = re.compile(r"^\d+[.)]\s")


def _text_blocks(page: pymupdf.Page) -> list[str]:
    texts = []
    for block in page.get_text("blocks", sort=True):
        if block[TEXT_BLOCK_TYPE_INDEX] == TEXT_BLOCK_TYPE:
            text = block[TEXT_BLOCK_CONTENT_INDEX].strip()
            if text:
                texts.append(text)
    return texts


def _page_passages(text_blocks: list[str], page: int, label: str, first_id: int):
    for block in text_blocks:
        for offset in range(0, len(block), PASSAGE_MAX_CHARACTERS):
            yield Passage(first_id, page, label, block[offset:offset + PASSAGE_MAX_CHARACTERS])
            first_id += 1


def _pdf_path(root: Path, book_id: str) -> Path:
    return root / f"{book_id}.pdf"


class LocalPdfUploader(PdfUploader):
    def __init__(self, root: Path):
        self.root = root

    def save(self, book_id: str, chunks: Iterable[bytes]) -> None:
        path = _pdf_path(self.root, book_id)
        temporary = path.with_suffix(".upload")
        try:
            with temporary.open("wb") as output:
                for chunk in chunks:
                    output.write(chunk)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def remove(self, book_id: str) -> None:
        _pdf_path(self.root, book_id).unlink(missing_ok=True)


class LocalPdfReader(PdfReader):
    def __init__(self, root: Path):
        self.root = root

    def location(self, book_id: str) -> Path:
        return _pdf_path(self.root, book_id)

    def extract(self, book_id: str) -> tuple[list[Passage], list[int]]:
        passages: list[Passage] = []
        missing = []
        with pymupdf.open(self.location(book_id)) as document:
            labels_begin = self._label_start(document)
            for page_number, page in enumerate(document, start=FIRST_PDF_PAGE):
                texts = _text_blocks(page)
                if not texts:
                    missing.append(page_number)
                    continue
                label = page.get_label() if page_number > labels_begin else ""
                passages.extend(_page_passages(texts, page_number, label, len(passages) + 1))
        return passages, missing

    @staticmethod
    def _label_start(document: pymupdf.Document) -> int:
        return min((rule["startpage"] for rule in document.get_page_labels()), default=len(document))

    def chapters(self, book_id: str) -> list[tuple[int, str]]:
        with pymupdf.open(self.location(book_id)) as source:
            return sorted({
                page: title
                for level, title, page in source.get_toc()
                if page >= FIRST_PDF_PAGE and (level == ROOT_BOOKMARK_LEVEL or NUMBERED_CHAPTER.match(title))
            }.items())

    def page_pdf(self, book_id: str, page: int) -> bytes | None:
        with pymupdf.open(self.location(book_id)) as source:
            if not FIRST_PDF_PAGE <= page <= len(source):
                return None
            index = page - FIRST_PDF_PAGE
            with pymupdf.open() as excerpt:
                excerpt.insert_pdf(source, from_page=index, to_page=index, links=False)
                return excerpt.tobytes()

    def page_image(self, book_id: str, page: int) -> bytes | None:
        with pymupdf.open(self.location(book_id)) as source:
            if not FIRST_PDF_PAGE <= page <= len(source):
                return None
            pdf_page = source[page - FIRST_PDF_PAGE]
            scale = PAGE_PREVIEW_MAX_PIXELS / max(pdf_page.rect.width, pdf_page.rect.height)
            return pdf_page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
