import logging
from collections.abc import Callable
from functools import partial

from ...domain import AnalysisState, Note, Passage
from ...domain.guide import GuideMaterial, InvalidExampleCorrection, guide_ranges
from ...domain.languages import OVERVIEW_LANGUAGES
from ..book_lookup import require_book
from ..errors import OverviewGenerationFailed, OverviewUnavailable, ProviderError
from ..ports import BookRepository, Chapters, GuideRepository, PdfReader, StudyEditor

GuideStep = Callable[[str, Callable[[], list[Note]], bool], list[Note]]


class GenerateBookOverview:
    def __init__(
        self, books: BookRepository, guides: GuideRepository, reader: PdfReader,
        editor: StudyEditor, logger: logging.Logger,
    ):
        self.book_repository = books
        self.guide_repository = guides
        self.reader = reader
        self.editor = editor
        self.logger = logger

    def execute(self, book_id: str, language_code: str) -> None:
        book = require_book(self.book_repository, book_id)
        if book.state != AnalysisState.READY:
            raise OverviewUnavailable("The overview is available after analysis finishes.")
        language = OVERVIEW_LANGUAGES.get(language_code)
        if language is None:
            raise OverviewUnavailable("Choose a language for the overview.")
        passages = self.book_repository.passages(book_id)
        if not passages:
            raise OverviewUnavailable("There are no cited notes to summarize.")
        overview = self._build(book_id, passages, language_code, language[1])
        self.guide_repository.save_overview(book_id, overview, language_code)

    def _build(self, book_id: str, passages: list[Passage], language_code: str, language: str) -> list[Note]:
        try:
            overview = self._build_sections(
                book_id, passages, self.reader.chapters(book_id), language_code, language,
            )
            if not overview:
                raise ProviderError("The AI did not return a usable guide. Try again.")
            return overview
        except Exception as error:
            message = (
                str(error) if isinstance(error, ProviderError)
                else "The AI could not generate the summary. Check the server log for details."
            )
            self.guide_repository.save_overview_error(book_id, message)
            raise OverviewGenerationFailed(message) from error

    def _build_sections(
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
