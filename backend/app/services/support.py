"""Store reports without using a job or passing the message to a model."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.models.support_request import SupportRequest
from app.schemas.support import SupportRequestCreate, SupportRequestRead


def list_requests(session: Session, user_id: UUID) -> list[SupportRequestRead]:
    rows = session.exec(select(SupportRequest).where(SupportRequest.user_id == user_id)
                        .order_by(col(SupportRequest.created_at).desc()).limit(100))
    return [SupportRequestRead.model_validate(row) for row in rows]


def submit(session: Session, user_id: UUID, data: SupportRequestCreate) -> SupportRequestRead:
    row = session.get(SupportRequest, data.id)
    if row is None:
        row = SupportRequest(id=data.id, user_id=user_id, category=data.category, message=data.message)
        session.add(row)
        try:
            session.commit()
            session.refresh(row)
        except IntegrityError:
            session.rollback()
            row = session.get(SupportRequest, data.id)
    if row is None or row.user_id != user_id or row.category != data.category or row.message != data.message:
        raise HTTPException(409, "This request could not be saved with that reference. Please try again.")
    return SupportRequestRead.model_validate(row)
