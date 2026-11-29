import io
import json
import unittest
from email.message import Message
from urllib.error import HTTPError
from unittest.mock import patch

from summary_books.infrastructure.chat_completions_editor import ChatCompletionsEditor, ProviderLimitError


def throttled_response(body, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError(
        "https://api.openai.com/v1/chat/completions",
        429,
        "Too Many Requests",
        headers,
        io.BytesIO(body),
    )


class AnalysisLimitsTest(unittest.TestCase):
    def test_reports_quota_and_rate_limits_separately(self):
        cases = [
            ({"code": "credit_balance_exhausted"}, None, "Add credits"),
            ({"type": "insufficient_quota"}, None, "Check billing"),
            ({"code": "project_spend_limit_exceeded"}, None, "Check billing"),
            ({"code": "rate_limit_exceeded"}, "42", "Wait at least 42 seconds"),
        ]
        for error, retry_after, message in cases:
            with self.subTest(error=error):
                self.assert_reports(throttled_response(json.dumps({"error": error}).encode(), retry_after), message)

    def test_does_not_guess_the_cause_when_response_is_unreadable(self):
        self.assert_reports(throttled_response(b"invalid JSON"), "Check API billing and rate limits")

    def assert_reports(self, response, message):
        with patch.dict("os.environ", SUMMARY_BOOKS_AI_PROVIDER="openai", OPENAI_API_KEY="test-key", OPENAI_MODEL="test-model"):
            with patch("summary_books.infrastructure.chat_completions_editor.urlopen", side_effect=response) as send:
                with self.assertRaisesRegex(ProviderLimitError, message):
                    ChatCompletionsEditor().study_notes([])
        send.assert_called_once()
