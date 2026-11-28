import tempfile
import unittest
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from summary_books.domain import Note
from summary_books.storage import Library
from summary_books.web import create_app
from summary_books.worker import process


def technical_pdf():
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), "Preface")
        document.new_page().insert_text((72, 72), "An idempotency key prevents duplicate charges.")
        document.set_page_labels([{"startpage": 1, "style": "D", "firstpagenum": 128}])
        return document.tobytes()


def notes_for(passages, *_):
    return [
        Note.from_model(
            {"title": "Idempotency", "explanation": "Prevents duplicate charges.", "evidence": [p.id]},
            passages,
        )
        for p in passages
        if "idempotency" in p.text
    ]


class BookFlowTest(unittest.TestCase):
    def test_search_guide_and_answers_link_to_physical_pdf_page(self):
        with tempfile.TemporaryDirectory() as data, patch(
            "summary_books.web.answer_question", side_effect=notes_for
        ), TestClient(create_app(data)) as client:
            uploaded = client.post(
                "/books", files={"file": ("technical.pdf", technical_pdf(), "application/pdf")},
                follow_redirects=False,
            )
            self.assertEqual(uploaded.status_code, 303)
            location = uploaded.headers["location"]
            library = Library(data)
            with patch("summary_books.worker.study_notes", side_effect=notes_for):
                process(library, library.next_book())

            guide = client.get(location)
            search = client.get(location, params={"q": "idempotency"})
            answer = client.post(location + "/ask", data={"question": "idempotency"})
            for response in (guide, search, answer):
                self.assertEqual(response.status_code, 200)
                self.assertIn("Book p. 128 · PDF p. 2", response.text)
                self.assertIn(location + "/pages/2.pdf", response.text)
            self.assertIn("Prevents duplicate charges.", guide.text)
            self.assertIn("An idempotency key prevents duplicate charges.", search.text)
            self.assertEqual(client.get(location + "/pdf").headers["content-type"], "application/pdf")
            excerpt = client.get(location + "/pages/2.pdf")
            self.assertEqual(excerpt.status_code, 200)
            with pymupdf.open(stream=excerpt.content, filetype="pdf") as document:
                self.assertEqual(len(document), 1)
                self.assertIn("idempotency", document[0].get_text())
