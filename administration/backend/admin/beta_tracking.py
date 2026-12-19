"""The pilot funnel, reconstructed from persisted account and campaign receipts."""

from collections import defaultdict
from datetime import UTC, datetime
from math import isfinite
from uuid import UUID

from app.models.background_job import BackgroundJob
from app.models.beta_export import BetaExport
from app.models.beta_feedback import BetaFeedback
from app.models.beta_invitation import BetaInvitation
from app.models.brand import Brand
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.campaign_run_state import CampaignRunState
from app.models.email_revision import EmailRevision
from app.models.enums import AssetType, ExecutionStatus, UserStatus
from app.models.execution_log import ExecutionLog
from app.models.generated_asset import GeneratedAsset
from app.models.user import User
from app.schemas.beta_feedback import BetaFeedbackRead
from sqlalchemy import func
from sqlmodel import Session, col, select

from .schemas import BetaTesterProgress, BetaTrackingRead


def _utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _elapsed(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    seconds = (_utc(end) - _utc(start)).total_seconds()
    return int(seconds) if seconds >= 0 else None


def _run_time(run: CampaignExecution) -> datetime:
    return _utc(run.started_at or run.created_at)


def _delivery_time(run: CampaignExecution, asset_dates: dict[UUID, datetime]) -> datetime:
    return _utc(run.completed_at or asset_dates[run.id])


def _run_state(run: CampaignExecution | None) -> str:
    if run is None:
        return "not_started"
    if run.status in {ExecutionStatus.RUNNING, ExecutionStatus.PENDING}:
        return "writing"
    if run.resume_message:
        return "paused"
    if run.status == ExecutionStatus.COMPLETED:
        return "review_required"
    return "interrupted"


def _preparation(jobs: list[BackgroundJob], has_brand: bool, has_campaign: bool) -> tuple[str, list[str]]:
    if not jobs:
        return ("brief_created" if has_campaign else "website_added" if has_brand else "not_started"), []
    if any((job.status or {}).get("campaign_id") for job in jobs):
        return "brief_ready", []
    latest = jobs[-1]
    status = latest.status or {}
    if status.get("state") == "failed":
        return "interrupted", []
    if status.get("offer_review"):
        return "offer_review", []
    if status.get("audience_review"):
        return "audience_review", []
    if status.get("state") == "running":
        steps = [key for key, state in (status.get("preparation_steps") or {}).items() if state == "running"]
        return ("running" if latest.active else "last_saved_running"), steps
    return "needs_evidence", []


def _usage(runs: list[CampaignExecution], jobs: list[BackgroundJob], revision_tokens: int,
           unreceipted_runs: set[UUID]) -> tuple[int, float | None, int]:
    """Use recorded receipts. An unpriced call remains visible in token counts."""
    tokens = revision_tokens
    cost = 0.0
    priced = False
    missing = int(revision_tokens > 0)  # revisions store tokens, not provider cost
    for run in runs:
        used = run.total_input_tokens + run.total_output_tokens
        tokens += used
        if run.estimated_cost_usd > 0:
            priced = True
            cost += run.estimated_cost_usd
        if (used and not run.estimated_cost_usd) or run.id in unreceipted_runs:
            missing += 1
    for job in jobs:
        receipt = job.status or {}
        # A Lambda's durable budget can be ahead of its display checkpoint.
        checkpoint_tokens = int(receipt.get("input_tokens") or 0) + int(receipt.get("output_tokens") or 0)
        used = max(job.model_tokens, checkpoint_tokens)
        tokens += used
        estimate = receipt.get("cost_usd")
        if isinstance(estimate, (int, float)) and isfinite(estimate) and estimate > 0:
            priced = True
            cost += estimate
        if ((used and not (isinstance(estimate, (int, float)) and isfinite(estimate) and estimate > 0))
                or used > checkpoint_tokens or job.model_calls > (receipt.get("calls") or 0)):
            missing += 1
    return tokens, round(cost, 6) if priced else None, missing


def tracking(session: Session) -> BetaTrackingRead:
    now = datetime.now(UTC)
    cohort = session.exec(select(User, BetaInvitation, BetaFeedback)
                          .join(BetaInvitation, BetaInvitation.user_id == User.id)
                          .outerjoin(BetaFeedback, BetaFeedback.user_id == User.id)
                          .order_by(col(BetaInvitation.created_at).desc(), col(User.id))).all()
    ids = [user.id for user, _, _ in cohort]
    if not ids:
        return BetaTrackingRead(updated_at=now, testers=[])

    brands = {owner: _utc(created) for owner, created in session.exec(select(Brand.owner_id, func.min(col(Brand.created_at)))
              .where(col(Brand.owner_id).in_(ids)).group_by(col(Brand.owner_id))) if created is not None}
    campaigns = defaultdict(list)
    email_campaigns = set()
    for owner, campaign_id, created, channel in session.exec(select(Campaign.owner_id, Campaign.id, Campaign.created_at, Campaign.channel)
                                                              .where(col(Campaign.owner_id).in_(ids))):
        if channel is None:
            campaigns[owner].append((campaign_id, _utc(created)))
            email_campaigns.add(campaign_id)
    runs_by_owner = defaultdict(list)
    for owner, run in session.exec(select(Campaign.owner_id, CampaignExecution)
                                   .join(Campaign, CampaignExecution.campaign_id == Campaign.id)
                                   .where(col(Campaign.owner_id).in_(ids))):
        runs_by_owner[owner].append(run)
    run_ids = [run.id for runs in runs_by_owner.values() for run in runs]
    finished_calls = dict(session.exec(select(ExecutionLog.campaign_execution_id, func.count())
        .where(col(ExecutionLog.campaign_execution_id).in_(run_ids), ExecutionLog.event_type == "model_call_finished")
        .group_by(col(ExecutionLog.campaign_execution_id))).all())
    unreceipted_runs = {execution_id for execution_id, calls in session.exec(
        select(CampaignRunState.execution_id, CampaignRunState.model_calls)
        .where(col(CampaignRunState.execution_id).in_(run_ids))) if calls > finished_calls.get(execution_id, 0)}
    # No email body, title, source or recommendation is returned to the console.
    asset_dates = {}
    for execution_id, created, pending in session.exec(
        select(GeneratedAsset.campaign_execution_id, GeneratedAsset.created_at,
               col(GeneratedAsset.asset_metadata)["sequence_review_pending"].as_boolean())
        .join(CampaignExecution, GeneratedAsset.campaign_execution_id == CampaignExecution.id)
        .join(Campaign, CampaignExecution.campaign_id == Campaign.id)
        .where(col(Campaign.owner_id).in_(ids), CampaignExecution.status == ExecutionStatus.COMPLETED,
               GeneratedAsset.asset_type == AssetType.EMAIL, func.length(func.trim(col(GeneratedAsset.content))) > 0)
    ):
        if not pending and (execution_id not in asset_dates or _utc(created) < asset_dates[execution_id]):
            asset_dates[execution_id] = _utc(created)
    jobs_by_owner = defaultdict(list)
    for job in session.exec(select(BackgroundJob).where(col(BackgroundJob.owner_id).in_(ids))
                            .order_by(col(BackgroundJob.created_at), col(BackgroundJob.id))):
        jobs_by_owner[job.owner_id].append(job)
    exports_by_owner = defaultdict(list)
    for owner, method, created, pending in session.exec(select(BetaExport.user_id, BetaExport.method, BetaExport.created_at,
                                                               BetaExport.review_pending)
                                               .where(col(BetaExport.user_id).in_(ids)).order_by(col(BetaExport.created_at))):
        exports_by_owner[owner].append((method, _utc(created), pending))
    revision_usage = {owner: (int(tokens or 0), last) for owner, tokens, last in session.exec(
        select(Campaign.owner_id, func.sum(EmailRevision.input_tokens + EmailRevision.output_tokens),
               func.max(func.coalesce(EmailRevision.completed_at, EmailRevision.created_at)))
        .join(CampaignExecution, EmailRevision.campaign_execution_id == CampaignExecution.id)
        .join(Campaign, CampaignExecution.campaign_id == Campaign.id)
        .where(col(Campaign.owner_id).in_(ids)).group_by(col(Campaign.owner_id))
    )}

    testers = []
    for user, invitation, feedback in cohort:
        accepted = _utc(invitation.accepted_at) if invitation.accepted_at else None
        brand_created = brands.get(user.id)
        jobs = jobs_by_owner[user.id]
        prep_jobs = [job for job in jobs if job.action == "launch_first_campaign"]
        prep_start = prep_jobs[0].created_at if prep_jobs else None
        prep_finish = next((job.completed_at for job in prep_jobs if job.completed_at and (job.status or {}).get("campaign_id")), None)
        user_campaigns = campaigns[user.id]
        prep_state, steps = _preparation(prep_jobs, brand_created is not None, bool(user_campaigns))
        runs = runs_by_owner[user.id]
        email_runs = sorted((run for run in runs if run.campaign_id in email_campaigns), key=lambda run: (_run_time(run), run.id))
        delivered = sorted((run for run in email_runs if run.id in asset_dates and accepted is not None
                            and _delivery_time(run, asset_dates) >= accepted), key=lambda run: (_delivery_time(run, asset_dates), run.id))
        first = delivered[0] if delivered else None
        first_at = _delivery_time(first, asset_dates) if first else None
        first_state = first.delivery_status if first else _run_state(email_runs[-1] if email_runs else None)
        second_at, second_state = None, "not_started"
        if first and first_at:
            # A restart or revision of the first campaign is still that campaign.
            opportunities = [(created, cid) for cid, created in user_campaigns if cid != first.campaign_id and created >= first_at]
            opportunities += [(_run_time(run), run.campaign_id) for run in email_runs
                              if run.campaign_id != first.campaign_id and _run_time(run) >= first_at]
            if opportunities:
                second_at, second_id = min(opportunities)
                second_delivered = next((run for run in delivered if run.campaign_id == second_id and _delivery_time(run, asset_dates) >= first_at), None)
                second_runs = [run for run in email_runs if run.campaign_id == second_id]
                second_state = second_delivered.delivery_status if second_delivered else _run_state(second_runs[-1]) if second_runs else "brief_created"
        exports = exports_by_owner[user.id]
        downloads = sum(method.startswith("download_") for method, _, _ in exports)
        copies = sum(method.startswith("copy_") for method, _, _ in exports)
        draft_exports = sum(pending is True for _, _, pending in exports)
        unknown_exports = sum(pending is None for _, _, pending in exports)
        first_ready_export = next((created for _, created, pending in exports if pending is False), None)
        rev_tokens, rev_last = revision_usage.get(user.id, (0, None))
        tokens, cost, missing = _usage(runs, jobs, rev_tokens, unreceipted_runs)
        activity = [invitation.created_at, accepted, user.last_login_at, brand_created,
                    feedback.submitted_at if feedback else None, exports[-1][1] if exports else None, rev_last,
                    *[job.completed_at or job.created_at for job in jobs], *[created for _, created in user_campaigns],
                    *[run.completed_at or run.started_at or run.created_at for run in runs]]
        last = max(_utc(value) for value in activity if value is not None)
        access = ("suspended" if user.status == UserStatus.SUSPENDED else "expired" if _utc(invitation.expires_at) <= now
                  else "active" if accepted else "invited")
        testers.append(BetaTesterProgress(
            user_id=user.id, name=user.full_name, email=user.email, access=access,
            invited_at=invitation.created_at, accepted_at=accepted, expires_at=invitation.expires_at,
            last_activity_at=last, brand_created_at=brand_created, preparation_started_at=prep_start,
            preparation_finished_at=prep_finish, preparation_state=prep_state, preparation_active_steps=steps,
            first_email_at=first_at, first_email_state=first_state or "review_required", downloads=downloads, copies=copies,
            first_export_at=exports[0][1] if exports else None, draft_exports=draft_exports,
            unknown_exports=unknown_exports, first_ready_export_at=first_ready_export,
            feedback=BetaFeedbackRead.model_validate(feedback) if feedback else None,
            second_campaign_at=second_at, second_campaign_state=second_state or "review_required",
            activation_seconds=_elapsed(invitation.created_at, accepted), first_email_seconds=_elapsed(accepted, first_at),
            preparation_to_email_seconds=_elapsed(prep_start, first_at), generation_seconds=_elapsed(first.started_at, first.completed_at) if first else None,
            jobs_used=user.runs_used, job_limit=user.monthly_run_quota, recorded_tokens=tokens,
            estimated_model_cost_usd=cost, missing_cost_receipts=missing,
        ))
    return BetaTrackingRead(updated_at=now, testers=testers)
