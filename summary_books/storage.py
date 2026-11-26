import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from .domain import Passage


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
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
                CREATE TABLE IF NOT EXISTS notes (
                    book TEXT NOT NULL, batch INTEGER NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY (book, batch)
                );
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.root / "library.db", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def pdf(self, book_id):
        return self.root / f"{book_id}.pdf"

    def add(self, book_id, name):
        with self.connection() as db:
            db.execute("INSERT INTO books (id, name) VALUES (?, ?)", (book_id, name))

    def books(self):
        with self.connection() as db:
            return db.execute("SELECT * FROM books ORDER BY rowid DESC").fetchall()

    def book(self, book_id):
        with self.connection() as db:
            return db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()

    def next_book(self):
        with self.connection() as db:
            return db.execute(
                "SELECT * FROM books WHERE state IN ('queued', 'running') ORDER BY rowid LIMIT 1"
            ).fetchone()

    def status(self, book_id, state, error=None):
        with self.connection() as db:
            db.execute("UPDATE books SET state = ?, error = ? WHERE id = ?", (state, error, book_id))

    def retry(self, book_id):
        with self.connection() as db:
            db.execute("UPDATE books SET state = 'queued', error = NULL WHERE id = ? AND state = 'failed'", (book_id,))

    def save_passages(self, book_id, passages, missing, total):
        with self.connection() as db:
            db.execute("DELETE FROM passages WHERE book = ?", (book_id,))
            db.executemany(
                "INSERT INTO passages VALUES (?, ?, ?, ?, ?)",
                ((book_id, p.id, p.page, p.label, p.text) for p in passages),
            )
            db.execute(
                "UPDATE books SET total = ?, missing = ? WHERE id = ?",
                (total, json.dumps(missing), book_id),
            )

    def passages(self, book_id):
        with self.connection() as db:
            rows = db.execute(
                "SELECT id, page, label, text FROM passages WHERE book = ? ORDER BY id", (book_id,)
            ).fetchall()
        return [Passage(*row) for row in rows]

    def search(self, book_id, query):
        terms = re.findall(r"[^\W_]+", query)[:20]
        if not terms:
            return []
        match = " OR ".join(f'"{term}"' for term in terms)
        with self.connection() as db:
            rows = db.execute(
                """SELECT id, page, label, text FROM passages
                   WHERE passages MATCH ? AND book = ? ORDER BY rank LIMIT 12""",
                (match, book_id),
            ).fetchall()
        return [Passage(*row) for row in rows]

    def save_notes(self, book_id, batch, notes):
        with self.connection() as db:
            db.execute(
                "INSERT OR REPLACE INTO notes VALUES (?, ?, ?)",
                (book_id, batch, json.dumps([asdict(note) for note in notes])),
            )
            db.execute(
                "UPDATE books SET next_batch = ? WHERE id = ?", (batch + 1, book_id)
            )

    def notes(self, book_id):
        with self.connection() as db:
            rows = db.execute(
                "SELECT body FROM notes WHERE book = ? ORDER BY batch", (book_id,)
            ).fetchall()
        return [note for row in rows for note in json.loads(row["body"])]
