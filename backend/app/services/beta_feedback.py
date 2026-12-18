"""A beta participant can assess the first delivered email, once."""

import hashlib
import json
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.models.beta_feedback import BetaFeedback
from app.models.beta_invitation import BetaInvitation
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.enums import AssetType, ExecutionStatus
from app.models.generated_asset import GeneratedAsset
from app.schemas.beta_feedback import BetaFeedbackPrompt, BetaFeedbackRead, BetaFeedbackSubmit


class FeedbackUnavailableError(ValueError):
    pass


def email_version(asset: GeneratedAsset) -> str:
    content = json.dumps([asset.title, asset.content, asset.content_html], ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()


def _first_email(session: Session, user_id: UUID) -> GeneratedAsset | None:
    invitation = session.get(BetaInvitation, user_id)
    if invitation is None or invitation.accepted_at is None:
        return None
    delivered_at = func.coalesce(CampaignExecution.completed_at, CampaignExecution.created_at)
    candidates = session.exec(
        select(GeneratedAsset)
        .join(CampaignExecution, GeneratedAsset.campaign_execution_id == CampaignExecution.id)
        .join(Campaign, CampaignExecution.campaign_id == Campaign.id)
        .where(Campaign.owner_id == user_id, CampaignExecution.status == ExecutionStatus.COMPLETED,
               GeneratedAsset.asset_type == AssetType.EMAIL, delivered_at >= invitation.accepted_at)
        .order_by(delivered_at, col(CampaignExecution.id), col(GeneratedAsset.position), col(GeneratedAsset.id))
    )
    return next((asset for asset in candidates if asset.content.strip()
                 and not (asset.asset_metadata or {}).get("sequence_review_pending")), None)


def prompt(session: Session, user_id: UUID, execution_id: UUID) -> BetaFeedbackPrompt | None:
    saved = session.get(BetaFeedback, user_id)
    if saved is not None:
        if saved.execution_id != execution_id or saved.asset_id is None:
            return None
        return BetaFeedbackPrompt(asset_id=saved.asset_id, email_version=saved.email_version,
                                  response=BetaFeedbackRead.model_validate(saved))
    asset = _first_email(session, user_id)
    if asset is None or asset.campaign_execution_id != execution_id:
        return None
    return BetaFeedbackPrompt(asset_id=asset.id, email_version=email_version(asset))


def submit(session: Session, user_id: UUID, execution_id: UUID, data: BetaFeedbackSubmit) -> BetaFeedbackRead:
    saved = session.get(BetaFeedback, user_id)
    if saved is not None:
        if saved.execution_id == execution_id and saved.asset_id == data.asset_id:
            return BetaFeedbackRead.model_validate(saved)
        raise FeedbackUnavailableError("Your first-email feedback has already been saved.")
    first = _first_email(session, user_id)
    if first is None or first.campaign_execution_id != execution_id or first.id != data.asset_id:
        raise FeedbackUnavailableError("Feedback is available on your first delivered email.")
    # Serialize selection against a concurrent accepted adjustment in Postgres.
    asset = session.exec(select(GeneratedAsset).where(GeneratedAsset.id == data.asset_id)
                         .with_for_update().execution_options(populate_existing=True)).first()
    if asset is None or email_version(asset) != data.email_version:
        raise FeedbackUnavailableError("The email changed. Read the selected version before submitting feedback.")
    row = BetaFeedback(user_id=user_id, execution_id=execution_id, asset_id=asset.id,
                       email_version=data.email_version, edited=(asset.asset_metadata or {}).get("edited") is True,
                       usability=data.usability, improvement=data.improvement, paid_interest=data.paid_interest)
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        saved = session.get(BetaFeedback, user_id)
        if saved is not None and saved.execution_id == execution_id and saved.asset_id == data.asset_id:
            return BetaFeedbackRead.model_validate(saved)
        raise FeedbackUnavailableError("Feedback could not be saved. Reopen your email and try again.") from exc
    session.refresh(row)
    return BetaFeedbackRead.model_validate(row)
