from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.models import User
from app.services.rag import ReindexRequiredError, answer_question

router = APIRouter(prefix="/query", tags=["query"])


class QueryRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class SourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    note_id: int
    title: str
    page: int | None
    excerpt: str


class QueryResponse(BaseModel):
    """`answer` is null unless `status` is "answered"."""

    model_config = ConfigDict(from_attributes=True)

    status: Literal["answered", "not_found", "no_notes"]
    answer: str | None
    sources: list[SourceResponse]


@router.post("", response_model=QueryResponse)
def ask_question(
    payload: QueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return answer_question(db, current_user.id, payload.question)
    except ReindexRequiredError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The embedding model changed. Run 'python -m app.cli reindex' on the server.",
        ) from None
