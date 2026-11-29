import fcntl
import logging
import time

from .infrastructure.chat_completions_editor import ChatCompletionsEditor
from .application.use_cases.analyze_next_book import AnalyzeNextBook
from .bootstrap import LocalLibrary


QUEUE_POLL_INTERVAL_SECONDS = 1


def run():
    local = LocalLibrary.open()
    analyze = AnalyzeNextBook(local.repository, local.reader, ChatCompletionsEditor(), logging.getLogger(__name__))
    with (local.root / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            if not analyze.execute():
                time.sleep(QUEUE_POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    run()
