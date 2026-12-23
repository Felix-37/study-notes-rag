# Study Notes RAG

**English** · [Español](README.es.md) · [Português](README.pt-BR.md) · [简体中文](README.zh-CN.md)

Ask questions about your own study notes and get answers that quote the note and page they came from. If the answer is not in your notes, it says so.

It is a small API that you run on your own computer, with your own Gemini key or with a local model through Ollama. There is no hosted version, no sign-up and no telemetry.

```json
{
  "status": "answered",
  "answer": "You used phenolphthalein [1]. Methyl orange does not work because it changes colour in an acidic medium, before the equivalence point [1].",
  "sources": [
    { "number": 1, "note_id": 1, "title": "Acids and bases", "page": 3, "excerpt": "Titulamos 25 mL de vinagre diluido con hidróxido de sodio..." }
  ]
}
```

The question was in English and the note, a PDF, was in Spanish.

## Quick start

You need Docker and a [Gemini API key](https://aistudio.google.com/apikey). Read [Privacy](#privacy) before you upload anything.

```bash
git clone https://github.com/Felix-37/study-notes-rag.git
cd study-notes-rag
cp .env.example .env      # fill in GEMINI_API_KEY, JWT_SECRET and POSTGRES_PASSWORD
docker compose up --build --detach
docker compose exec api python -m app.cli create-user ana
```

Open <http://localhost:8000/docs>, press **Authorize**, log in, and try `POST /notes` and `POST /query`.

<details>
<summary>Without Docker (Python 3.12 or newer, SQLite)</summary>

```bash
python3 -m venv .venv          # Windows: py -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install --require-hashes -r requirements.txt
cp .env.example .env           # fill in GEMINI_API_KEY
alembic upgrade head
python -m app.cli create-user ana
uvicorn app.main:app
```

</details>

<details>
<summary>With Ollama, so that nothing leaves your computer</summary>

```bash
ollama pull embeddinggemma
ollama pull qwen3.5:4b
```

Set `LLM_PROVIDER=ollama` in `.env` and start as above. This path is experimental: it is tested against simulated responses, and I have not run it with a real model yet. If Ollama runs on Linux and the API in Docker, Ollama also has to listen on the Docker network.

</details>

## How it works

```mermaid
flowchart LR
    A[TXT, MD or PDF] --> B[Split by page<br>and paragraph]
    B --> C[Embed each chunk]
    C --> D[(SQLite or<br>PostgreSQL)]
    Q[Question] --> E[Embed]
    E --> F[Closest 4 chunks<br>of that user]
    D --> F
    F --> G[Model answers<br>with citations]
    G --> H{Any valid<br>citation?}
    H -- yes --> I[Answer and excerpts]
    H -- no --> J[not_found]
```

| Endpoint | What it does |
|---|---|
| `POST /auth/login` | Returns a token, valid for 12 hours |
| `POST /notes` | Uploads a `.txt`, `.md` or `.pdf` file |
| `GET /notes` | Lists your notes |
| `DELETE /notes/{id}` | Deletes a note and its chunks |
| `POST /query` | Answers a question from your notes |
| `POST /auth/delete-account` | Deletes the account and everything in it |

Accounts are managed from the terminal of the server: `python -m app.cli create-user`, `reset-password` and `reindex`. You need the last one after changing the provider or the embedding model.

## Does it work?

I wrote eight notes for fictional courses, from operating systems to chemistry, in English and Spanish, and 30 questions about them. Some questions are in a different language from the note, and eight ask for things the notes do not say. With `gemini-embedding-2` and `gemini-3.5-flash-lite`, on 22 December 2026:

| Measurement | Result |
|---|---|
| The right passage came first in the search | 22 of 22 |
| Correct answer that cites that passage | 22 of 22 |
| Said `not_found` when the notes had no answer | 8 of 8 |

This is a small test that I wrote myself, with only 17 chunks to search, so it shows that the pipeline works and not how it behaves with hundreds of notes. It was also too easy to tell two chunk sizes apart: 800 and 1,200 characters got the same score. Correct answers are checked with a pattern for the key fact. An earlier run got 7 of 8 on the last row: the answer said that the notes did not give the date, but it was not marked `not_found`. I made that instruction clearer, checked it with new questions and measured everything again.

The [questions](eval/questions.json) and [every answer](eval/results.json) are in the repository. To repeat the test with your key, run `python -m eval.run`.

## Design decisions

- **No vector database.** Each user has at most 2,000 chunks, so the search compares all of them in Python. That avoids an extra service, and it would be the first thing to change for a larger collection.
- **Answers need evidence.** The model has to return which passages it used. I discard the numbers that do not exist, and without a valid one the result is `not_found`. The excerpts come from the database, not from the model.
- **No public sign-up.** Whoever runs the server pays for the key, so only they create accounts.
- **Few dependencies.** The provider's REST API is called directly, without an SDK, from one file, [`llm.py`](app/services/llm.py), which is also the only place where notes leave the process.

## Privacy

- **On the server:** the username, a bcrypt hash of the password, and the title, extracted text and vectors of each note. The original file is not kept. Whoever runs the server can read the notes.
- **With Gemini:** Google receives the title and text of every note you upload, each question, and the passages used to answer it. On the free tier Google may use that content to improve its products and people may review it, so [do not send personal or confidential information](https://aistudio.google.com/docs/terms#unpaid-services). Those terms also set a minimum age of 18, and require the paid tier to offer the app to users in the EEA, Switzerland or the United Kingdom.
- **With Ollama:** notes and questions go only to the address in `OLLAMA_BASE_URL`, which is your computer by default.
- **The `/docs` page** loads its scripts from a public CDN, so your browser contacts it. The API itself does not need it.

### Before you put it on a network

Docker publishes the port on `127.0.0.1` only. There is no HTTPS and no limit on login attempts, so do not expose it to the internet as it is. [SECURITY.md](SECURITY.md) lists what is and is not covered.

## Limits

- Scanned PDFs do not work, because there is no OCR. Text files should be UTF-8.
- Up to 5 MB, 100 pages and 200,000 characters per file, and 2,000 chunks per user.
- Gemini's free tier embeds 100 chunks per minute. A longer note waits for the next minute and can take several.
- Each question stands alone: there is no conversation history.
- There is no web interface beyond `/docs`. It is the next thing I would like to add.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Licensed under [MIT](LICENSE).
