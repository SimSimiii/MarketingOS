import hmac
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.models.campaign_execution import CampaignExecution
from app.models.email_client_review import EmailClientReview
from app.models.enums import AssetType
from app.models.generated_asset import GeneratedAsset
from app.schemas.email_client_review import (
    ClientReviewLink,
    ClientReviewProof,
    ClientReviewRead,
    ClientReviewResponse,
    ClientReviewSnapshot,
    ClientReviewSubmit,
)


class ClientReviewError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _token(review_id: UUID) -> str:
    signature = hmac.new(
        get_settings().jwt_secret.encode(), b"marketingos:client-review:" + review_id.bytes, "sha256",
    ).hexdigest()
    return f"{review_id.hex}.{signature}"


def _source_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname and url.username is None and url.password is None:
            return value
    except ValueError:
        pass
    return ""


def _snapshot(asset: GeneratedAsset, execution: CampaignExecution) -> ClientReviewSnapshot:
    metadata = asset.asset_metadata or {}
    brief = metadata.get("selected_brief") or {}
    live_intelligence = (execution.result or {}).get("intelligence") or {}
    audience = live_intelligence.get("selected_audience") or brief.get("target_audience")
    choice = brief.get("acquisition_argument") or {}
    argument = choice.get("argument")
    proofs = [
        ClientReviewProof(
            quote=item["quote"], source=_source_url(item.get("source")),
            conditions=[term for term in item.get("conditions") or [] if isinstance(term, str)],
        )
        for item in choice.get("proof") or []
        if isinstance(item, dict) and isinstance(item.get("quote"), str) and item["quote"].strip()
    ]
    if not audience or not argument or not proofs:
        raise ClientReviewError(409, "This email needs a recorded audience, buying argument and proof.")
    return ClientReviewSnapshot(
        title=asset.title, content=asset.content, content_html=asset.content_html,
        audience=audience, argument=argument, buyer_reason=choice.get("buyer_reason") or "", proof=proofs,
    )


def _latest(session: Session, asset_id: UUID) -> EmailClientReview | None:
    return session.exec(
        select(EmailClientReview).where(EmailClientReview.asset_id == asset_id)
        .order_by(col(EmailClientReview.active_key).is_(None), col(EmailClientReview.created_at).desc()).limit(1)
    ).first()


def _matches(row: EmailClientReview, asset: GeneratedAsset) -> bool:
    return all(getattr(asset, key) == row.snapshot[key] for key in ("title", "content", "content_html"))


def _response(row: EmailClientReview) -> ClientReviewResponse:
    return ClientReviewResponse(
        decision=row.decision, feedback=row.feedback,
        decided_at=row.decided_at.replace(tzinfo=UTC) if row.decided_at else None,
    )


def _link(row: EmailClientReview, asset: GeneratedAsset) -> ClientReviewLink:
    outdated = not _matches(row, asset)
    return ClientReviewLink(
        **_response(row).model_dump(), token=_token(row.id) if row.active_key and not outdated else None,
        active=row.active_key is not None, outdated=outdated,
    )


def link_status(session: Session, asset: GeneratedAsset) -> ClientReviewLink | None:
    row = _latest(session, asset.id)
    return _link(row, asset) if row else None


def publish(session: Session, asset: GeneratedAsset, execution: CampaignExecution) -> ClientReviewLink:
    if asset.asset_type != AssetType.EMAIL or execution.delivery_status not in ("ready", "ready_with_suggestions"):
        raise ClientReviewError(409, "Only a ready email can be shared for client review.")
    if (asset.asset_metadata or {}).get("sequence_review_pending"):
        raise ClientReviewError(409, "Wait for this email's review to finish before sharing it.")
    snapshot = _snapshot(asset, execution)
    if current := _latest(session, asset.id):
        if current.active_key and _matches(current, asset):
            return _link(current, asset)
        if current.active_key:
            current.active_key = None
            session.flush()
    row = EmailClientReview(asset_id=asset.id, active_key=asset.id, snapshot=snapshot.model_dump())
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ClientReviewError(409, "The review link changed. Refresh its status and try again.") from exc
    return ClientReviewLink(**_response(row).model_dump(), token=_token(row.id), active=True, outdated=False)


def revoke(session: Session, asset: GeneratedAsset) -> None:
    session.exec(
        update(EmailClientReview).where(col(EmailClientReview.active_key) == asset.id).values(active_key=None)
    )


def access(session: Session, token: str) -> EmailClientReview:
    try:
        review_id = UUID(hex=token.partition(".")[0])
        valid = token.isascii() and hmac.compare_digest(token, _token(review_id))
    except ValueError:
        valid = False
    if not valid or (row := session.get(EmailClientReview, review_id)) is None or row.active_key is None:
        raise ClientReviewError(404, "This review link is unavailable.")
    asset = session.get(GeneratedAsset, row.asset_id)
    if asset is None or not _matches(row, asset):
        raise ClientReviewError(410, "This email has changed. Ask the sender for a new review link.")
    return row


def read(row: EmailClientReview) -> ClientReviewRead:
    return ClientReviewRead(**_response(row).model_dump(), email=ClientReviewSnapshot.model_validate(row.snapshot))


def submit(session: Session, row: EmailClientReview, data: ClientReviewSubmit) -> ClientReviewRead:
    # Bind the decision to both the link and the exact email, even if the
    # sender revokes the link or accepts a revision while the client responds.
    unchanged_email = select(GeneratedAsset.id).where(
        GeneratedAsset.id == row.asset_id,
        GeneratedAsset.title == row.snapshot["title"],
        GeneratedAsset.content == row.snapshot["content"],
        GeneratedAsset.content_html == row.snapshot["content_html"],
    ).exists()
    saved = session.exec(
        update(EmailClientReview).where(
            col(EmailClientReview.id) == row.id,
            col(EmailClientReview.active_key).is_not(None),
            col(EmailClientReview.decision).is_(None),
            unchanged_email,
        ).values(decision=data.decision, feedback=data.feedback, decided_at=datetime.now(UTC))
    )
    if saved.rowcount == 1:
        session.commit()
        session.refresh(row)
        return read(row)
    token = _token(row.id)
    session.rollback()
    current = access(session, token)
    if current.decision == data.decision and current.feedback == data.feedback:
        return read(current)
    raise ClientReviewError(409, "A response has already been recorded for this link.")
