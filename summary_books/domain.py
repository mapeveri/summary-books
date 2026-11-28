from dataclasses import dataclass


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
