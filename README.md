# Summary Books

A local web app that turns technical PDFs into English study notes with page citations. Search the original passages or ask a question and get a source-backed answer.

## Run locally

Use Python 3.10+ on Linux or macOS. Use an OpenAI model that supports Chat Completions JSON mode. The app sends extracted passages to OpenAI for note generation and answers.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY=your-key
export OPENAI_MODEL=your-model
uvicorn summary_books.web:create_app --factory
```

In a second terminal, activate the same environment, export the same settings, and run:

```sh
python -m summary_books.worker
```

Open <http://127.0.0.1:8000>. The app and worker share the `data/` directory by default. Set `SUMMARY_BOOKS_DATA` to the same directory in both terminals to store it elsewhere. Run one worker per data directory. Failed analyses can be retried from the book page. Completed batches are retained.

## How it works

- PyMuPDF extracts passages from selectable-text PDFs. Each passage stores its physical PDF position and the page label from PDF metadata when available. The viewer uses the physical position.
- The worker visits the complete extracted text in order and creates study notes in batches. Each note must reference passage IDs from its input batch.
- SQLite FTS5 powers passage search and retrieval for question answering. Generated answers reference passages from the retrieved set.
- Scanned pages require OCR, and figures without extractable text require visual analysis. The current version does not perform either. Book page labels depend on the PDF metadata, so a PDF without labels is cited by its physical page position.
- This is a single-user local app. It has no authentication.

See [use cases](docs/use-cases.md) for the current workflows and proposed next work.
