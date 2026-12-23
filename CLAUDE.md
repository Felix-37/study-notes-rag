# CLAUDE.md

Guidance for coding agents working in this repository.

## Commands

```bash
pip install --require-hashes -r requirements-dev.txt
alembic upgrade head
python -m app.cli create-user ana
uvicorn app.main:app --reload

ruff check . && ruff format --check .
pytest
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/scratch pytest   # wipes that database
python -m eval.run   # real provider, spends quota; never run it in CI
```

Dependencies are edited in `requirements*.in` and locked with
`uv pip compile --universal --python-version 3.12 --generate-hashes requirements.in -o requirements.txt`
(and the same for `requirements-dev.in`).

## Layout

- `app/api/`: routers. No sign-up route; accounts come from `app/cli.py`.
- `app/services/text_extraction.py`: file bytes to page-aware chunks. PDFs go through `pdf_worker.py`.
- `app/services/llm.py`: the only module that talks to a provider (Gemini or Ollama).
- `app/services/accounts.py`: the lock shared by uploads and account deletion.
- `app/services/rag.py`: ingest, search, answer, reindex.
- `eval/`: made-up notes, questions and the script that measures the pipeline.

## Intentional decisions

- Endpoints that reach `llm.py` are sync `def`. They block on HTTP and PDF parsing, so FastAPI has to run them in its threadpool.
- `ProviderError` messages hold an operation and a status code only. Never add the response body: providers echo the input, which is someone's notes. `test_provider_failures_are_clean_and_leak_nothing` checks it.
- The Gemini key goes in a header, and httpx's INFO logger is silenced.
- Tokens carry `User.token_id`, not the row id or the username, so resetting a password can revoke them.
- `sqlite_autoincrement` stops SQLite from reusing the ids of deleted rows. Without it, a slow upload could end up in the account of the next user created.
- `rag.py` calls `db.rollback()` before reading a file and before every provider call to release the connection, then checks the account and the limit again under a lock before writing.
- Vectors are normalised little-endian float32 blobs, compared with `math.sumprod` in Python. No vector database at this scale.
- Each chunk stores the model that embedded it. A mismatch gives 409 until `python -m app.cli reindex` runs.
- The question goes after the passages and the model names its language first (`question_language`). Without both, it tends to answer in the language of the notes.
- An answer without at least one valid citation is returned as `not_found`.
- PDFs are parsed in a separate process (`pdf_worker.py`) with a time limit, and a memory limit on Linux, because a few KB can expand into gigabytes. It gets only `SYSTEMROOT` and `LD_LIBRARY_PATH`, which Python may need to start, so no keys. Inside it, `sys.exit` is used instead of an exception because pypdf swallows exceptions raised in forms.
- `hide_parameters=True` on the engine keeps note text out of database errors.
- The 422 handler in `app/main.py` drops FastAPI's `input` field, which can hold a password.
- `alembic/env.py` reads the URL from `settings`, so `%` in a password is not treated as interpolation.

## Tests

- No test may reach the network: `isolated_settings` in `tests/conftest.py` replaces `httpx.post`.
- The `provider` fixture fakes `llm` with orthogonal vectors, so the expected ranking is exact. `tests/test_llm.py` covers the real request format through `httpx.MockTransport`.
