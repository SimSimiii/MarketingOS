"""Reports sent to the team, separate from private workspace content."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from app.models.support_request import SupportRequest
from app.models.user import User
from app.schemas.support import SupportStatus
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func
from sqlmodel import Session, col, select

from .. import service
from ..auth import CurrentAdminDep
from ..db import get_session
from ..schemas import SupportInboxItem, SupportInboxPage, SupportStatusUpdate

router = APIRouter(prefix="/api/support-requests", tags=["support"])
SessionDep = Annotated[Session, Depends(get_session)]


def inbox_item(row: SupportRequest, user: User) -> SupportInboxItem:
    return SupportInboxItem.model_validate({**row.model_dump(), "email": user.email, "name": user.full_name})


@router.get("", response_model=SupportInboxPage)
def inbox(session: SessionDep, _: CurrentAdminDep, status: SupportStatus | None = None,
          limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)) -> SupportInboxPage:
    statement = select(SupportRequest, User).join(User, SupportRequest.user_id == User.id)
    count = select(func.count()).select_from(SupportRequest)
    if status is not None:
        statement = statement.where(SupportRequest.status == status)
        count = count.where(SupportRequest.status == status)
    rows = session.exec(statement.order_by(col(SupportRequest.created_at).desc(), col(SupportRequest.id))
                        .offset(offset).limit(limit))
    return SupportInboxPage(items=[inbox_item(row, user) for row, user in rows], total=session.exec(count).one())


@router.patch("/{request_id}", response_model=SupportInboxItem)
def update_status(request_id: UUID, data: SupportStatusUpdate, request: Request,
                  session: SessionDep, admin: CurrentAdminDep) -> SupportInboxItem:
    row = session.exec(select(SupportRequest).where(SupportRequest.id == request_id).with_for_update()).first()
    if row is None:
        raise HTTPException(404, "No such support request.")
    if row.status != data.status:
        row.status = data.status
        row.resolved_at = datetime.now(UTC) if data.status == "resolved" else None
        session.add(row)
        service.log_action(session, admin, "support.status", target_type="support_request", target_id=row.id,
                           detail={"status": data.status}, ip=service.client_ip(request))
        session.commit()
        session.refresh(row)
    return inbox_item(row, service.get_user_or_404(session, row.user_id))
