import json
import logging
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

from http_client import request, submit_form, upload_pdf
from summary_books.infrastructure.chat_completions_editor import ChatCompletionsEditor
from summary_books.application.use_cases.analyze_next_book import AnalyzeNextBook
from summary_books.application.errors import ProviderError
from summary_books.bootstrap import LocalLibrary
from summary_books.web import create_app


def technical_pdf():
    with pymupdf.open() as document:
        document.new_page().insert_text((72, 72), "Preface")
        document.new_page().insert_text((72, 72), "An idempotency key prevents duplicate charges.")
        document.set_page_labels([{"startpage": 1, "style": "D", "firstpagenum": 128}])
        return document.tobytes()


def completion(transport_request, _):
    messages = json.loads(transport_request.data)["messages"]
    context = json.loads(messages[1]["content"])
    notes = [
        {"title": "Idempotency", "explanation": "Prevents duplicate charges.", "evidence": [p["id"]]}
        for p in context if "idempotency" in p["text"]
    ]
    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"notes": notes})}}]}


class BookFlowTest(unittest.TestCase):
    def test_search_guide_and_answers_link_to_physical_pdf_page(self):
        with tempfile.TemporaryDirectory() as data, patch.dict("os.environ", {
            "SUMMARY_BOOKS_AI_PROVIDER": "openai", "OPENAI_API_KEY": "fixture", "OPENAI_MODEL": "fixture",
        }), patch("summary_books.infrastructure.chat_completions_editor.request_completion", side_effect=completion):
            app = create_app(data)
            uploaded = upload_pdf(app, "technical.pdf", technical_pdf())
            self.assertEqual(uploaded.status, 303)
            location = uploaded.headers["location"]
            library = LocalLibrary.open(data)
            worker = AnalyzeNextBook(
                library.repository, library.reader, ChatCompletionsEditor(), logging.getLogger(__name__),
            )
            self.assertTrue(worker.execute())

            guide = request(app, "GET", location)
            search = request(app, "GET", location + "?q=idempotency")
            answer = submit_form(app, location + "/ask", question="idempotency")
            for response in (guide, search, answer):
                self.assertEqual(response.status, 200)
                self.assertIn("Book p. 128 · PDF p. 2", response.text)
                self.assertIn(location + "/pages/2.pdf", response.text)
            self.assertIn("Prevents duplicate charges.", guide.text)
            self.assertIn("An idempotency key prevents duplicate charges.", search.text)
            self.assertEqual(request(app, "GET", location + "/pdf").headers["content-type"], "application/pdf")
            excerpt = request(app, "GET", location + "/pages/2.pdf")
            self.assertEqual(excerpt.status, 200)
            with pymupdf.open(stream=excerpt.body, filetype="pdf") as document:
                self.assertEqual(len(document), 1)
                self.assertIn("idempotency", document[0].get_text())

    def test_summary_resumes_review_and_exports_the_saved_example(self):
        stages = []

        def summarize(transport_request, provider):
            messages = json.loads(transport_request.data)["messages"]
            instruction = messages[0]["content"]
            if "Audit this study guide" in instruction:
                stages.append("review")
                if stages.count("review") == 1:
                    raise ProviderError("Provider temporarily unavailable.")
                return {"choices": [{"finish_reason": "stop", "message": {"content": '{"notes":[]}'}}]}
            if "Extract the significant worked examples" in instruction:
                stages.append("example")
                context = json.loads(messages[1]["content"])
                evidence = next(p["id"] for p in context["source_passages"] if p["pdf_page"] == 2)
                note = {
                    "title": "Duplicate charge prevention",
                    "explanation": "Reuse the same idempotency key.",
                    "evidence": [evidence],
                    "example": {
                        "scenario": "A payment request is retried.",
                        "steps": "Send the original key again.",
                        "code": "",
                        "result": "The same charge is not created twice.",
                    },
                }
                return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"notes": [note]})}}]}
            if isinstance(context := json.loads(messages[1]["content"]), dict):
                stages.append("draft" if "Write a self-contained" in instruction else "inventory")
                request_data = json.loads(transport_request.data)
                request_data["messages"][1]["content"] = json.dumps(context["source_passages"])
                transport_request.data = json.dumps(request_data).encode()
            return completion(transport_request, provider)

        with tempfile.TemporaryDirectory() as data, patch.dict("os.environ", {
            "SUMMARY_BOOKS_AI_PROVIDER": "openai", "OPENAI_API_KEY": "fixture", "OPENAI_MODEL": "fixture",
        }), patch("summary_books.infrastructure.chat_completions_editor.request_completion", side_effect=summarize):
            app = create_app(data)
            location = upload_pdf(app, "technical.pdf", technical_pdf()).headers["location"]
            local = LocalLibrary.open(data)
            AnalyzeNextBook(local.repository, local.reader, ChatCompletionsEditor(), logging.getLogger(__name__)).execute()

            with self.assertLogs("uvicorn.error", level="WARNING"):
                first = submit_form(app, location + "/overview", language="en")
            self.assertIn("Provider temporarily unavailable.", first.text)
            second = submit_form(create_app(data), location + "/overview", language="en")
            self.assertEqual(second.status, 303)
            self.assertEqual(stages, ["inventory", "example", "draft", "review", "review"])

            download = request(app, "GET", location + "/overview.pdf")
            self.assertEqual(download.status, 200)
            with pymupdf.open(stream=download.body, filetype="pdf") as document:
                content = "".join(page.get_text() for page in document)
                self.assertIn("Duplicate charge prevention", content)
                self.assertIn("PDF p. 2", content)
