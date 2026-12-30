# Summary Books

A local web app that turns technical software PDFs into study notes for a software engineer, with page citations. The detailed summary teaches each chapter from its foundation upward — problem, mental model, mechanisms, examples, trade-offs, and practical decision rules — instead of offering a generic recap. Search the original passages or ask a question and get a source-backed answer.

## Run locally

Use Python 3.10+ on Linux or macOS. The app sends extracted passages to the configured AI provider for note generation and answers. Choose a model that supports Chat Completions JSON mode.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

Configure one provider in the shell before starting either process.

| Provider | `SUMMARY_BOOKS_AI_PROVIDER` | API key variable | Model variable |
| --- | --- | --- | --- |
| OpenAI (default) | `openai` | `OPENAI_API_KEY` | `OPENAI_MODEL` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | `GEMINI_MODEL` |

For Gemini, use a key from [Google AI Studio](https://aistudio.google.com/apikey). For example, in Bash:

```bash
export SUMMARY_BOOKS_AI_PROVIDER=gemini
read -rsp 'Gemini API key: ' GEMINI_API_KEY
export GEMINI_API_KEY
export GEMINI_MODEL=gemini-3.1-flash-lite
```

Start the web server:

```sh
uvicorn summary_books.web:create_app --factory
```

In a second terminal, activate the same environment, export the same settings, and run:

```sh
python -m summary_books.worker
```

Open <http://127.0.0.1:8000>. The app and worker share the `data/` directory by default. Set `SUMMARY_BOOKS_DATA` to the same directory in both terminals to store it elsewhere. Run one worker per data directory. Failed analyses can be retried from the book page. Completed batches are retained when you switch providers.

## How it works

- PyMuPDF extracts passages from selectable-text PDFs. Each passage stores its physical PDF position and the page label from PDF metadata when available. The viewer uses the physical position.
- The worker visits the complete extracted text in order and creates study notes in batches. Each note must reference passage IDs from its input batch.
- The detailed summary first inventories each chapter's foundation, concepts, dependencies, and examples, then writes and reviews a guide organized as chapter foundation, concepts in dependency order, worked examples, and a closing synthesis. Examples taken from the book keep their original scenario, code, and result. When a core concept has no concrete example in the book, the summary may add a small illustrative example; it is labeled as illustrative and cites the passages behind the underlying concept, so invented details are never presented as the book's.
- SQLite FTS5 powers passage search and retrieval for question answering. Generated answers reference passages from the retrieved set.
- Scanned pages require OCR, and figures without extractable text require visual analysis. The current version does not perform either. Book page labels depend on the PDF metadata, so a PDF without labels is cited by its physical page position.
- This is a single-user local app. It has no authentication.

## Architecture

- `summary_books/domain/` owns book analysis transitions, source passages, citations, worked examples, and guide review rules.
- `summary_books/application/` keeps each use case in a separate module under `use_cases/`. Use cases coordinate their own repository, reader, uploader, editor, and writer ports.
- `summary_books/infrastructure/` implements those ports with `SQLiteLibraryRepository`, `LocalPdfReader`, `LocalPdfUploader`, `ChatCompletionsEditor`, and `PyMuPDFGuideWriter`. The FastAPI routes, Jinja templates, and static assets live together in `summary_books/infrastructure/http/`.
- `summary_books/web.py` and `summary_books/worker.py` wire dependencies for the existing entry points.

Run the test suite with `python -m unittest discover -s tests` inside the virtual environment.
