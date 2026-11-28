import re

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
