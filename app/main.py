import logging

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import auth, notes, query
from app.core.database import get_db
from app.services.llm import ProviderError

logger = logging.getLogger(__name__)

# The limit applies while the body arrives, before authentication reads anything.
# POST /notes raises it for uploads.
app = FastAPI(title="Study Notes RAG API", version="1.0.0", max_body_size=64 * 1024)

app.include_router(auth.router)
app.include_router(notes.router)
app.include_router(query.router)


@app.exception_handler(RequestValidationError)
async def handle_invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default also returns the rejected input, which can be a password.
    errors = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(ProviderError)
async def handle_provider_error(request: Request, exc: ProviderError) -> JSONResponse:
    logger.error("AI provider: %s", exc)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.public_detail})


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        # Only the type: the message can include the database host and user.
        logger.error("Health check failed: %s", type(exc).__name__)
        return JSONResponse(status_code=503, content={"status": "database unavailable"})
    return {"status": "ok"}
