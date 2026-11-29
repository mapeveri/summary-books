import io
import json
import unittest
from unittest.mock import patch

from summary_books.infrastructure.chat_completions_editor import ChatCompletionsEditor


class AIProvidersTest(unittest.TestCase):
    def test_routes_credentials_and_model_to_the_selected_provider(self):
        cases = [
            (None, "https://api.openai.com/v1/chat/completions", "openai-key", "openai-model"),
            (
                "gemini",
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                "gemini-key",
                "gemini-model",
            ),
        ]
        for provider, url, key, model in cases:
            with self.subTest(provider=provider):
                env = {
                    "OPENAI_API_KEY": "openai-key", "OPENAI_MODEL": "openai-model",
                    "GEMINI_API_KEY": "gemini-key", "GEMINI_MODEL": "gemini-model",
                }
                if provider:
                    env["SUMMARY_BOOKS_AI_PROVIDER"] = provider
                body = {"choices": [{"finish_reason": "stop", "message": {"content": '{"notes":[]}'}}]}
                with patch.dict("os.environ", env, clear=True):
                    with patch("summary_books.infrastructure.chat_completions_editor.urlopen", return_value=io.BytesIO(json.dumps(body).encode())) as send:
                        self.assertEqual(ChatCompletionsEditor().study_notes([]), [])
                request = send.call_args.args[0]
                self.assertEqual(request.full_url, url)
                self.assertEqual(request.get_header("Authorization"), f"Bearer {key}")
                self.assertEqual(json.loads(request.data)["model"], model)
