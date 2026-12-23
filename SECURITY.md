# Security

## Reporting a problem

Please use **Security > Report a vulnerability** on GitHub, which opens a private report. Do not open a public issue, and do not attach real notes, keys or tokens. I maintain this in my free time and cannot promise a response time.

Only the latest version of `main` gets fixes.

## What the project protects against

- One user reading, deleting or querying another user's notes.
- A stranger creating an account and spending your API quota.
- Uploads built to exhaust memory or CPU. Body size, pages, characters and stored chunks are limited, and PDFs are read in a separate process that is stopped after 10 seconds. On Linux and in Docker that process is also limited to 1 GB of memory.
- Keys, passwords and note text ending up in logs or error messages.
- Text inside a note acting as instructions for the model. Notes are sent as quoted data, and the excerpts in an answer come from the database. This lowers the risk but does not remove it: a hostile document can still influence the wording of an answer.

## What it does not protect against

- **The person who runs the server.** They can read every note in the database. Notes are not encrypted at rest.
- **The internet.** There is no HTTPS and no limit on login attempts. It is meant to run on your own computer or behind something that adds both.
- **The AI provider.** With Gemini, notes and questions leave your computer. See "Privacy" in the README.
