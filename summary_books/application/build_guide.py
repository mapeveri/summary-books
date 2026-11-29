import logging
from collections.abc import Callable
from functools import partial

from ..domain import Note, Passage
from ..domain.guide import GuideMaterial, InvalidExampleCorrection, guide_ranges
from .errors import ProviderError
from .ports import Chapters, GuideRepository, StudyEditor

GuideStep = Callable[[str, Callable[[], list[Note]], bool], list[Note]]


class BuildGuide:
    def __init__(self, editor: StudyEditor, guides: GuideRepository, logger: logging.Logger):
        self.editor = editor
        self.guide_repository = guides
        self.logger = logger

    def execute(
        self, book_id: str, passages: list[Passage], chapters: Chapters,
        language_code: str, language: str,
    ) -> list[Note]:
        completed = self.guide_repository.overview_groups(book_id, language_code)
        sections = []
        for index, material in enumerate(guide_ranges(passages, chapters)):
            if index in completed:
                self.logger.info("Resuming saved summary for PDF pages %s–%s", *material.pages)
                sections.extend(completed[index])
            else:
                sections.extend(self._build_range(book_id, language_code, index, material, language))
        return sections

    def _build_range(
        self, book_id: str, language_code: str, index: int, material: GuideMaterial, language: str,
    ) -> list[Note]:
        key = (book_id, language_code, index)
        progress = self.guide_repository.overview_steps(*key)
        step = partial(self._run_step, key, material.pages, progress)
        reviewed = self._review_range(material, language, step)
        self.guide_repository.save_overview_group(*key, reviewed)
        return reviewed

    def _run_step(
        self, key: tuple[str, str, int], pages: tuple[int, int], progress: dict[str, list[Note]],
        stage: str, run: Callable[[], list[Note]], required: bool,
    ) -> list[Note]:
        if stage in progress:
            return progress[stage]
        self.logger.info("Summary %s for PDF pages %s–%s", stage, *pages)
        notes = run()
        if required and not notes:
            raise ProviderError(f"The AI returned no content during {stage}. Try again.")
        self.guide_repository.save_overview_step(*key, stage, notes)
        return notes

    def _review_range(self, material: GuideMaterial, language: str, step: GuideStep) -> list[Note]:
        editor = self.editor
        inventory = step("inventory", partial(editor.build_inventory, material, language), True)
        material = material.with_inventory(inventory)
        examples = step("worked examples", partial(editor.extract_examples, material, language), False)
        material = material.with_examples(examples)
        draft = step("draft", partial(editor.write_guide, material, language), True)
        findings = step("review", partial(editor.review_guide, material, draft, language), False)
        if findings:
            material, draft = self._revise(material, draft, findings, language, step)
            findings = step("final review", partial(editor.review_guide, material, draft, language), False)
        return material.reviewed_sections(draft, findings)

    def _revise(
        self, material: GuideMaterial, draft: list[Note], findings: list[Note], language: str, step: GuideStep,
    ) -> tuple[GuideMaterial, list[Note]]:
        prose = [finding for finding in findings if finding.example_id is None]
        examples = [finding for finding in findings if finding.example_id is not None]
        if prose:
            draft = step("revision", partial(self.editor.revise_guide, material, draft, prose, language), True)
        if examples:
            try:
                material.example_targets(examples)
                corrections = step(
                    "example corrections", partial(self._example_corrections, material, examples, language), True,
                )
                material = material.correct_examples(examples, corrections)
            except InvalidExampleCorrection as error:
                raise ProviderError(str(error)) from error
        return material, draft

    def _example_corrections(self, material: GuideMaterial, findings: list[Note], language: str) -> list[Note]:
        corrections = self.editor.correct_examples(material, findings, language)
        material.correct_examples(findings, corrections)
        return corrections
