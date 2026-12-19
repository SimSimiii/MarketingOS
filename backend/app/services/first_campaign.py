"""Prepare one source-backed acquisition draft with a bounded preparation pass."""

import asyncio
import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import Engine
from sqlmodel import Session

from app.ai.base import AIProvider
from app.ai.roles import validate_overrides
from app.auth.principal import Principal
from app.core.config import get_settings
from app.ingestion.documents import SourceType
from app.ingestion.exceptions import IngestionError
from app.knowledge.artifacts import Grounding, KnowledgeArtifacts
from app.knowledge.ledger import EvidenceKind
from app.knowledge.store import (
    ArtifactScope,
    ArtifactStore,
    fingerprint_documents,
    fingerprint_source_context,
)
from app.market.audience_discovery import product_fingerprint
from app.market.audience_research import AudienceResearch, SourceTier, research_from_map
from app.market.claims import overlap, significant_words
from app.market.demand import AudienceSegment, MapOptions
from app.market.relevance import (
    CampaignReadiness,
    CampaignRecommendation,
    FitVerdict,
    RelevanceDossier,
    RelevanceStatus,
    recommendation_for_request,
)
from app.marketing.intent import CampaignIntent
from app.models.brand import Brand
from app.models.knowledge_document import KnowledgeDocument
from app.models.product_offer import ProductOffer
from app.models.user import User
from app.repositories.campaign_repository import CampaignRepository
from app.runtime.model_session import RoleCall
from app.schemas.campaign import CampaignCreateRequest
from app.schemas.market import (
    FirstCampaignAudienceChoice,
    FirstCampaignAudienceHypothesis,
    FirstCampaignAudienceReview,
    FirstCampaignDiscoveries,
    FirstCampaignOfferEvidence,
    FirstCampaignOfferReview,
)
from app.services.campaign_service import CampaignService
from app.services.knowledge_compilation import CompilationJob, _compile
from app.services.knowledge_service import KnowledgeService
from app.services.market_service import (
    JobStatus,
    MarketError,
    MarketService,
    _require_search,
    _run_audience_map,
    _run_audience_research,
    _run_relevance_dossier,
    _run_scan,
)

logger = logging.getLogger(__name__)
# Cold compilation plus source-backed audience research exceeded eight minutes
# in the homepage audit. Keep a finite pass without forcing a second launch
# before the saved recommendation can be assessed.
_PREPARATION_SECONDS = 900
_DRAFT_READINESS = {CampaignReadiness.GO, CampaignReadiness.GO_NARROW}


def _offer_fingerprint(documents: list[KnowledgeDocument], version: int) -> str:
    return hashlib.sha256(f"{version}:{fingerprint_source_context(documents)}".encode()).hexdigest()


def _offer_review(artifacts: KnowledgeArtifacts, fingerprint: str) -> FirstCampaignOfferReview:
    facts = [
        FirstCampaignOfferEvidence(id=entry.id, quote=entry.verbatim, source=entry.source)
        for entry in artifacts.evidence.entries
        if entry.verbatim.strip() and entry.kind in {
            EvidenceKind.FEATURE, EvidenceKind.INTEGRATION, EvidenceKind.PRICE, EvidenceKind.GUARANTEE,
        } and (entry.context is None or entry.context.source_kind not in {
            "third_party", "vendor_comparison", "customer_statement",
        })
    ]
    return FirstCampaignOfferReview(
        fingerprint=fingerprint,
        description=artifacts.business.what_it_does,
        evidence=facts[:3],
        has_documented_action=any(action.url for action in artifacts.offer.calls_to_action),
    )


def _has_addressed_buyer_problem(
    research: AudienceResearch,
    dossier: RelevanceDossier,
    recommendation: CampaignRecommendation,
    request: str,
) -> bool:
    if not research.problems:
        return False
    buyer_sources = {source.id for source in research.sources if source.tier is SourceTier.BUYER_VOICE}
    grounded = {
        problem.id for problem in research.problems if problem.grounding is Grounding.GROUNDED
        and any(ref.source_id in buyer_sources and ref.quote.strip() for ref in problem.evidence)
    }
    allowed = set(recommendation.allowed_evidence_ids) - set(recommendation.forbidden_evidence_ids)
    scope = dossier.first_email_scope
    if scope and scope.request == request and scope.status == "addressed":
        allowed.intersection_update(scope.evidence_ids)
    return any(
        fit.problem_id in grounded and fit.verdict in {FitVerdict.ADDRESSED, FitVerdict.SOLVED}
        and not fit.blocked_by and fit.evidence_ids and set(fit.evidence_ids) <= allowed
        for fit in dossier.problem_fits
    )


def _requires_existing_use(segment: AudienceSegment, brand_name: str) -> bool:
    usage = segment.own_product_usage
    if usage != "unknown":
        return usage == "required"
    # Saved maps predate the structured field. Recognize a named account or
    # plan actually already held in the segment name, not example workflows,
    # optional signals, or accounts with a competitor.
    brand = re.escape(brand_name.strip())
    return bool(brand and re.search(
        rf"\b(?:whose|with (?:an?|their))\s+(?:(?:free|paid|existing)\s+)?{brand}"
        r"\s+(?:free\s+|paid\s+)?(?:account|plan|subscription|workspace|trial)\b",
        segment.name, re.IGNORECASE,
    ))


class _StageProgress(JobStatus):
    def __init__(self, parent: JobStatus) -> None:
        super().__init__(kind=parent.kind, brand_id=parent.brand_id)
        self._parent = parent

    def say(self, message: str) -> None:
        super().say(message)
        self._parent.say(message)

    def record(self, call: RoleCall) -> None:
        self._parent.record(call)


async def prepare_first_campaign(
    brand_id: UUID, provider: AIProvider, engine: Engine, status: JobStatus, objective: str,
    offer_page_url: str | None = None, sender_name: str = "", *, confirmed_offer: str | None = None,
    explore_audiences: bool = False,
) -> None:
    deadline = monotonic() + _PREPARATION_SECONDS
    request = f"Write exactly one email. {objective}"
    if status.offer_focus:
        request += (
            f" Sender's clarification of the offer to promote: {status.offer_focus}\n"
            "Use the clarification to scope the campaign. Check its factual details against the sources."
        )
    steps = status.preparation_steps
    status.discoveries = FirstCampaignDiscoveries()
    discoveries = status.discoveries

    def check_time() -> None:
        if monotonic() >= deadline:
            raise MarketError(
                "Preparation reached its time budget. Saved research can be reused when you continue."
            )

    async def stage(
        label: str, run: Callable[[JobStatus], Awaitable[None]], *, step: str | None = None,
    ) -> None:
        check_time()
        if step:
            steps[step] = "running"
        status.say(label)
        child = _StageProgress(status)
        await run(child)
        if child.state != "done":
            raise MarketError(child.error or child.message or label)
        if step:
            steps[step] = "ready"
        if step == "buyers":
            status.explore_audiences = False
        if status.review_offer_first and step in {"alternatives", "buyers"}:
            # Each parallel stage has committed its own result. Publish it
            # immediately without waiting for the other stage or calling AI.
            with Session(engine) as saved_db:
                capture_market(MarketService(saved_db), step)

    def capture_market(service: MarketService, step: str) -> None:
        try:
            if step == "alternatives":
                snapshot = service.snapshot(brand_id)
                profiles = getattr(snapshot, "rivals", None)
                if profiles is not None:
                    discoveries.competitor_count = len(profiles)
                    discoveries.competitors = [profile.name for profile in profiles[:3]]
            elif step == "buyers":
                demand = service.demand(brand_id)
                if demand is not None:
                    discoveries.audience_count = len(demand.segments)
                    discoveries.audiences = [segment.name for segment in demand.ranked[:3]]
        except Exception:
            logger.exception("Could not read saved %s discoveries for %s", step, brand_id)

    def finish(message: str) -> None:
        if steps.get("fit") == "running":
            steps["fit"] = "needs_input"
        status.summary = message
        status.say(message)
        status.state = "done"

    try:
        models = validate_overrides(get_settings().first_campaign_model_overrides)
        with Session(engine) as db:
            brand = db.get(Brand, brand_id)
            if brand is None:
                raise MarketError("This brand no longer exists.")
            product = db.get(ProductOffer, brand_id)
            if product is not None:
                offer_page_url = product.url
                request += (
                    f" Promote only the selected product, {product.name}. Invite readers to view its official "
                    "offer page. Use only facts documented for the selected product and any applicable variant."
                )
            status.offer_page_url = offer_page_url
            scope = ArtifactScope(brand_id=brand_id)
            artifacts = ArtifactStore(db)
            documents = artifacts.source_documents(scope)
            reviewed = False
            if confirmed_offer and (current := artifacts.load(scope)) is not None:
                reviewed = _offer_fingerprint(documents, current.version) == confirmed_offer
                if not reviewed:
                    # The review predated a source change. Keep the optional
                    # new page, but let the sender see the updated offer first.
                    status.say("Your saved sources changed. Review the updated offer before continuing.")
            steps["sources"] = "running"
            read_sources = False
            if not documents and brand.website_url and product is None:
                read_sources = True
                status.say("Reading the brand website and its most useful linked pages")
                try:
                    await KnowledgeService(db).ingest_source(brand.website_url, brand_id=brand_id, max_pages=9)
                except IngestionError:
                    if not offer_page_url:
                        raise
                documents = artifacts.source_documents(scope)
            if offer_page_url and not any(doc.source_url == offer_page_url for doc in documents):
                check_time()
                read_sources = True
                status.say("Reading the offer page you supplied")
                try:
                    await KnowledgeService(db).ingest_source(
                        offer_page_url, brand_id=brand_id, source_type=SourceType.WEBSITE, crawl=False,
                    )
                except IngestionError as exc:
                    if product is not None:
                        raise MarketError("Could not read the selected product page. Check that it opens "
                                          "publicly and try again.") from exc
                    raise MarketError("Could not read the offer page. Check that it opens publicly, "
                                      "then retry or clear the link to continue with saved sources.") from exc
                documents = artifacts.source_documents(scope)
            if not documents:
                raise MarketError("Add a public offer page, the brand website, or a source document.")
            # The requested page is filed, including when a redirect changed
            # its final address. The resume request need not fetch it again.
            status.offer_page_url = None
            steps["sources"] = "ready" if read_sources else "reused"
            discoveries.source_count = len(documents)
            discoveries.source_names = [
                getattr(doc, "title", "") or doc.source_url or "Source document" for doc in documents[:3]
            ]
            if product is None and await KnowledgeService(db).refresh_imported_logo(brand):
                status.say("The imported logo is unavailable; the email will use the brand name")
            stored = artifacts.load(scope)
            recompiled = stored is None or stored.fingerprint != fingerprint_documents(documents)
            if recompiled:
                check_time()
                steps["product"] = "running"
                status.say("Compiling the product facts needed for the first campaign")
                job = CompilationJob(state="running", brand_id=brand_id, brand_name=brand.name)
                await _compile(brand_id, engine, provider, job, model=models.get("knowledge_compiler"), compact=True,
                               on_progress=status.say, on_call=status.record)
                if job.state != "completed":
                    raise MarketError(job.message)
                steps["product"] = "ready"
            else:
                steps["product"] = "reused"
                status.say("Reusing the compiled knowledge")

            if status.review_offer_first:
                current = artifacts.load(scope)
                if current is None:
                    raise MarketError("No offer summary was saved. Add a public page that describes what you sell.")
                fingerprint = _offer_fingerprint(artifacts.source_documents(scope), current.version)
                offer = _offer_review(current.artifacts, fingerprint)
                discoveries.offer_description = offer.description
                discoveries.evidence_count = len(current.artifacts.evidence.entries)
                discoveries.offer_excerpt = next(iter(offer.evidence), None)
                if not reviewed:
                    status.approved_offer = ""
                    status.offer_review = offer
                    steps["offer_review"] = "needs_input"
                    finish("Review the offer before we look for potential buyers.")
                    return
                status.approved_offer = fingerprint
                steps["offer_review"] = "ready"

            market = MarketService(db)
            stages: list[tuple[str, str, Callable[[JobStatus], Awaitable[None]]]] = []
            if market.snapshot(brand_id) is None:
                _require_search(provider, "rival_scout", overrides=models)
                stages.append(("alternatives", "Checking the main market alternative", lambda job: _run_scan(
                    brand_id, provider, engine, True, job, overrides=models, compact=True,
                )))
            else:
                steps["alternatives"] = "reused"
                if status.review_offer_first:
                    capture_market(market, "alternatives")
            demand = market.demand(brand_id)
            focus_changed = (status.review_offer_first and demand is not None
                             and demand.options.offer_focus != status.offer_focus)
            map_outdated = False
            if status.review_offer_first and demand is not None and demand.product_fingerprint:
                _, profile = market.ensure_capability_profile(brand_id)
                map_outdated = demand.product_fingerprint != product_fingerprint(profile)
            previous_campaign = next((item for item in CampaignRepository(db).list_active(brand_id=brand_id)
                                      if item.request == request and item.audience_segment), None)
            previous_selection = None
            if demand is not None and previous_campaign is not None and not focus_changed:
                previous_receipt = market.relevance_status(brand_id, previous_campaign.audience_segment)
                if "knowledge_changed" in previous_receipt.stale_reasons:
                    previous_selection = demand.named(previous_campaign.audience_segment)
            chosen_in_map = demand is not None and status.selected_audience and demand.named(status.selected_audience)
            if explore_audiences or demand is None or focus_changed or (not chosen_in_map and
                (recompiled or map_outdated) and previous_selection is None
            ):
                _require_search(provider, "audience_cartographer", overrides=models)
                options = MapOptions(offer_focus=status.offer_focus) if status.offer_focus else None
                if explore_audiences:
                    options = (demand.options if demand else options or MapOptions()).model_copy(
                        update={"mode": "explore", "offer_focus": status.offer_focus},
                    )
                stages.append(("buyers", "Comparing the strongest audience hypotheses", lambda job: _run_audience_map(
                    brand_id, provider, engine, job, overrides=models, compact=True,
                    options=options,
                )))
            else:
                steps["buyers"] = "reused"
                if status.review_offer_first:
                    capture_market(market, "buyers")
            if stages:
                outcomes = await asyncio.gather(
                    *(stage(label, run, step=step) for step, label, run in stages), return_exceptions=True,
                )
                for outcome in outcomes:
                    if isinstance(outcome, BaseException):
                        raise outcome
                demand = market.demand(brand_id)
            if demand is None:
                raise MarketError("No audience map was saved.")
            steps["fit"] = "running"
            offer_name = product.name if product else brand.name
            upgrade_audiences = {item.name for item in demand.ranked
                                 if _requires_existing_use(item, offer_name)}
            if upgrade_audiences:
                status.say("Keeping existing users as a separate upgrade opportunity.")
            eligible = [
                item for item in demand.ranked
                if item.name not in upgrade_audiences and item.assessment.compatibility != "incompatible"
                and (demand.admission_for(item, allow_topic_research=True).researchable
                     or research_from_map(item, demand.source_cache) is not None)
            ]
            assessed: dict[str, FirstCampaignAudienceChoice] = {}
            rejected: set[str] = set()

            def audience_choice(item: AudienceSegment, recommendation=None, *, strong=False):
                readiness = "verified_fit" if strong else "exploratory" if recommendation else "needs_research"
                reasons = (recommendation.reasons if recommendation else item.assessment.reasons)
                return FirstCampaignAudienceChoice(
                    name=item.name,
                    situation=item.workflow or item.who or item.organization,
                    need=item.need,
                    reasons=list(dict.fromkeys(filter(None, [*reasons, item.why_them])))[:2],
                    readiness=readiness,
                    added_by=item.added_by,
                )

            def review_audiences(winner: AudienceSegment | None, message: str, reason: str = "") -> None:
                # Product-gap research may have added source-backed details
                # during this comparison. Bind the actual recommendation to
                # the knowledge version it now uses.
                current = artifacts.load(scope)
                if current is None:
                    raise MarketError("The reviewed offer is no longer available.")
                status.approved_offer = _offer_fingerprint(artifacts.source_documents(scope), current.version)
                alternatives = [
                    assessed.get(item.name) or audience_choice(item)
                    for item in eligible
                    if item.name not in rejected and (winner is None or item.name != winner.name)
                    and (item.name in assessed or item.added_by == "user" or (
                        item.assessment.evidence and item.assessment.evidence_strength != "absent"
                    ))
                ][:3]
                recommended = winner.name if winner is not None else None
                choices = [assessed[winner.name], *alternatives] if winner else alternatives
                hypothesis = None
                if not choices:
                    fallback = next((item for item in demand.ranked
                                     if item.name not in upgrade_audiences and item.added_by == "cartographer"
                                     and item.assessment.compatibility != "incompatible"), None)
                    if fallback is not None:
                        admission = demand.admission_for(fallback, allow_topic_research=True)
                        limitations = admission.reasons if not admission.researchable else [
                            discoveries.fit_reason or "The evidence does not yet support an email for this audience."
                        ]
                        hypothesis = FirstCampaignAudienceHypothesis(
                            name=fallback.name, organization=(fallback.organization or fallback.who)[:400],
                            workflow=fallback.workflow[:400], need=fallback.need[:400],
                            limitations=limitations,
                        )
                status.audience = recommended or ""
                status.audience_review = FirstCampaignAudienceReview(
                    fingerprint=uuid4().hex, recommended=recommended, choices=choices, reason=reason,
                    hypothesis=hypothesis,
                )
                steps["audience_review"] = "needs_input"
                if winner:
                    steps["fit"] = "ready"
                finish(message)

            objective_words = significant_words(f"{objective} {status.offer_focus}")

            def backed_by_buyer(audience: str, dossier: RelevanceDossier, recommendation: CampaignRecommendation) -> bool:
                saved = market.store.latest_research(brand_id, audience)
                return saved is not None and _has_addressed_buyer_problem(saved[1], dossier, recommendation, request)

            def current_fit_first(item: AudienceSegment) -> tuple[int, int, float]:
                receipt = market.relevance_status(brand_id, item.name)
                priority = 2
                if receipt.status == "current" and receipt.dossier is not None:
                    recommendation = recommendation_for_request(receipt.dossier, request)
                    if recommendation and recommendation.readiness in _DRAFT_READINESS:
                        priority = 0 if backed_by_buyer(item.name, receipt.dossier, recommendation) else 1
                shared_words = objective_words & significant_words(item.name)
                return (priority,
                        0 if item.assessment.compatibility == "supported" else 1,
                        -overlap(objective, item.name) if len(shared_words) >= 2 else 0.0)

            # Use current dossiers before spending on research, with firsthand
            # buyer fit ahead of exploratory drafts. Keep the existing map
            # order within ties on compatibility and the objective.
            if status.selected_audience:
                requested = demand.named(status.selected_audience)
                candidates = [requested] if requested is not None and requested in eligible else []
            elif previous_selection is not None:
                candidates = [previous_selection]
                status.say(f"Keeping the selected audience after Knowledge changed: {previous_selection.name}")
            else:
                candidates = sorted(eligible, key=current_fit_first)[:2]
            if not candidates:
                if status.review_offer_first:
                    message = ("The selected audience no longer has a researchable fit. Choose another audience."
                               if status.selected_audience else
                               "We haven’t found a researchable audience yet. Describe a buyer you want to reach.")
                    review_audiences(None, message)
                    return
                if upgrade_audiences and len(upgrade_audiences) == len(demand.ranked):
                    finish("The saved audiences already use this offer. Review audiences for a new-buyer "
                           "opportunity before preparing an acquisition email.")
                    return
                first = demand.ranked[0] if demand.ranked else None
                why = demand.admission_for(first).reasons[:1] if first else []
                finish(
                    " ".join(["No audience has a concrete, researchable need yet.", *why])
                )
                return
            recovery_attempted = False

            async def assess(candidate: AudienceSegment, *, allow_recovery: bool) -> RelevanceStatus:
                nonlocal recovery_attempted
                check_time()
                research = market.store.latest_research(brand_id, candidate.name)
                if research is None:
                    _require_search(provider, "audience_researcher", overrides=models)
                    await stage("Checking evidence for the audience", lambda job, segment=candidate.name: _run_audience_research(
                        brand_id, provider, engine, job, segment=segment, compact=True,
                        model=models.get("audience_researcher"),
                    ))
                receipt = market.relevance_status(brand_id, candidate.name)
                automatic_request = request if (status.review_offer_first or status.offer_focus
                                                 or getattr(candidate, "added_by", "") == "cartographer") else ""
                saved_scope = getattr(receipt.dossier, "first_email_scope", None) if receipt.dossier else None
                needs_scope = (automatic_request and receipt.dossier is not None
                               and (saved_scope is None or saved_scope.request != request
                                    or saved_scope.audience_decision_question is None
                                    or (saved_scope.product_page_url is None
                                        and saved_scope.status != "addressed"
                                        and (saved := recommendation_for_request(receipt.dossier, request))
                                        is not None and saved.readiness is CampaignReadiness.DISCOVERY_ONLY)))
                # The recommendation just displayed to the sender has already
                # been checked for this exact objective. Reuse its current
                # addressed scope, including a scope with no open question.
                if (status.review_offer_first and saved_scope and saved_scope.request == request
                        and (status.selected_audience or saved_scope.status == "addressed")
                        and (saved := recommendation_for_request(receipt.dossier, request)) is not None
                        and saved.readiness in _DRAFT_READINESS):
                    needs_scope = False
                if receipt.status != "current" or needs_scope:
                    await stage("Matching the audience's need to verified product facts", lambda job, segment=candidate.name, draft=automatic_request: _run_relevance_dossier(
                        brand_id, provider, engine, job, segment=segment, compact=True,
                        draft_request=draft, model_overrides=models,
                    ))
                    receipt = market.relevance_status(brand_id, candidate.name)
                if receipt.status != "current" or receipt.dossier is None:
                    raise MarketError("No current recommendation was saved. Review the audience dossier.")
                gaps = receipt.dossier.product_gaps_to_verify()
                recommendation = recommendation_for_request(receipt.dossier, request)
                saved_scope = getattr(receipt.dossier, "first_email_scope", None)
                decision_question = (saved_scope.audience_decision_question
                                     if saved_scope and saved_scope.request == request else "")
                can_draft = recommendation is not None and recommendation.readiness in _DRAFT_READINESS
                if decision_question and not can_draft:
                    gaps = [decision_question]
                # Optional decision questions must not buy another research
                # pass when the saved contract already permits a scoped draft.
                if (allow_recovery and product is None and gaps and not can_draft
                        and not receipt.dossier.verified_product_questions and not recovery_attempted):
                    recovery_attempted = True
                    _require_search(provider, "material_researcher", overrides=models)
                    await stage("Checking the product questions that can change the recommendation",
                                lambda job, segment=candidate.name, questions=gaps,
                                knowledge_id=receipt.dossier.knowledge_id, draft=automatic_request: _run_relevance_dossier(
                                    brand_id, provider, engine, job, segment=segment,
                                    product_gaps=questions, expected_knowledge_id=knowledge_id, compact=True,
                                    draft_request=draft, model_overrides=models,
                                ))
                    receipt = market.relevance_status(brand_id, candidate.name)
                return receipt

            selected = None
            previous_block = ""
            comparison = ""
            for index, candidate in enumerate(candidates):
                status.audience_attempt = index + 1
                status.audience = candidate.name
                try:
                    receipt = await assess(candidate, allow_recovery=selected is None)
                except MarketError as exc:
                    if selected is None:
                        raise
                    comparison = f"Kept {selected.name}. The comparison could not finish: {exc}"
                    break
                recommendation = recommendation_for_request(receipt.dossier, request) if receipt.dossier else None
                if receipt.status != "current" or recommendation is None:
                    if selected is not None:
                        comparison = f"Kept {selected.name}. No current dossier could be saved for {candidate.name}."
                        break
                    finish("New evidence is saved. A current audience recommendation is required before drafting.")
                    return
                if recommendation.readiness in _DRAFT_READINESS:
                    strong = backed_by_buyer(candidate.name, receipt.dossier, recommendation)
                    assessed[candidate.name] = audience_choice(candidate, recommendation, strong=strong)
                    discoveries.checked_audience = candidate.name
                    discoveries.fit = "verified_fit" if strong else "exploratory"
                    discoveries.fit_reason = next(iter(recommendation.reasons), "")
                    if selected is not None:
                        if strong:
                            comparison = (f"Chose {candidate.name} because the offer addresses a verified buyer problem. "
                                          f"The fit for {selected.name} remains a hypothesis.")
                            selected = candidate
                        else:
                            comparison = f"Kept {selected.name}. {candidate.name} also lacks a verified buyer problem addressed by this offer."
                        break
                    selected = candidate
                    if not strong and index + 1 < len(candidates):
                        status.say(
                            f"{candidate.name} supports an exploratory draft. Comparing {candidates[index + 1].name} "
                            "for a verified buyer problem using the saved product and market analysis."
                        )
                        continue
                    break
                if selected is not None:
                    rejected.add(candidate.name)
                    comparison = f"Kept {selected.name}. The dossier for {candidate.name} does not support a draft for this objective."
                    break
                rejected.add(candidate.name)
                next_action = recommendation.recommended_next_action or "Review the evidence for this audience before drafting."
                current_scope = getattr(receipt.dossier, "first_email_scope", None)
                current_question = (current_scope.audience_decision_question
                                    if current_scope and current_scope.request == request else "")
                requirements = (current_scope.unmet_user_requirements
                                if current_scope and current_scope.request == request else [])
                remaining = (requirements or ([current_question] if current_question else [])
                             or recommendation.reasons or receipt.dossier.product_gaps_to_verify()
                             or recommendation.unresolved_objections)
                explanation = " ".join([next_action, *remaining[:1]])
                discoveries.checked_audience = candidate.name
                discoveries.fit = "needs_evidence"
                discoveries.fit_reason = next(iter(remaining), "")
                status.say(f"Audience needs further verification: {candidate.name}. {explanation}")
                previous_block = f"The previous audience needed more verification. {explanation}"
                if index + 1 < len(candidates):
                    status.say(f"Checking the next audience: {candidates[index + 1].name}. "
                               "Using the saved product and market analysis.")
            else:
                choice = (
                    "Can you document the required detail below, or would you like to change the objective?"
                    if requirements else "Review the evidence below to continue with a supported objective."
                )
                message = (f"No email is ready for this objective. Your sources and research are saved. "
                           f"{explanation} {choice}")
                if status.review_offer_first:
                    review_audiences(None, message)
                else:
                    finish(message)
                return

            candidate = selected
            status.audience = candidate.name
            receipt = market.relevance_status(brand_id, candidate.name)
            recommendation = (recommendation_for_request(receipt.dossier, request)
                              if receipt.status == "current" and receipt.dossier else None)
            if recommendation is None or recommendation.readiness not in _DRAFT_READINESS:
                finish("New evidence is saved. A current audience recommendation is required before drafting.")
                return

            steps["fit"] = "ready"
            if status.review_offer_first and not status.selected_audience:
                reason = comparison or (
                    "Research supports a buyer problem your offer addresses."
                    if assessed[candidate.name].readiness == "verified_fit"
                    else "This audience has a supported reason to evaluate your offer. Buyer interest remains exploratory."
                )
                review_audiences(candidate, "Review the recommended audience and choose who to reach.", reason)
                return
            if status.review_offer_first:
                steps["audience_review"] = "ready"
            steps["brief"] = "running"
            owner = db.get(User, brand.owner_id) if brand.owner_id else None
            if brand.owner_id and owner is None:
                raise MarketError("The brand owner is no longer available.")
            principal = Principal(owner)
            scope = receipt.dossier.first_email_scope
            page_url = (scope.product_page_url if scope is not None
                        and recommendation is not receipt.dossier.recommendation else None)
            creation = CampaignCreateRequest(
                name=f"{product.name} — acquisition" if product else f"{brand.name[:226]} — first campaign",
                request=request,
                brand_id=brand_id,
                audience_segment=candidate.name,
                sender_name=sender_name or None,
                product_url=product.url if product else None,
                cta_url=product.url if product else page_url or None,
                intent=CampaignIntent(
                    objective="acquisition",
                    objective_source="user",
                    reader_relationship="prospect",
                    relationship_source="user",
                    own_offer_acquisition=True,
                    desired_action="View the selected product page" if product else "",
                ),
                policy_preset="fast",
                strategy_mode="planned",
            )
            # A process can stop after committing the prepared brief and
            # before saving its job receipt. Recover that exact brief.
            campaign = None
            if status.review_offer_first and status.selected_audience:
                campaign = next((item for item in CampaignRepository(db, principal).list_active(brand_id=brand_id)
                                 if item.name == creation.name and item.request == creation.request
                                 and item.audience_segment == creation.audience_segment
                                 and item.sender_name == creation.sender_name
                                 and item.product_url == creation.product_url and item.cta_url == creation.cta_url
                                 and item.intent == creation.intent.model_dump(mode="json")
                                 and not item.channel), None)
            if campaign is None:
                campaign = CampaignService(db, provider, principal).create_campaign(creation)
            status.campaign_id = campaign.id
            steps["brief"] = "ready"
            finish(" ".join(filter(None, [
                previous_block,
                comparison,
                receipt.dossier.orientation,
                next(iter(recommendation.reasons), ""),
                recommendation.recommended_next_action,
            ])) or "Review the suggested audience and generate your email.")
    except asyncio.CancelledError:
        status.error = "Preparation was interrupted. Saved results can be reused."
        status.state = "failed"
        status.say(status.error)
        raise
    except (MarketError, ValueError) as exc:
        status.error = str(exc)
        status.state = "failed"
        status.say(status.error)
    except Exception:
        logger.exception("First campaign preparation failed for %s", brand_id)
        status.error = "Preparation stopped. Saved research can be reused when you continue."
        status.state = "failed"
        status.say(status.error)
    finally:
        status.finished_at = datetime.now(UTC)
