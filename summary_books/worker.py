import fcntl
import logging
import os
import time

import pymupdf

from .analysis import ProviderLimitError, study_notes
from .domain import Passage
from .storage import Library


def extract(path):
    passages = []
    missing = []
    with pymupdf.open(path) as document:
        for page_number, page in enumerate(document, start=1):
            text_blocks = [
                block[4].strip() for block in page.get_text("blocks", sort=True)
                if block[6] == 0 and block[4].strip()
            ]
            if not text_blocks:
                missing.append(page_number)
            for text in text_blocks:
                for start in range(0, len(text), 2400):
                    passages.append(Passage(
                        len(passages) + 1, page_number, page.get_label(), text[start:start + 2400]
                    ))
    return passages, missing


def partition(passages):
    batches = []
    current = []
    length = 0
    for passage in passages:
        if current and length + len(passage.text) > 9000:
            batches.append(current)
            current = []
            length = 0
        current.append(passage)
        length += len(passage.text)
    if current:
        batches.append(current)
    return batches


def process(library, book):
    book_id = book["id"]
    library.status(book_id, "running")
    if book["total"]:
        batches = partition(library.passages(book_id))
    else:
        passages, missing = extract(library.pdf(book_id))
        if not passages:
            raise ValueError("The PDF has no selectable text.")
        batches = partition(passages)
        library.save_passages(book_id, passages, missing, len(batches))
    for index in range(book["next_batch"], len(batches)):
        library.save_notes(book_id, index, study_notes(batches[index]))
    library.status(book_id, "ready")


def run():
    library = Library(os.environ.get("SUMMARY_BOOKS_DATA", "data"))
    with (library.root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            book = library.next_book()
            if book is None:
                time.sleep(1)
                continue
            try:
                process(library, book)
            except ProviderLimitError as error:
                logging.warning("Book %s: %s", book["id"], error)
                library.status(book["id"], "failed", str(error))
            except Exception:
                logging.exception("Could not process book %s", book["id"])
                library.status(
                    book["id"], "failed",
                    "Analysis stopped. Check the PDF and AI settings, then try again.",
                )


if __name__ == "__main__":
    run()
