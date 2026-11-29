import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError
from unittest.mock import patch

from summary_books.infrastructure.chat_completions_editor import ChatCompletionsEditor, ProviderError


def unavailable(retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError("https://example.com", 503, "Unavailable", headers, io.BytesIO())


class ProviderAvailabilityTest(unittest.TestCase):
    def setUp(self):
        settings = patch.dict("os.environ", {
            "SUMMARY_BOOKS_AI_PROVIDER": "gemini",
            "GEMINI_API_KEY": "test-key",
            "GEMINI_MODEL": "test-model",
        })
        settings.start()
        self.addCleanup(settings.stop)

    def test_retries_a_temporary_failure_and_reads_the_successful_response(self):
        completion = {"choices": [{"finish_reason": "stop", "message": {"content": '{"notes":[]}'}}]}
        with patch("summary_books.infrastructure.chat_completions_editor.sleep") as wait:
            with patch("summary_books.infrastructure.chat_completions_editor.urlopen", side_effect=[
                unavailable("5"), io.BytesIO(json.dumps(completion).encode())
            ]) as send:
                self.assertEqual(ChatCompletionsEditor().study_notes([]), [])
        wait.assert_called_once_with(5)
        self.assertEqual(send.call_count, 2)

    def test_stops_after_three_retries(self):
        with patch("summary_books.infrastructure.chat_completions_editor.sleep") as wait:
            with patch("summary_books.infrastructure.chat_completions_editor.urlopen", side_effect=[unavailable() for _ in range(4)]) as send:
                with self.assertRaisesRegex(ProviderError, "Gemini is temporarily unavailable"):
                    ChatCompletionsEditor().study_notes([])
        self.assertEqual([call.args[0] for call in wait.call_args_list], [1, 2, 4])
        self.assertEqual(send.call_count, 4)
