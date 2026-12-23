FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

# The code stays owned by root, so the running process cannot modify it.
COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

# A clone made with a strict umask would otherwise be unreadable for appuser.
RUN chmod -R a+rX /app

RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8000

# Migrations run first, so a fresh database is usable on first boot. With exec, uvicorn
# receives the stop signal and shuts down cleanly.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
