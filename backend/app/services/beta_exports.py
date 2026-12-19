"""Record only explicit email export actions by invited pilot accounts."""

from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.beta_export import BetaExport
from app.models.beta_invitation import BetaInvitation
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.enums import AssetType
from app.models.generated_asset import GeneratedAsset
from app.schemas.beta_export import BetaExportCreate


class InvalidExportError(ValueError):
    pass


def record(session: Session, user_id: UUID, execution_id: UUID, data: BetaExportCreate) -> None:
    invitation = session.get(BetaInvitation, user_id)
    if invitation is None or invitation.accepted_at is None:
        return
    execution = session.get(CampaignExecution, execution_id)
    campaign = session.get(Campaign, execution.campaign_id) if execution else None
    if campaign is None or campaign.owner_id != user_id:
        raise InvalidExportError("Email not found.")
    query = select(GeneratedAsset).where(GeneratedAsset.campaign_execution_id == execution_id,
                                         GeneratedAsset.asset_type == AssetType.EMAIL)
    if data.asset_id is not None:
        query = query.where(GeneratedAsset.id == data.asset_id)
    if data.method in {"download_html", "copy_html"}:
        query = query.where(GeneratedAsset.content_html.is_not(None))
    assets = session.exec(query).all()
    if not assets:
        raise InvalidExportError("Email not found.")
    pending = any((asset.asset_metadata or {}).get("sequence_review_pending") for asset in assets)
    if pending and data.method in {"download_html", "copy_html"}:
        raise InvalidExportError("HTML export is available once the email review is complete.")
    # One UUID per successful browser action; a retry must not inflate counts.
    if session.get(BetaExport, data.event_id) is not None:
        return
    session.add(BetaExport(id=data.event_id, user_id=user_id, execution_id=execution_id,
                           asset_id=data.asset_id, method=data.method,
                           review_pending=pending or execution.delivery_status not in {"ready", "ready_with_suggestions"}))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        if session.get(BetaExport, data.event_id) is None:
            raise
