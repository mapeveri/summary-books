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
            return f"Libro p. {self.label} · PDF p. {self.page}"
        return f"PDF p. {self.page}"


@dataclass(frozen=True)
class Note:
    title: str
    explanation: str
    evidence: tuple[int, ...]

    @classmethod
    def from_model(cls, item, passages):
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
        return cls(title, explanation, tuple(dict.fromkeys(evidence)))
