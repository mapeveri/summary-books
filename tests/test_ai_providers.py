import io
import json
import unittest
from unittest.mock import patch

from summary_books.domain.guide import GuideMaterial, Passage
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


class SummaryPromptTest(unittest.TestCase):
    def test_prompts_teach_chapter_foundations_with_examples(self):
        passage = Passage(1, 1, "1", "An idempotency key prevents duplicate charges.")
        material = GuideMaterial([passage], [(1, "Reliable payments")])
        editor = ChatCompletionsEditor()
        calls = [
            ("study notes", lambda: editor.study_notes([passage])),
            ("answer", lambda: editor.answer_question([passage], "Why use a key?")),
            ("inventory", lambda: editor.build_inventory(material, "Spanish")),
            ("examples", lambda: editor.extract_examples(material, "Spanish")),
            ("guide", lambda: editor.write_guide(material, "Spanish")),
            ("review", lambda: editor.review_guide(material, [], "Spanish")),
            ("revision", lambda: editor.revise_guide(material, [], [], "Spanish")),
            ("example correction", lambda: editor.correct_examples(material, [], "Spanish")),
        ]
        prompts = {}
        for name, call in calls:
            with self.subTest(stage=name):
                with patch.dict("os.environ", {
                    "SUMMARY_BOOKS_AI_PROVIDER": "openai",
                    "OPENAI_API_KEY": "fixture",
                    "OPENAI_MODEL": "fixture",
                }), patch(
                    "summary_books.infrastructure.chat_completions_editor.request_completion",
                    return_value={
                        "choices": [{
                            "finish_reason": "stop",
                            "message": {"content": '{"notes":[]}'},
                        }],
                    },
                ) as send:
                    self.assertEqual(call(), [])
                prompts[name] = json.loads(send.call_args.args[0].data)["messages"][0]["content"]

        # Every stage shares the audience and the source-fidelity boundary:
        # invented examples must be labeled, never attributed to the book.
        for prompt in prompts.values():
            self.assertIn("software engineer studying a technical software book", prompt)
            self.assertIn("only source for what the book claims", prompt)
            self.assertIn("never attribute its invented details to the book", prompt)

        self.assertIn("from its foundation upward", prompts["study notes"])
        self.assertIn("plain-language mental model", prompts["study notes"])
        self.assertIn("concrete example", prompts["study notes"])
        self.assertIn("decision rule", prompts["study notes"])

        self.assertIn("central problem or question", prompts["inventory"])
        self.assertIn("prerequisites and assumptions", prompts["inventory"])
        self.assertIn("how its concepts depend on one another", prompts["inventory"])
        self.assertIn("no concrete example in the passages", prompts["inventory"])

        self.assertIn("actual starting values", prompts["examples"])
        self.assertIn("Illustrative example:", prompts["examples"])
        self.assertIn("not taken from the book", prompts["examples"])
        self.assertIn("realistic software situation", prompts["examples"])
        self.assertIn("what would go wrong without the concept", prompts["examples"])

        self.assertIn("begin with a foundation note", prompts["guide"])
        self.assertIn("concepts in dependency order", prompts["guide"])
        self.assertIn("what to observe", prompts["guide"])
        self.assertIn("synthesis note", prompts["guide"])
        self.assertIn("decision checklist", prompts["guide"])
        self.assertIn("self-check questions", prompts["guide"])

        self.assertIn("materially impair fidelity or learning", prompts["review"])
        self.assertIn("missing chapter foundation", prompts["review"])
        self.assertIn("shallow or generic paraphrase", prompts["review"])
        self.assertIn("example disconnected from the concept", prompts["review"])
        self.assertIn("Do not flag style preferences", prompts["review"])

        self.assertIn("Integrate each correction into the relevant section", prompts["revision"])
        self.assertIn("keep its illustrative label", prompts["example correction"])
