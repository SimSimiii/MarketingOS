import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlmodel import Session

from app.api.deps import AIProviderDep, CampaignServiceDep, SessionDep
from app.api.public_output import public_output
from app.auth.dependencies import CurrentUserDep
from app.core.config import get_settings
from app.marketing.revision import MAX_REVISIONS_PER_EMAIL
from app.models.campaign_execution import CampaignExecution
from app.models.enums import LogLevel
from app.models.generated_asset import GeneratedAsset
from app.orchestration.live_broker import CLOSE, broker
from app.schemas.beta_export import BetaExportCreate
from app.schemas.beta_feedback import BetaFeedbackPrompt, BetaFeedbackRead, BetaFeedbackSubmit
from app.schemas.campaign import (
    AgentExecutionRead,
    CampaignExecutionDetail,
    CampaignExecutionRead,
    CampaignResultRead,
    EmailRevisionCreate,
    EmailRevisionHistory,
    EmailRevisionRead,
    GeneratedAssetRead,
    RunningExecutionRead,
)
from app.schemas.email_client_review import ClientReviewLink
from app.schemas.execution_log import ExecutionLogRead, ExecutionTimeline
from app.services import beta_exports, beta_feedback, campaign_delivery, client_review
from app.services import revision_service as revisions
from app.services.campaign_service import (
    CampaignService,
    ExecutionNotCancellableError,
    ExecutionNotResumableError,
)

router = APIRouter(prefix="/executions", tags=["executions"])

#: Keeps idle SSE connections (and any intermediate proxy) from timing out
#: while nothing is happening between agent steps.
_HEARTBEAT_SECONDS = 15

#: What a log read returns by default: the story of the run, without the
#: per-model-call progress chatter the live view uses as a heartbeat.
_NON_DEBUG_LEVELS = [LogLevel.INFO, LogLevel.WARNING, LogLevel.ERROR]


def _assets(service: CampaignService, execution_id: UUID) -> list[GeneratedAssetRead]:
    assets = service.get_generated_assets(execution_id)
    return [
        GeneratedAssetRead.model_validate(asset)
        for asset in sorted(assets, key=lambda a: (a.asset_type, a.position))
    ]


@router.get("/running", response_model=list[RunningExecutionRead])
def list_running_executions(service: CampaignServiceDep) -> list[RunningExecutionRead]:
    """Every campaign run currently in flight. Declared before
    `/{execution_id}/...` so "running" is never read as an execution id."""
    return [
        RunningExecutionRead(
            **CampaignExecutionRead.model_validate(execution).model_dump(),
            campaign_name=campaign.name if campaign else "Unknown campaign",
            campaign_request=campaign.request if campaign else "",
        )
        for execution, campaign in service.list_running_executions()
    ]


@router.get("/{execution_id}/status", response_model=CampaignExecutionDetail)
def get_execution_status(
    execution_id: UUID, service: CampaignServiceDep
) -> CampaignExecutionDetail:
    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    return CampaignExecutionDetail(
        **CampaignExecutionDetail.model_validate(execution).model_dump(
            exclude={"agent_executions", "assets"}
        ),
        agent_executions=[
            AgentExecutionRead.model_validate(a) for a in service.get_agent_executions(execution_id)
        ],
        assets=_assets(service, execution_id),
    )


@router.get("/{execution_id}/result", response_model=CampaignResultRead)
def get_execution_result(execution_id: UUID, service: CampaignServiceDep, session: SessionDep) -> CampaignResultRead:
    from app.orchestration import stepped_runner, workflow_dispatch

    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    assets = _assets(service, execution_id)
    campaign = service.get_campaign(execution.campaign_id)
    can_finish = workflow_dispatch.enabled() and stepped_runner.saved_finalization_available(session, execution, campaign, assets)
    if can_finish:
        previous = service.list_executions(execution.campaign_id)
        can_finish = bool(previous and previous[0].id == execution.id)
    return CampaignResultRead(
        **CampaignResultRead.model_validate(execution).model_dump(
            exclude={"agent_executions", "assets", "result", "commercial_sources", "saved_finalization_available"}
        ),
        agent_executions=[
            AgentExecutionRead.model_validate(a) for a in service.get_agent_executions(execution_id)
        ],
        assets=assets,
        result=public_output(execution.result),
        saved_finalization_available=can_finish,
        commercial_sources=campaign_delivery.commercial_sources(
            session, campaign, execution, assets,
        ),
    )


@router.get("/{execution_id}/beta-feedback", response_model=BetaFeedbackPrompt | None)
def get_beta_feedback(
    execution_id: UUID, service: CampaignServiceDep, session: SessionDep, user: CurrentUserDep,
) -> BetaFeedbackPrompt | None:
    if service.get_execution(execution_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    return beta_feedback.prompt(session, user.id, execution_id)


@router.post("/{execution_id}/beta-feedback", response_model=BetaFeedbackRead)
def submit_beta_feedback(
    execution_id: UUID, data: BetaFeedbackSubmit, service: CampaignServiceDep,
    session: SessionDep, user: CurrentUserDep,
) -> BetaFeedbackRead:
    if service.get_execution(execution_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    try:
        return beta_feedback.submit(session, user.id, execution_id, data)
    except beta_feedback.FeedbackUnavailableError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/{execution_id}/beta-exports", status_code=status.HTTP_204_NO_CONTENT)
def record_beta_export(execution_id: UUID, data: BetaExportCreate, session: SessionDep, user: CurrentUserDep) -> None:
    try:
        beta_exports.record(session, user.id, execution_id, data)
    except beta_exports.InvalidExportError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/{execution_id}/assets", response_model=list[GeneratedAssetRead])
def get_execution_assets(
    execution_id: UUID, service: CampaignServiceDep
) -> list[GeneratedAssetRead]:
    """The deliverables, ready to copy and paste."""
    if service.get_execution(execution_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    return _assets(service, execution_id)


@router.post("/{execution_id}/resume", response_model=CampaignExecutionRead, status_code=status.HTTP_202_ACCEPTED)
async def resume_execution(execution_id: UUID, service: CampaignServiceDep) -> CampaignExecutionRead:
    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    try:
        return CampaignExecutionRead.model_validate(await service.resume_execution(execution))
    except ExecutionNotResumableError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _owned_asset(
    service: CampaignService, session: Session, execution_id: UUID, asset_id: UUID
) -> tuple[CampaignExecution, GeneratedAsset]:
    """Resolve through `get_execution`, the scoped choke point, then make
    sure the asset is one of that run's - an asset id alone is no handle."""
    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    asset = session.get(GeneratedAsset, asset_id)
    if asset is None or asset.campaign_execution_id != execution.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Email not found")
    return execution, asset


@router.get("/{execution_id}/assets/{asset_id}/client-review", response_model=ClientReviewLink | None)
def get_client_review_link(
    execution_id: UUID, asset_id: UUID, service: CampaignServiceDep, session: SessionDep, response: Response,
) -> ClientReviewLink | None:
    _, asset = _owned_asset(service, session, execution_id, asset_id)
    response.headers["Cache-Control"] = "no-store"
    return client_review.link_status(session, asset)


@router.post("/{execution_id}/assets/{asset_id}/client-review", response_model=ClientReviewLink)
def create_client_review_link(
    execution_id: UUID, asset_id: UUID, service: CampaignServiceDep, session: SessionDep, response: Response,
) -> ClientReviewLink:
    execution, asset = _owned_asset(service, session, execution_id, asset_id)
    response.headers["Cache-Control"] = "no-store"
    return client_review.publish(session, asset, execution)


@router.delete("/{execution_id}/assets/{asset_id}/client-review", status_code=204)
def revoke_client_review_link(
    execution_id: UUID, asset_id: UUID, service: CampaignServiceDep, session: SessionDep,
) -> Response:
    _, asset = _owned_asset(service, session, execution_id, asset_id)
    client_review.revoke(session, asset)
    session.commit()
    return Response(status_code=204)


def _history(session: Session, asset: GeneratedAsset) -> EmailRevisionHistory:
    original = revisions.original_of(asset)
    selected = revisions.selected_revision_id(asset)
    available = not get_settings().credit_billing_enabled
    return EmailRevisionHistory(
        asset=GeneratedAssetRead.model_validate(asset),
        original_title=original.get("title") or asset.title,
        original_content=original.get("content") or asset.content,
        selected_revision_id=UUID(selected) if selected else None,
        revisions=[EmailRevisionRead.model_validate(row) for row in revisions.history(session, asset)],
        max_revisions=MAX_REVISIONS_PER_EMAIL,
        available=available,
        reason="" if available else "Model edits are unavailable in credit billing mode.",
    )


def _revision_error(exc: revisions.RevisionError) -> HTTPException:
    return HTTPException(exc.status_code, str(exc))


@router.get("/{execution_id}/assets/{asset_id}/revisions", response_model=EmailRevisionHistory)
def list_email_revisions(
    execution_id: UUID, asset_id: UUID, service: CampaignServiceDep, session: SessionDep
) -> EmailRevisionHistory:
    """Every proposal for one email, with the original it started from."""
    _, asset = _owned_asset(service, session, execution_id, asset_id)
    return _history(session, asset)


@router.post(
    "/{execution_id}/assets/{asset_id}/revisions",
    response_model=EmailRevisionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_email_revision(
    execution_id: UUID, asset_id: UUID, data: EmailRevisionCreate,
    service: CampaignServiceDep, session: SessionDep, provider: AIProviderDep,
) -> EmailRevisionRead:
    """Ask for a change to one finished email. Bounded: one writer pass, and
    one repair only if that pass broke a check. Nothing else in the campaign
    is re-run, and the email is unchanged until a proposal is accepted."""
    execution, asset = _owned_asset(service, session, execution_id, asset_id)
    campaign = service.get_campaign(execution.campaign_id)
    if campaign is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Campaign not found")
    try:
        row = revisions.launch(
            session, campaign, execution, asset, provider,
            data.instruction, data.base_revision_id,
        )
    except revisions.RevisionError as exc:
        raise _revision_error(exc) from exc
    return EmailRevisionRead.model_validate(row)


@router.post(
    "/{execution_id}/assets/{asset_id}/revisions/{revision_id}/accept",
    response_model=EmailRevisionHistory,
)
def accept_email_revision(
    execution_id: UUID, asset_id: UUID, revision_id: UUID,
    service: CampaignServiceDep, session: SessionDep,
) -> EmailRevisionHistory:
    _, asset = _owned_asset(service, session, execution_id, asset_id)
    try:
        asset = revisions.accept(session, asset, revision_id)
    except revisions.RevisionError as exc:
        raise _revision_error(exc) from exc
    return _history(session, asset)


@router.post(
    "/{execution_id}/assets/{asset_id}/revisions/{revision_id}/reject",
    response_model=EmailRevisionHistory,
)
def reject_email_revision(
    execution_id: UUID, asset_id: UUID, revision_id: UUID,
    service: CampaignServiceDep, session: SessionDep,
) -> EmailRevisionHistory:
    _, asset = _owned_asset(service, session, execution_id, asset_id)
    try:
        revisions.reject(session, asset, revision_id)
    except revisions.RevisionError as exc:
        raise _revision_error(exc) from exc
    return _history(session, asset)


@router.post(
    "/{execution_id}/assets/{asset_id}/restore-original", response_model=EmailRevisionHistory
)
def restore_original_email(
    execution_id: UUID, asset_id: UUID, service: CampaignServiceDep, session: SessionDep
) -> EmailRevisionHistory:
    _, asset = _owned_asset(service, session, execution_id, asset_id)
    try:
        return _history(session, revisions.restore_original(session, asset))
    except revisions.RevisionError as exc:
        raise _revision_error(exc) from exc


@router.post("/{execution_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
def cancel_execution(execution_id: UUID, service: CampaignServiceDep) -> dict[str, str]:
    """Ask a running campaign to stop. Cooperative: the call currently in
    flight finishes and everything up to that point is persisted - never a
    half-written execution - but nothing further is bought after that."""
    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    try:
        service.cancel_execution(execution)
    except ExecutionNotCancellableError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return {"status": "cancelling"}


@router.get("/{execution_id}/logs", response_model=list[ExecutionLogRead])
def get_execution_logs(
    execution_id: UUID,
    service: CampaignServiceDep,
    agent_id: str | None = None,
    include_debug: bool = False,
    after_sequence: int | None = None,
    limit: int = 1000,
) -> list[ExecutionLogRead]:
    """This run's log lines, oldest first.

    `agent_id` narrows to one role's lane - that is what the live view's
    per-role panel opens. DEBUG lines (the model-call progress chatter) are
    excluded unless asked for, so the default read is the story of the run
    rather than its instrumentation.
    """
    if service.get_execution(execution_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    logs = service.get_execution_logs(
        execution_id,
        agent_id=agent_id,
        levels=None if include_debug else _NON_DEBUG_LEVELS,
        after_sequence=after_sequence,
        limit=limit,
    )
    return [ExecutionLogRead.model_validate(log) for log in logs]


@router.get("/{execution_id}/timeline", response_model=ExecutionTimeline)
def get_execution_timeline(execution_id: UUID, service: CampaignServiceDep) -> ExecutionTimeline:
    """Everything that was broadcast for this run, replayed from the database.

    This is what makes the live view survive a reload: the page loads the
    timeline, then opens the stream from `last_event_id`, and sees the whole
    run rather than only what happens from now on.
    """
    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")
    events, last_event_id = service.get_execution_timeline(execution_id)
    return ExecutionTimeline(
        execution_id=execution_id,
        events=public_output(events),
        last_event_id=last_event_id,
        is_running=service.is_execution_running(execution_id),
        status=execution.status,
    )


@router.get("/{execution_id}/stream")
async def stream_execution(execution_id: UUID, request: Request, service: CampaignServiceDep):
    """Server-Sent Events feed of a campaign run as it happens: what the system
    learned about the business, the campaign brief, each role taking its turn,
    every model call going out and coming back, what a cold reader thought of
    each draft, emails landing. Closes once the run reaches a terminal state.

    A client that already has some of the run - it reloaded, or its
    connection dropped and the browser reconnected - sends its position as
    `Last-Event-ID` (or `?after_event_id=`, for the page's first connection
    after loading the timeline over HTTP). Everything since is replayed
    before the first new event, so catching up never leaves a hole.

    If the execution is already finished by the time a client connects,
    sends one synthetic `execution_finished` event and closes - so a late
    subscriber doesn't hang forever waiting for events that already fired.
    """
    execution = service.get_execution(execution_id)
    if execution is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Execution not found")

    after_id = _resume_point(request)

    async def event_stream():
        if not service.is_execution_running(execution_id):
            # Owed history first. A run can finish between the page loading its
            # timeline over HTTP and this connection opening - a few hundred
            # milliseconds, and the very end of a run is dense - and the events
            # in that gap are the ones that matter most: the report, the
            # deliverables, the finish line. Closing on a synthetic "finished"
            # without them leaves exactly the hole this endpoint promises never
            # to leave, and nothing on the page says so; the user sees a
            # timeline that stops mid-run under a finished badge, and only a
            # reload fixes it.
            for event in broker.replay(execution_id, after_id):
                yield _sse(event.payload, event_id=event.id)
            yield _sse(
                {
                    "type": "execution_finished",
                    "execution_id": str(execution_id),
                    "status": execution.status.value,
                },
                event_id=broker.last_event_id(execution_id),
            )
            return

        queue = broker.subscribe(execution_id, after_id=after_id)
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=_HEARTBEAT_SECONDS)
                except TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if item is CLOSE:
                    break
                yield _sse(item.payload, event_id=item.id)
        finally:
            broker.unsubscribe(execution_id, queue)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _resume_point(request: Request) -> int | None:
    """Where this client left off, from either the browser's own reconnect
    header or the explicit query parameter the page uses on first connect.
    A malformed value is treated as "no position" - a client that sends
    nonsense gets the live feed, never an error."""
    for raw in (request.headers.get("last-event-id"), request.query_params.get("after_event_id")):
        if raw:
            try:
                return int(raw)
            except ValueError:
                continue
    return None


def _sse(payload: dict, event_id: int | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id else ""
    return f"{prefix}data: {json.dumps(public_output(payload))}\n\n"
