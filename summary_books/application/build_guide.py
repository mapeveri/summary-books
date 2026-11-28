import logging
from collections.abc import Callable

from ..domain import Note, Passage
from ..domain.guide import GuideMaterial, InvalidExampleCorrection, guide_ranges
from .errors import ProviderError
from .ports import Chapters, Guides, StudyAI


class BuildGuide:
    def __init__(self, editor: StudyAI, guides: Guides, logger: logging.Logger):
        self.editor = editor
        self.guides = guides
        self.logger = logger

    def execute(
        self, book_id: str, passages: list[Passage], chapters: Chapters,
        language_code: str, language: str,
    ) -> list[Note]:
        completed = self.guides.overview_groups(book_id, language_code)
        sections = []
        for index, material in enumerate(guide_ranges(passages, chapters)):
            if index in completed:
                self.logger.info("Resuming saved summary for PDF pages %s–%s", *material.pages)
                sections.extend(completed[index])
                continue
            key = (book_id, language_code, index)
            progress = self.guides.overview_steps(*key)

            def step(stage: str, run: Callable[[], list[Note]], required: bool = False) -> list[Note]:
                if stage in progress:
                    return progress[stage]
                self.logger.info("Summary %s for PDF pages %s–%s", stage, *material.pages)
                notes = run()
                if required and not notes:
                    raise ProviderError(f"The AI returned no content during {stage}. Try again.")
                self.guides.save_overview_step(*key, stage, notes)
                return notes

            reviewed = self.review_range(material, language, step)
            self.guides.save_overview_group(*key, reviewed)
            sections.extend(reviewed)
        return sections

    def review_range(
        self, material: GuideMaterial, language: str,
        step: Callable[[str, Callable[[], list[Note]], bool], list[Note]],
    ) -> list[Note]:
        editor = self.editor
        inventory = step("inventory", lambda: editor.build_inventory(material, language), True)
        material = material.with_inventory(inventory)
        examples = step("worked examples", lambda: editor.extract_examples(material, language), False)
        material = material.with_examples(examples)
        draft = step("draft", lambda: editor.write_guide(material, language), True)
        findings = step("review", lambda: editor.review_guide(material, draft, language), False)

        prose = [finding for finding in findings if finding.example_id is None]
        examples_to_correct = [finding for finding in findings if finding.example_id is not None]
        if prose:
            draft = step("revision", lambda: editor.revise_guide(material, draft, prose, language), True)
        if examples_to_correct:
            try:
                material.example_targets(examples_to_correct)

                def correct_examples():
                    corrections = editor.correct_examples(material, examples_to_correct, language)
                    material.correct_examples(examples_to_correct, corrections)
                    return corrections

                corrections = step("example corrections", correct_examples, True)
                material = material.correct_examples(examples_to_correct, corrections)
            except InvalidExampleCorrection as error:
                raise ProviderError(str(error)) from error
        if findings:
            findings = step("final review", lambda: editor.review_guide(material, draft, language), False)
        return material.reviewed_sections(draft, findings)
