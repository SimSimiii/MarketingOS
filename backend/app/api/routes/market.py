"""Market intelligence, per brand.

Everything is scoped to a brand rather than to a campaign, and that is a
product decision rather than a routing one: a market belongs to the business,
outlives any one campaign, and is the reason a second campaign starts from
more than the first one did.
"""

import csv
import io
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.deps import AIProviderDep, PrincipalDep, SessionDep
from app.core.database import engine
from app.market.demand import ContactKind, ProspectStatus, contacts_of
from app.market.proof import ProofStatus
from app.market.store import prospect_contacts, unseen_alerts
from app.marketing.preflight import PROOF_KINDS
from app.models.brand import Brand
from app.models.market import ProofCandidateRow, ProspectRow, Rival
from app.models.product_offer import ProductOffer
from app.repositories.brand_repository import BrandRepository
from app.schemas.market import (
    AudienceDraftRequest,
    AudienceRead,
    AudienceResearchRead,
    AudienceSegmentRead,
    CapabilityProfileRead,
    CapabilityProfileRequest,
    DemandMapRead,
    FirstCampaignAudienceReview,
    FirstCampaignRequest,
    JobStatusRead,
    MapAudienceRequest,
    MarketRead,
    ProofCandidateRead,
    ProofDecision,
    ProspectDecision,
    ProspectRead,
    ProspectSearchRequest,
    RadarEventRead,
    RelevanceDossierRequest,
    RelevanceStatus,
    ResearchAudienceRequest,
    RivalCreate,
    RivalMuteUpdate,
    RivalRead,
    ScanRequest,
    UserAudienceRequest,
    proof_reads,
    prospect_reads,
    radar_reads,
)
from app.services.market_service import (
    MarketError,
    MarketService,
    all_jobs,
    first_campaign_job_for,
    job_for,
)


def _guard_brand(
    session: SessionDep,
    principal: PrincipalDep,
    brand_id: UUID | None = None,
) -> None:
    """Refuse the whole router for a brand the caller cannot see.

    Declared on the router rather than repeated in each of the thirty-odd
    handlers below, and that is the point: everything here reads or writes one
    business's competitors, proof, audiences and prospects, so a new route
    added later is covered by construction instead of by remembering. FastAPI
    fills `brand_id` from the path for the routes that have one; the handful
    that do not (see `read_jobs`) get None and are waved through.
    """
    if brand_id is None:
        return
    if BrandRepository(session, principal).get(brand_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")


router = APIRouter(prefix="/market", tags=["market"], dependencies=[Depends(_guard_brand)])


#: Every route below that launches a job is `async def`, and it has to be.
#:
#: FastAPI runs a *sync* handler in an anyio worker thread, where there is no
#: running event loop - so `asyncio.create_task` inside one raises
#: `RuntimeError: no running event loop` and the job never starts. An `async
#: def` handler runs on the loop itself, which is where the task belongs and
#: which is what `campaigns.start_campaign` has always done.
#:
#: The handlers stay otherwise synchronous: they do a handful of small SQLite
#: reads before handing off, exactly as the campaign start route does, and the
#: work that takes minutes is in the task rather than in the request.


def _brand(session: SessionDep, brand_id: UUID) -> Brand:
    """Load the brand a handler is working on.

    Unscoped on purpose: `_guard_brand` above already refused the request if
    this brand is not the caller's, and repeating the check here would say
    the rule lives in two places when it lives in one.
    """
    brand = BrandRepository(session).get(brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    return brand


def _rival(session: SessionDep, brand_id: UUID, rival_id: UUID) -> Rival:
    row = session.get(Rival, rival_id)
    if row is None or row.brand_id != brand_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Competitor not found")
    return row


def _candidate(session: SessionDep, brand_id: UUID, proof_id: UUID) -> ProofCandidateRow:
    row = session.get(ProofCandidateRow, proof_id)
    if row is None or row.brand_id != brand_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Proof candidate not found")
    return row


def _prospect(session: SessionDep, brand_id: UUID, prospect_id: UUID) -> ProspectRow:
    row = session.get(ProspectRow, prospect_id)
    if row is None or row.brand_id != brand_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prospect not found")
    return row


def _current_prospect_reads(
    service: MarketService, brand_id: UUID, rows: list[ProspectRow]
) -> list[ProspectRead]:
    qualifications = service.current_company_qualifications(brand_id, rows)
    return prospect_reads(rows, qualifications)


@router.get("/jobs", response_model=list[JobStatusRead])
def read_jobs(session: SessionDep, principal: PrincipalDep) -> list[JobStatusRead]:
    """Every market job this process knows about, running ones first.

    Declared before `/{brand_id}/...` because "jobs" would otherwise be read
    as a brand id and fail UUID parsing. Not brand-scoped, and deliberately:
    this is what the live board asks, and the question there is "what is
    happening anywhere", not "what is happening to this business".
    """
    visible = {brand.id for brand in BrandRepository(session, principal).list_all()}
    return [JobStatusRead(**vars(job)) for job in all_jobs() if job.brand_id in visible]


def _first_campaign_audience_name(
    service: MarketService, brand_id: UUID, review: FirstCampaignAudienceReview, data: FirstCampaignRequest,
) -> str:
    demand = service.demand(brand_id)
    if demand is None:
        raise HTTPException(409, "The audience map changed. Review the latest recommendation.")
    if data.custom_audience is None:
        allowed = {choice.name for choice in review.choices}
        found = demand.named(data.selected_audience)
        if found is None or found.name not in allowed:
            raise HTTPException(409, "Choose an audience from the current recommendations.")
        return found.name

    draft = data.custom_audience.as_segment()
    existing = demand.named(draft.name)
    if existing is not None:
        # A previous save may have succeeded before job admission failed.
        # Reuse an identical manual audience without overwriting another one.
        fields = ("organization", "workflow", "need", "signals", "where")
        if existing.added_by != "user" or any(getattr(existing, field) != getattr(draft, field) for field in fields):
            raise HTTPException(409, "That audience name is already in use. Choose another name.")
        draft = existing
        admission = demand.research_admission_for(draft)
    else:
        admission = draft.admission(demand.segments, allow_topic_research=True)
    if not admission.researchable:
        raise HTTPException(422, " ".join(admission.reasons))
    if existing is None:
        try:
            draft, _ = service.add_user_audience(brand_id, draft)
        except MarketError as exc:
            raise HTTPException(409, str(exc)) from exc
    return draft.name


@router.post("/{brand_id}/first-campaign", response_model=JobStatusRead, status_code=202)
async def prepare_first_campaign(
    brand_id: UUID, data: FirstCampaignRequest, session: SessionDep, provider: AIProviderDep,
) -> JobStatusRead:
    brand = _brand(session, brand_id)
    if data.offer_page_url and session.get(ProductOffer, brand_id):
        raise HTTPException(422, "This campaign uses the saved product URL.")
    current = first_campaign_job_for(brand_id, session.get_bind())
    if current and current.kind == "first_campaign" and current.state == "running":
        return JobStatusRead(**vars(current))
    review = current.offer_review if current and current.kind == "first_campaign" else None
    audience_review = current.audience_review if current and current.kind == "first_campaign" else None
    objective = data.objective
    sender_name = data.sender_name.strip()
    offer_focus = ""
    offer_page_url = str(data.offer_page_url) if data.offer_page_url else None
    confirmed_offer = data.confirmed_offer
    selected_audience = ""
    resume_from = None
    review_offer_first = data.review_offer_first
    explore_audiences = data.explore_audiences
    if data.resume_preparation:
        if current is None:
            raise HTTPException(409, "There is no saved preparation to resume. Start with your saved brand sources.")
        if current.campaign_id or review is not None or audience_review is not None:
            return JobStatusRead(**vars(current))
        objective = current.objective
        sender_name = current.sender_name
        offer_focus = current.offer_focus
        selected_audience = current.selected_audience
        explore_audiences = current.explore_audiences
        confirmed_offer = current.approved_offer or None
        review_offer_first = current.review_offer_first
        if "offer_page_url" not in data.model_fields_set:
            offer_page_url = current.offer_page_url
        if current.calls or current.continuation_charged:
            resume_from = confirmed_offer or current.started_at.isoformat()
    elif data.confirmed_audience_review:
        if current is None or audience_review is None or audience_review.fingerprint != data.confirmed_audience_review:
            raise HTTPException(409, "This audience recommendation changed. Open the latest preparation and try again.")
        objective = current.objective
        sender_name = current.sender_name
        offer_focus = current.offer_focus
        offer_page_url = current.offer_page_url
        confirmed_offer = None if data.revisit_offer else current.approved_offer
        review_offer_first = True
        if not data.revisit_offer and not data.explore_audiences:
            selected_audience = _first_campaign_audience_name(MarketService(session), brand_id, audience_review, data)
        if current.calls or current.continuation_charged:
            resume_from = data.confirmed_audience_review
    elif data.confirmed_offer:
        if current is None or review is None or review.fingerprint != data.confirmed_offer:
            raise HTTPException(409, "This offer review changed. Open the latest preparation and try again.")
        objective = current.objective
        sender_name = current.sender_name
        offer_focus = data.offer_focus
        if data.offer_focus == current.offer_focus:
            selected_audience = current.selected_audience
        if "offer_page_url" not in data.model_fields_set:
            offer_page_url = current.offer_page_url
        review_offer_first = True
        if current.calls or current.continuation_charged:
            resume_from = data.confirmed_offer
    elif review is not None or audience_review is not None:
        return JobStatusRead(**vars(current))
    elif current and current.kind == "first_campaign" and current.review_offer_first and not current.campaign_id:
        # A retry after an interrupted preparation should return to offer review
        # and retain the note the sender already submitted.
        review_offer_first = True
        offer_focus = current.offer_focus
        if data.objective == current.objective:
            confirmed_offer = current.approved_offer or None
            selected_audience = current.selected_audience
            sender_name = current.sender_name
            if "offer_page_url" not in data.model_fields_set:
                offer_page_url = current.offer_page_url
            if current.calls or current.continuation_charged:
                resume_from = confirmed_offer or current.started_at.isoformat()
    try:
        job = MarketService(session).launch_first_campaign(
            brand, provider, session.get_bind(), objective=objective,
            offer_page_url=offer_page_url,
            sender_name=sender_name,
            review_offer_first=review_offer_first, confirmed_offer=confirmed_offer,
            offer_focus=offer_focus, resume_from=resume_from,
            selected_audience=selected_audience,
            **({"explore_audiences": True} if explore_audiences else {}),
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.get("/{brand_id}", response_model=MarketRead)
def read_market(brand_id: UUID, session: SessionDep) -> MarketRead:
    """Everything the market page shows, in one request."""
    _brand(session, brand_id)
    service = MarketService(session)
    snapshot = service.snapshot(brand_id)
    note = ""
    if snapshot is None:
        note = (
            "Nothing has been scanned yet. A scan finds who this buyer is really deciding "
            "between, reads their pages, and works out which of your claims are yours alone."
        )
    elif (artifacts := service.artifacts_for(brand_id)) is not None:
        # Whether *we* can name a customer is the one thing on this map that
        # is about us rather than about the field, and it is the thing the
        # user is most likely to have just changed - by approving a
        # testimonial in the tab next to this one. Read from current knowledge
        # rather than from the snapshot, or the banner keeps saying "you name
        # none" to somebody who fixed it a minute ago and has to run a whole
        # scan to be told so.
        snapshot.positioning.we_have_proof = bool(
            artifacts.evidence.of_kind(*PROOF_KINDS)
        )
    demand = service.demand(brand_id)
    return MarketRead.of(
        brand_id=brand_id,
        snapshot=snapshot,
        rivals=service.rivals(brand_id),
        pending_proof=len(service.proof_queue(brand_id, ProofStatus.PENDING)),
        unseen_alerts=unseen_alerts(service.store.radar(brand_id, limit=200)),
        audience_segments=len(demand.segments) if demand else 0,
        prospects=len(service.prospects(brand_id)),
        note=note,
    )


# ---------------------------------------------------------------- competitors


@router.get("/{brand_id}/rivals", response_model=list[RivalRead])
def list_rivals(brand_id: UUID, session: SessionDep) -> list[RivalRead]:
    _brand(session, brand_id)
    return [
        RivalRead.model_validate(rival) for rival in MarketService(session).rivals(brand_id)
    ]


@router.post(
    "/{brand_id}/rivals", response_model=RivalRead, status_code=status.HTTP_201_CREATED
)
def add_rival(brand_id: UUID, data: RivalCreate, session: SessionDep) -> RivalRead:
    """Add a competitor by hand.

    The user's own list is the authority. A scan proposes; this is where
    somebody who knows the market says who is really in it.
    """
    _brand(session, brand_id)
    if not data.name.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A competitor needs a name")
    rival = MarketService(session).add_rival(
        brand_id, name=data.name, url=data.url, kind=data.kind, why=data.why
    )
    return RivalRead.model_validate(rival)


@router.patch("/{brand_id}/rivals/{rival_id}", response_model=RivalRead)
def mute_rival(
    brand_id: UUID, rival_id: UUID, data: RivalMuteUpdate, session: SessionDep
) -> RivalRead:
    """Take a competitor out of the map without forgetting the decision -
    otherwise the next scan proposes it again."""
    rival = _rival(session, brand_id, rival_id)
    return RivalRead.model_validate(MarketService(session).set_muted(rival, data.muted))


@router.delete("/{brand_id}/rivals/{rival_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rival(brand_id: UUID, rival_id: UUID, session: SessionDep) -> None:
    MarketService(session).delete_rival(_rival(session, brand_id, rival_id))


# ----------------------------------------------------------------- scanning


@router.post("/{brand_id}/scan", response_model=JobStatusRead, status_code=status.HTTP_202_ACCEPTED)
async def start_scan(
    brand_id: UUID, data: ScanRequest, session: SessionDep, provider: AIProviderDep
) -> JobStatusRead:
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_scan(
            brand, provider, engine, discover=data.discover, model=data.model
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.post(
    "/{brand_id}/proof/hunt",
    response_model=JobStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_proof_hunt(
    brand_id: UUID, session: SessionDep, provider: AIProviderDep
) -> JobStatusRead:
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_proof_hunt(brand, provider, engine)
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.get("/{brand_id}/job", response_model=JobStatusRead | None)
def read_job(brand_id: UUID, session: SessionDep, kind: str | None = None) -> JobStatusRead | None:
    """Where the running (or last finished) scan or hunt got to.

    Polled rather than streamed: a scan is a handful of calls, and the whole
    SSE apparatus exists for runs that produce a timeline somebody watches.
    """
    _brand(session, brand_id)
    job = first_campaign_job_for(brand_id, session.get_bind()) if kind == "first_campaign" else job_for(brand_id)
    return JobStatusRead(**vars(job)) if job is not None else None



# ----------------------------------------------------------------- audience


@router.get("/{brand_id}/audience", response_model=AudienceRead)
def read_audience(
    brand_id: UUID, session: SessionDep, segment: str | None = None
) -> AudienceRead:
    """The demand map and every organisation found for it, in one request.

    `segment` narrows the prospect list without touching the map, which is
    what the page does when the user clicks into one buyer: the map is the
    context for reading the list, so hiding it would make the numbers beside
    each name mean nothing.
    """
    _brand(session, brand_id)
    service = MarketService(session)
    demand = service.demand(brand_id)
    note = ""
    if demand is None:
        note = (
            "Nobody has mapped this brand's demand yet. Until somebody does, every campaign "
            "is written to the audience this company describes on its own website - which is "
            "the audience it set out to have, not necessarily the one most likely to answer. "
            "Search for the buyers that material could not contain, or describe one yourself "
            "if you already know who they are."
        )
    profile = service.capability_profile(brand_id)
    return AudienceRead(
        brand_id=brand_id,
        map=DemandMapRead.of(demand) if demand is not None else None,
        prospects=_current_prospect_reads(
            service, brand_id, service.prospects(brand_id, segment)
        ),
        research=[
            AudienceResearchRead.of(row)
            for row in service.store.latest_researches(brand_id)
        ],
        relevance=service.relevance_statuses(brand_id),
        capability_profile=(CapabilityProfileRead.of(*profile) if profile else None),
        note=note,
    )


@router.get(
    "/{brand_id}/capability-profile",
    response_model=CapabilityProfileRead,
)
def read_capability_profile(
    brand_id: UUID, session: SessionDep
) -> CapabilityProfileRead:
    _brand(session, brand_id)
    found = MarketService(session).capability_profile(brand_id)
    if found is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            ("No product capability profile exists yet. If Product Knowledge is compiled, "
             "derive the capability profile or run audience mapping; otherwise compile it first."),
        )
    return CapabilityProfileRead.of(*found)


@router.post(
    "/{brand_id}/capability-profile/derive",
    response_model=CapabilityProfileRead,
)
def derive_product_capability_profile(
    brand_id: UUID, session: SessionDep
) -> CapabilityProfileRead:
    _brand(session, brand_id)
    try:
        row, checked = MarketService(session).ensure_capability_profile(brand_id)
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return CapabilityProfileRead.of(row, checked)


@router.post(
    "/{brand_id}/capability-profile",
    response_model=CapabilityProfileRead,
)
def save_product_capability_profile(
    brand_id: UUID, data: CapabilityProfileRequest, session: SessionDep
) -> CapabilityProfileRead:
    _brand(session, brand_id)
    try:
        row = MarketService(session).save_capability_profile(brand_id, data)
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return CapabilityProfileRead.of(row)


@router.post(
    "/{brand_id}/audience/segments",
    response_model=AudienceSegmentRead,
    status_code=status.HTTP_201_CREATED,
)
def add_user_audience(
    brand_id: UUID, data: UserAudienceRequest, session: SessionDep
) -> AudienceSegmentRead:
    """Describe a buyer yourself, without searching for one.

    Spends nothing and needs no compiled knowledge: the person who already
    knows who they sell to should be able to say so and go straight to
    researching them. What comes back is the audience as the map now reads it,
    including its admission receipt for audience research.
    """
    _brand(session, brand_id)
    service = MarketService(session)
    try:
        segment, admission = service.add_user_audience(brand_id, data.as_segment())
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return AudienceSegmentRead.of(segment, admission)


@router.post(
    "/{brand_id}/audience/draft", response_model=JobStatusRead, status_code=status.HTTP_202_ACCEPTED,
)
async def draft_user_audience(
    brand_id: UUID, data: AudienceDraftRequest, session: SessionDep, provider: AIProviderDep,
) -> JobStatusRead:
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_audience_draft(
            brand, provider, engine, description=data.description,
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.patch(
    "/{brand_id}/audience/segments",
    response_model=AudienceSegmentRead,
)
def update_user_audience(
    brand_id: UUID, data: UserAudienceRequest, session: SessionDep
) -> AudienceSegmentRead:
    """Rewrite one audience you added. The name it is known by does not change."""
    _brand(session, brand_id)
    service = MarketService(session)
    try:
        segment, admission = service.update_user_audience(
            brand_id, data.name, data.as_segment()
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return AudienceSegmentRead.of(segment, admission)


@router.delete(
    "/{brand_id}/audience/segments",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_user_audience(brand_id: UUID, name: str, session: SessionDep) -> None:
    """Take one audience you added off the map, leaving its research behind."""
    _brand(session, brand_id)
    try:
        MarketService(session).delete_user_audience(brand_id, name)
    except MarketError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post(
    "/{brand_id}/audience/map",
    response_model=JobStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_audience_map(
    brand_id: UUID,
    data: MapAudienceRequest,
    session: SessionDep,
    provider: AIProviderDep,
) -> JobStatusRead:
    """Work out who would actually buy this.

    Deliberately a market job and not part of the knowledge compile. The
    compiler reads what this company published and is right to stay inside it;
    this reads the open web to find the buyers that material could not contain,
    and folding the two together would mean every recompile re-billed a search
    of the whole market.
    """
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_audience_map(brand, provider, engine, data, model=data.model)
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.post(
    "/{brand_id}/audience/research",
    response_model=JobStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_audience_research(
    brand_id: UUID,
    data: ResearchAudienceRequest,
    session: SessionDep,
    provider: AIProviderDep,
) -> JobStatusRead:
    """Research one current audience only after deterministic admission."""
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_audience_research(
            brand, provider, engine, segment=data.segment, model=data.model
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.get(
    "/{brand_id}/audience/research/latest",
    response_model=AudienceResearchRead,
)
def read_latest_audience_research(
    brand_id: UUID, segment: str, session: SessionDep
) -> AudienceResearchRead:
    _brand(session, brand_id)
    found = MarketService(session).store.latest_research(brand_id, segment)
    if found is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"No persisted audience research exists for '{segment}'.",
        )
    row, _ = found
    return AudienceResearchRead.of(row)


@router.post(
    "/{brand_id}/audience/relevance",
    response_model=JobStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_relevance_dossier(
    brand_id: UUID,
    data: RelevanceDossierRequest,
    session: SessionDep,
    provider: AIProviderDep,
) -> JobStatusRead:
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_relevance_dossier(
            brand, provider, engine, segment=data.segment, model=data.model,
            verify_product_gaps=data.verify_product_gaps,
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.post(
    "/{brand_id}/audience/relevance/rebuild",
    response_model=JobStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def rebuild_relevance_dossier(
    brand_id: UUID,
    data: RelevanceDossierRequest,
    session: SessionDep,
    provider: AIProviderDep,
) -> JobStatusRead:
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_relevance_dossier(
            brand, provider, engine, segment=data.segment, force=True, model=data.model,
            verify_product_gaps=data.verify_product_gaps,
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.get(
    "/{brand_id}/audience/relevance/status",
    response_model=RelevanceStatus,
)
def read_relevance_status(
    brand_id: UUID, segment: str, session: SessionDep
) -> RelevanceStatus:
    _brand(session, brand_id)
    return MarketService(session).relevance_status(brand_id, segment)


@router.get(
    "/{brand_id}/audience/relevance/latest",
    response_model=RelevanceStatus,
)
def read_latest_relevance_dossier(
    brand_id: UUID, segment: str, session: SessionDep
) -> RelevanceStatus:
    _brand(session, brand_id)
    result = MarketService(session).relevance_status(brand_id, segment)
    if result.dossier is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"No persisted relevance dossier exists for '{segment}'.",
        )
    return result


@router.post(
    "/{brand_id}/audience/prospects",
    response_model=JobStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_prospect_search(
    brand_id: UUID,
    data: ProspectSearchRequest,
    session: SessionDep,
    provider: AIProviderDep,
) -> JobStatusRead:
    """Name real organisations that match one mapped segment.

    Every contact detail this produces was read off a page the server fetched
    and checked back against it, so the list is short and it is real - see
    `app.market.demand`. Nothing here writes to anybody; it finds published
    addresses and hands them to the person whose campaign it is.
    """
    brand = _brand(session, brand_id)
    try:
        job = MarketService(session).launch_prospect_search(
            brand,
            provider,
            engine,
            segment=data.segment,
            limit=data.limit,
            with_contacts=data.with_contacts,
        )
    except MarketError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return JobStatusRead(**vars(job))


@router.get("/{brand_id}/prospects", response_model=list[ProspectRead])
def list_prospects(
    brand_id: UUID,
    session: SessionDep,
    segment: str | None = None,
    status_filter: ProspectStatus | None = None,
    limit: int = Query(100, ge=1, le=250), offset: int = Query(0, ge=0),
) -> list[ProspectRead]:
    _brand(session, brand_id)
    wanted = ProspectStatus(status_filter) if status_filter else None
    service = MarketService(session)
    return _current_prospect_reads(
        service, brand_id, service.prospects(brand_id, segment, wanted, limit=limit, offset=offset)
    )


@router.post("/{brand_id}/prospects/{prospect_id}", response_model=ProspectRead)
def decide_prospect(
    brand_id: UUID, prospect_id: UUID, data: ProspectDecision, session: SessionDep
) -> ProspectRead:
    """Keep or dismiss one organisation.

    A dismissal is kept rather than deleted, for the same reason a muted
    competitor is: the next search would only find them again, and a list that
    re-offers a company the user already rejected is a list they stop reading.
    """
    row = _prospect(session, brand_id, prospect_id)
    try:
        wanted = ProspectStatus(data.status)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"'{data.status}' is not a prospect status. Use 'kept' or 'dismissed'.",
        ) from exc
    service = MarketService(session)
    updated = service.decide_prospect(row, wanted)
    return ProspectRead.of(
        updated,
        qualification=service.current_company_qualification(
            brand_id, updated.segment, updated
        ),
    )


@router.delete(
    "/{brand_id}/prospects/{prospect_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_prospect(brand_id: UUID, prospect_id: UUID, session: SessionDep) -> None:
    MarketService(session).delete_prospect(_prospect(session, brand_id, prospect_id))


@router.get("/{brand_id}/prospects.csv")
def export_prospects(
    brand_id: UUID, session: SessionDep, segment: str | None = None
) -> Response:
    """The kept list, as a file.

    Here because a prospect list that cannot leave the product is a demo. The
    people who use this already have somewhere they send mail from, and the
    honest thing is to hand them the rows rather than to build a worse mail
    client to keep them here.

    Only `kept` rows are exported. `new` means nobody has looked at it yet,
    and a file that quietly includes unreviewed rows defeats the entire point
    of the review - the user believes they exported the eleven they checked.
    """
    _brand(session, brand_id)
    service = MarketService(session)
    rows = service.prospects(brand_id, segment, ProspectStatus.KEPT)
    qualifications = service.current_company_qualifications(brand_id, rows)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "name",
            "website",
            "segment",
            "what_they_do",
            "why_them",
            "legacy_fit_estimate",
            "qualification",
            "audience_structure_fit",
            "product_capability_fit",
            "evidence_completeness",
            "reachability",
            "reason_codes",
            "hard_disqualifiers",
            "qualification_evidence",
            "emails",
            "phones",
            "contact_form",
            "source_of_contacts",
            "caveat",
        ]
    )
    for row in rows:
        contacts = prospect_contacts(row)
        qualification = qualifications[row.id]
        writer.writerow(
            [
                row.name,
                row.url,
                row.segment,
                row.what_they_do,
                row.why_them,
                f"{row.fit:.2f}" if qualification is None else "",
                str(qualification.classification) if qualification else "legacy_unqualified",
                str(qualification.audience_structure_fit) if qualification else "",
                str(qualification.product_capability_fit) if qualification else "",
                str(qualification.evidence_completeness) if qualification else "",
                str(qualification.reachability) if qualification else "",
                "; ".join(qualification.reason_codes) if qualification else "",
                (
                    "; ".join(qualification.hard_disqualifiers_triggered)
                    if qualification
                    else ""
                ),
                (
                    "; ".join(
                        f"{item.code}: {item.quote} [{item.source_identifier}]"
                        for item in qualification.evidence
                        if item.quote
                    )
                    if qualification
                    else ""
                ),
                contacts_of(contacts, ContactKind.EMAIL),
                contacts_of(contacts, ContactKind.PHONE),
                contacts_of(contacts, ContactKind.FORM),
                # The page every address was read on travels with it. A
                # contact whose provenance was dropped at the door is one
                # nobody downstream can check, and this list is going to be
                # mailed.
                "; ".join(
                    sorted({contact.source for contact in contacts if contact.source})
                ),
                row.caveat,
            ]
        )

    return Response(
        # utf-8-sig, i.e. with a BOM: Excel opens a plain UTF-8 CSV as the
        # local codepage, and a European prospect list is mostly accented
        # company names.
        content=buffer.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="prospects-{brand_id}.csv"'
        },
    )


@router.get("/{brand_id}/report.md")
def export_report(brand_id: UUID, session: SessionDep) -> Response:
    """The whole analysis as one Markdown document.

    The findings live on four tabs written for somebody inspecting the
    pipeline. Whoever paid for the analysis has to show it to a colleague, and
    a file is how that happens. Stored findings only: nothing is recomputed,
    fetched or sent to a model to produce it.
    """
    from app.market.report import render_report

    brand = _brand(session, brand_id)
    service = MarketService(session)
    researches = []
    for row in service.store.latest_researches(brand_id):
        # `latest_research` withholds research whose audience has changed since.
        found = service.store.latest_research(brand_id, str(row.payload.get("audience_name", "")))
        if found is not None:
            researches.append(found[1])
    content = render_report(
        brand.name, service.artifacts_for(brand_id), service.snapshot(brand_id),
        service.demand(brand_id), researches,
    )
    return Response(
        content=content.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="market-analysis-{brand_id}.md"'},
    )


# -------------------------------------------------------------------- proof


@router.get("/{brand_id}/proof", response_model=list[ProofCandidateRead])
def list_proof(
    brand_id: UUID, session: SessionDep, status_filter: str | None = None
) -> list[ProofCandidateRead]:
    _brand(session, brand_id)
    wanted = ProofStatus(status_filter) if status_filter else None
    return proof_reads(MarketService(session).proof_queue(brand_id, wanted))


@router.post("/{brand_id}/proof/{proof_id}", response_model=ProofCandidateRead)
def decide_proof(
    brand_id: UUID, proof_id: UUID, data: ProofDecision, session: SessionDep
) -> ProofCandidateRead:
    """Approve or reject one found proof.

    Approving it is what turns it into a fact the copy may spend: it enters
    the evidence ledger on the next run, the writer may cite it, and the
    evidence gate licenses the words in it. That is why a human decides and
    not a confidence score.
    """
    row = _candidate(session, brand_id, proof_id)
    return ProofCandidateRead.model_validate(
        MarketService(session).decide_proof(row, data.approved)
    )


# -------------------------------------------------------------------- radar


@router.get("/{brand_id}/radar", response_model=list[RadarEventRead])
def read_radar(brand_id: UUID, session: SessionDep, limit: int = 50) -> list[RadarEventRead]:
    _brand(session, brand_id)
    return radar_reads(MarketService(session).store.radar(brand_id, limit=limit))


@router.post("/{brand_id}/radar/seen", response_model=dict[str, int])
def mark_seen(brand_id: UUID, session: SessionDep) -> dict[str, int]:
    _brand(session, brand_id)
    return {"marked": MarketService(session).mark_radar_seen(brand_id)}
