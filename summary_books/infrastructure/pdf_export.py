from html import escape
from io import BytesIO

import pymupdf


PDF_PAGE_FORMAT = "a4"
PDF_MARGIN_POINTS = 48


def overview_pdf(book_name, notes, passages):
    sections = [f"<h1>{escape(book_name)}</h1>"]
    for note in notes:
        explanation = escape(note.explanation).replace("\n", "<br>")
        pages = dict.fromkeys(passages[reference].page_title for reference in note.evidence)
        references = escape(" · ".join(pages))
        title = escape(note.title)
        if note.review_warning:
            title = f"Needs review · {title}"
        sections.append(f"<h2>{title}</h2><p>{explanation}</p>")
        if example := note.example:
            for field in ("scenario", "steps", "code", "result"):
                content = getattr(example, field)
                if not content:
                    continue
                value = escape(content)
                sections.append(f"<p><strong>{field.title()}</strong></p>")
                sections.append(f"<pre>{value}</pre>" if field == "code" else f"<p>{value}</p>")
        sections.append(f"<p><small>{references}</small></p>")

    story = pymupdf.Story(
        "".join(sections),
        user_css="body { font-family: sans-serif; font-size: 11pt; } h1 { font-size: 18pt; } h2 { font-size: 14pt; } pre { font-size: 9pt; white-space: pre-wrap; }",
    )
    output = BytesIO()
    writer = pymupdf.DocumentWriter(output)
    page = pymupdf.paper_rect(PDF_PAGE_FORMAT)
    content = page + (PDF_MARGIN_POINTS, PDF_MARGIN_POINTS, -PDF_MARGIN_POINTS, -PDF_MARGIN_POINTS)
    try:
        more = True
        while more:
            device = writer.begin_page(page)
            more, _ = story.place(content)
            story.draw(device)
            writer.end_page()
    finally:
        writer.close()
    return output.getvalue()
