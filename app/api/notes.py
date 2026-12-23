from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile, status
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.models.models import Note, User
from app.services.rag import AccountDeletedError, EmptyNoteError, StorageLimitError, ingest_note
from app.services.text_extraction import (
    FileTooComplexError,
    PdfReaderBusyError,
    PdfReaderError,
    UnreadableFileError,
)

router = APIRouter(prefix="/notes", tags=["notes"])

ALLOWED_EXTENSIONS = (".txt", ".md", ".pdf")
# Room for the multipart boundaries and the title around the file.
UPLOAD_BODY_LIMIT = settings.max_upload_bytes + 64 * 1024

# PostgreSQL text columns cannot store NUL, hence the pattern.
Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]*$"),
]
MAX_ID = 2**31 - 1  # PostgreSQL integer


class NoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str


# Sync def on purpose: ingest_note blocks on PDF parsing and HTTP calls, so FastAPI must
# run it in its threadpool rather than on the event loop.
@router.post(
    "",
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED,
    max_body_size=UPLOAD_BODY_LIMIT,
)
def upload_note(
    title: Annotated[Title, Form()],
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not file.filename or not file.filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Supported file types: {', '.join(ALLOWED_EXTENSIONS)}",
        )
    raw_bytes = file.file.read(settings.max_upload_bytes + 1)
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"File exceeds the {settings.max_upload_bytes} byte limit",
        )

    try:
        return ingest_note(db, current_user.id, title, file.filename, raw_bytes)
    except EmptyNoteError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "No text could be extracted from this file"
        ) from None
    except UnreadableFileError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "This file is damaged or encrypted"
        ) from None
    except FileTooComplexError:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, "This file has too many pages or too much text"
        ) from None
    except PdfReaderBusyError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Too many PDFs are being read. Try again soon."
        ) from None
    except PdfReaderError:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "The PDF reader failed. See the server's log."
        ) from None
    except AccountDeletedError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account was deleted") from None
    except StorageLimitError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Storage limit reached. Delete some notes first."
        ) from None


@router.get("", response_model=list[NoteResponse])
def list_notes(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1_000_000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return (
        db.query(Note)
        .filter(Note.owner_id == current_user.id)
        .order_by(Note.id)
        .limit(limit)
        .offset(offset)
        .all()
    )


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    note_id: Annotated[int, Path(ge=1, le=MAX_ID)],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Filtering by owner means another user's note is indistinguishable from a missing one.
    note = db.query(Note).filter(Note.id == note_id, Note.owner_id == current_user.id).first()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    db.delete(note)
    db.commit()
