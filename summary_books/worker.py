import fcntl
import logging
import time

from .adapters import ai
from .application.analyze_book import AnalyzeNextBook
from .bootstrap import LocalLibrary


def run():
    local = LocalLibrary.open()
    analyze = AnalyzeNextBook(local.repository, local.documents, ai, logging.getLogger(__name__))
    with (local.root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            if not analyze.execute():
                time.sleep(1)


if __name__ == "__main__":
    run()
