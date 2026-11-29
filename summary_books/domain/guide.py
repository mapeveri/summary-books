from dataclasses import dataclass, replace


GUIDE_RANGE_MIN_CHARACTERS_AT_CHAPTER_BOUNDARY = 65000
GUIDE_RANGE_MAX_CHARACTERS = 95000


@dataclass(frozen=True)
class Passage:
    id: int
    page: int
    label: str
    text: str

    @property
    def page_title(self):
        if self.label and self.label != str(self.page):
            return f"Book p. {self.label} · PDF p. {self.page}"
        return f"PDF p. {self.page}"


@dataclass(frozen=True)
class WorkedExample:
    scenario: str
    steps: str
    code: str
    result: str

    def __post_init__(self):
        if not all(isinstance(value, str) and value.strip() for value in (
            self.scenario, self.steps, self.result
        )):
            raise ValueError("A worked example needs a scenario, steps, and result.")
        if not isinstance(self.code, str):
            raise ValueError("Example code must be text.")


@dataclass(frozen=True)
class Note:
    title: str
    explanation: str
    evidence: tuple[int, ...]
    review_warning: bool = False
    example: WorkedExample | None = None
    example_id: int | None = None

    @classmethod
    def from_model(cls, item, passages, worked_example=False):
        title = item["title"]
        explanation = item["explanation"]
        evidence = item["evidence"]
        allowed = {passage.id for passage in passages}
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Missing title")
        if not isinstance(explanation, str) or not explanation.strip():
            raise ValueError("Missing explanation")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError("Missing evidence")
        if any(type(reference) is not int or reference not in allowed for reference in evidence):
            raise ValueError("Invalid evidence")
        example = None
        if worked_example:
            fields = item["example"]
            example = WorkedExample(fields["scenario"], fields["steps"], fields["code"], fields["result"])
        example_id = item.get("example_id")
        if example_id is not None and (type(example_id) is not int or example_id < 1):
            raise ValueError("Invalid example ID")
        return cls(title, explanation, tuple(dict.fromkeys(evidence)), example=example, example_id=example_id)


class InvalidExampleCorrection(ValueError):
    pass


@dataclass(frozen=True)
class GuideMaterial:
    sources: list[Passage]
    headings: list[tuple[int, str]]
    inventory: tuple[Note, ...] = ()
    examples: tuple[Note, ...] = ()

    @property
    def pages(self) -> tuple[int, int]:
        return self.sources[0].page, self.sources[-1].page

    def with_inventory(self, inventory: list[Note]) -> "GuideMaterial":
        return replace(self, inventory=tuple(inventory))

    def with_examples(self, examples: list[Note]) -> "GuideMaterial":
        return replace(self, examples=tuple(
            replace(example, example_id=index) for index, example in enumerate(examples, start=1)
        ))

    def example_targets(self, findings: list[Note]) -> set[int]:
        targets = {finding.example_id for finding in findings if finding.example_id is not None}
        if not targets <= {example.example_id for example in self.examples}:
            raise InvalidExampleCorrection("The AI review referenced an unknown worked example. Try again.")
        return targets

    def correct_examples(self, findings: list[Note], corrections: list[Note]) -> "GuideMaterial":
        targets = self.example_targets(findings)
        corrected = {example.example_id: example for example in corrections}
        if len(corrections) != len(targets) or corrected.keys() != targets:
            raise InvalidExampleCorrection("The AI did not return all requested example corrections. Try again.")
        return replace(self, examples=tuple(
            corrected.get(example.example_id, example) for example in self.examples
        ))

    def reviewed_sections(self, draft: list[Note], findings: list[Note]) -> list[Note]:
        reviewed = sorted([*draft, *self.examples], key=lambda note: min(note.evidence))
        return reviewed + [replace(finding, review_warning=True) for finding in findings]


def guide_ranges(passages: list[Passage], chapters: list[tuple[int, str]]):
    chapter_pages = {page for page, _ in chapters}
    current: list[Passage] = []
    length = 0
    for passage in passages:
        at_boundary = current and current[-1].page != passage.page and passage.page in chapter_pages
        if current and (
            (at_boundary and length >= GUIDE_RANGE_MIN_CHARACTERS_AT_CHAPTER_BOUNDARY)
            or length >= GUIDE_RANGE_MAX_CHARACTERS
        ):
            yield _material_for(current, chapters)
            current = []
            length = 0
        current.append(passage)
        length += len(passage.text)
    if current:
        yield _material_for(current, chapters)


def _material_for(sources: list[Passage], chapters: list[tuple[int, str]]) -> GuideMaterial:
    first, last = sources[0].page, sources[-1].page
    active = next((entry for entry in reversed(chapters) if entry[0] <= first), None)
    headings = [entry for entry in chapters if first < entry[0] <= last]
    return GuideMaterial(sources, ([active] if active else []) + headings)
