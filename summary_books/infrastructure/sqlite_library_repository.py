import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from ..application.ports import BookRepository, GuideRepository
from ..domain import Note, Passage, WorkedExample
from ..domain.book import AnalysisState, Book


SQLITE_BUSY_TIMEOUT_SECONDS = 15
SEARCH_MAX_TERMS = 20
SEARCH_RESULT_LIMIT = 12
LEGACY_OVERVIEW_MAX_SECTIONS = 60


class SQLiteLibraryRepository(BookRepository, GuideRepository):
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS books (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'queued', error TEXT,
                    total INTEGER NOT NULL DEFAULT 0, next_batch INTEGER NOT NULL DEFAULT 0,
                    missing TEXT NOT NULL DEFAULT '[]'
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
                    book UNINDEXED, id UNINDEXED, page UNINDEXED, label UNINDEXED, text
                );
                CREATE TABLE IF NOT EXISTS overview_steps (
                    book TEXT NOT NULL, language TEXT NOT NULL, batch INTEGER NOT NULL,
                    stage TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY (book, language, batch, stage)
                );
                CREATE TABLE IF NOT EXISTS overview_groups (
                    book TEXT NOT NULL, language TEXT NOT NULL, batch INTEGER NOT NULL,
                    body TEXT NOT NULL, PRIMARY KEY (book, language, batch)
                );
                CREATE TABLE IF NOT EXISTS overview_errors (
                    book TEXT PRIMARY KEY, message TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS overviews (
                    book TEXT PRIMARY KEY, body TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes (
                    book TEXT NOT NULL, batch INTEGER NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY (book, batch)
                );
            """)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.root / "library.db", timeout=SQLITE_BUSY_TIMEOUT_SECONDS)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def add(self, book: Book) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT INTO books (id, name, state, error, total, next_batch, missing) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    book.id, book.name, book.state.value, book.error,
                    book.total, book.next_batch, json.dumps(book.missing),
                ),
            )

    def books(self) -> list[Book]:
        with self._connection() as db:
            rows = db.execute("SELECT * FROM books ORDER BY rowid DESC").fetchall()
        return [self._decode_book(row) for row in rows]

    def book(self, book_id: str) -> Book | None:
        with self._connection() as db:
            row = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        return self._decode_book(row) if row else None

    def next_book(self) -> Book | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM books WHERE state IN (?, ?) ORDER BY rowid LIMIT 1",
                (AnalysisState.QUEUED.value, AnalysisState.RUNNING.value),
            ).fetchone()
        return self._decode_book(row) if row else None

    @staticmethod
    def _decode_book(row: sqlite3.Row) -> Book:
        return Book(
            id=row["id"],
            name=row["name"],
            state=AnalysisState(row["state"]),
            error=row["error"],
            total=row["total"],
            next_batch=row["next_batch"],
            missing=tuple(json.loads(row["missing"])),
        )

    def save_state(self, book: Book, expected: AnalysisState) -> bool:
        with self._connection() as db:
            cursor = db.execute(
                "UPDATE books SET state = ?, error = ? WHERE id = ? AND state = ?",
                (book.state.value, book.error, book.id, expected.value),
            )
            return cursor.rowcount == 1

    def save_passages(self, book: Book, passages: list[Passage]) -> None:
        with self._connection() as db:
            db.execute("DELETE FROM passages WHERE book = ?", (book.id,))
            db.executemany(
                "INSERT INTO passages VALUES (?, ?, ?, ?, ?)",
                ((book.id, passage.id, passage.page, passage.label, passage.text) for passage in passages),
            )
            db.execute(
                "UPDATE books SET total = ?, missing = ? WHERE id = ?",
                (book.total, json.dumps(book.missing), book.id),
            )

    def passages(self, book_id: str) -> list[Passage]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT id, page, label, text FROM passages WHERE book = ? ORDER BY id", (book_id,)
            ).fetchall()
        return [Passage(*row) for row in rows]

    def search(self, book_id: str, query: str) -> list[Passage]:
        terms = re.findall(r"[^\W_]+", query)[:SEARCH_MAX_TERMS]
        if not terms:
            return []
        match = " OR ".join(f'"{term}"' for term in terms)
        with self._connection() as db:
            rows = db.execute(
                """SELECT id, page, label, text FROM passages
                   WHERE passages MATCH ? AND book = ? ORDER BY rank LIMIT ?""",
                (match, book_id, SEARCH_RESULT_LIMIT),
            ).fetchall()
        return [Passage(*row) for row in rows]

    def save_notes(self, book: Book, notes: list[Note]) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO notes VALUES (?, ?, ?)",
                (book.id, book.next_batch - 1, json.dumps([asdict(note) for note in notes])),
            )
            db.execute(
                "UPDATE books SET next_batch = ? WHERE id = ?", (book.next_batch, book.id)
            )

    def notes(self, book_id: str) -> list[Note]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT body FROM notes WHERE book = ? ORDER BY batch", (book_id,)
            ).fetchall()
        return [note for row in rows for note in self._decode_notes(json.loads(row["body"]))]

    def overview(self, book_id: str) -> list[Note] | None:
        with self._connection() as db:
            row = db.execute("SELECT body FROM overviews WHERE book = ?", (book_id,)).fetchone()
        if row is None:
            return None
        body = json.loads(row["body"])
        if isinstance(body, list):
            return self._decode_notes(body) if len(body) <= LEGACY_OVERVIEW_MAX_SECTIONS else None
        return self._decode_notes(body["sections"])

    def overview_error(self, book_id: str) -> str | None:
        with self._connection() as db:
            row = db.execute(
                "SELECT message FROM overview_errors WHERE book = ?", (book_id,)
            ).fetchone()
        return row["message"] if row else None

    def save_overview_error(self, book_id: str, message: str) -> None:
        with self._connection() as db:
            db.execute("INSERT OR REPLACE INTO overview_errors VALUES (?, ?)", (book_id, message))

    def overview_groups(self, book_id: str, language: str) -> dict[int, list[Note]]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT batch, body FROM overview_groups WHERE book = ? AND language = ?",
                (book_id, language),
            ).fetchall()
        return {
            row["batch"]: self._decode_notes(json.loads(row["body"])) for row in rows
        }

    def overview_steps(self, book_id: str, language: str, batch: int) -> dict[str, list[Note]]:
        with self._connection() as db:
            rows = db.execute(
                "SELECT stage, body FROM overview_steps WHERE book = ? AND language = ? AND batch = ?",
                (book_id, language, batch),
            ).fetchall()
        return {row["stage"]: self._decode_notes(json.loads(row["body"])) for row in rows}

    def save_overview_step(
        self, book_id: str, language: str, batch: int, stage: str, notes: list[Note],
    ) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO overview_steps VALUES (?, ?, ?, ?, ?)",
                (book_id, language, batch, stage, json.dumps([asdict(note) for note in notes])),
            )

    @staticmethod
    def _decode_notes(items) -> list[Note]:
        return [
            Note(
                note["title"], note["explanation"], tuple(note["evidence"]),
                note.get("review_warning", False),
                WorkedExample(**note["example"]) if note.get("example") else None,
                note.get("example_id"),
            )
            for note in items
        ]

    def save_overview_group(self, book_id: str, language: str, batch: int, notes: list[Note]) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO overview_groups VALUES (?, ?, ?, ?)",
                (book_id, language, batch, json.dumps([asdict(note) for note in notes])),
            )
            db.execute(
                "DELETE FROM overview_steps WHERE book = ? AND language = ? AND batch = ?",
                (book_id, language, batch),
            )

    def save_overview(self, book_id: str, notes: list[Note], language: str | None = None) -> None:
        with self._connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO overviews VALUES (?, ?)",
                (book_id, json.dumps({"sections": [asdict(note) for note in notes]})),
            )
            db.execute("DELETE FROM overview_errors WHERE book = ?", (book_id,))
            if language is not None:
                db.execute(
                    "DELETE FROM overview_groups WHERE book = ? AND language = ?", (book_id, language)
                )
