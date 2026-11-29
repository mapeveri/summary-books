from ...domain import Note
from ..book_lookup import require_book
from ..ports import BookRepository, StudyEditor


MAX_QUESTION_EVIDENCE_PASSAGES = 8


class AskBook:
    def __init__(self, books: BookRepository, ai: StudyEditor):
        self.book_repository = books
        self.ai = ai

    def execute(self, book_id: str, question: str) -> list[Note]:
        require_book(self.book_repository, book_id)
        passages = self.book_repository.search(book_id, question)
        if not passages:
            return []
        return self.ai.answer_question(passages[:MAX_QUESTION_EVIDENCE_PASSAGES], question)
