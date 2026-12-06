"""Prepare one source-backed acquisition draft with a bounded preparation pass."""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID

from sqlalchemy import Engine
from sqlmodel import Session

from app.ai.base import AIProvider
from app.auth.principal import Principal
from app.ingestion.documents import SourceType
from app.ingestion.exceptions import IngestionError
from app.knowledge.store import ArtifactScope, ArtifactStore, fingerprint_documents
from app.market.audience_research import research_from_map
from app.market.demand import AudienceSegment
from app.market.relevance import CampaignReadiness, recommendation_for_request
from app.marketing.intent import CampaignIntent
from app.models.brand import Brand
from app.models.product_offer import ProductOffer
from app.models.user import User
from app.runtime.model_session import RoleCall
from app.schemas.campaign import CampaignCreateRequest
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
    offer_page_url: str | None = None,
) -> None:
    deadline = monotonic() + _PREPARATION_SECONDS
    request = f"Write exactly one email. {objective}"
    steps = status.preparation_steps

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

    def finish(message: str) -> None:
        if steps.get("fit") == "running":
            steps["fit"] = "needs_input"
        status.summary = message
        status.say(message)
        status.state = "done"

    try:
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
            scope = ArtifactScope(brand_id=brand_id)
            artifacts = ArtifactStore(db)
            documents = artifacts.source_documents(scope)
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
            steps["sources"] = "ready" if read_sources else "reused"
            if product is None and await KnowledgeService(db).refresh_imported_logo(brand):
                status.say("The imported logo is unavailable; the email will use the brand name")
            stored = artifacts.load(scope)
            recompiled = stored is None or stored.fingerprint != fingerprint_documents(documents)
            if recompiled:
                check_time()
                steps["product"] = "running"
                status.say("Compiling the product facts needed for the first campaign")
                job = CompilationJob(state="running", brand_id=brand_id, brand_name=brand.name)
                await _compile(brand_id, engine, provider, job, compact=True,
                               on_progress=status.say, on_call=status.record)
                if job.state != "completed":
                    raise MarketError(job.message)
                steps["product"] = "ready"
            else:
                steps["product"] = "reused"
                status.say("Reusing the compiled knowledge")

            market = MarketService(db)
            stages: list[tuple[str, str, Callable[[JobStatus], Awaitable[None]]]] = []
            if market.snapshot(brand_id) is None:
                _require_search(provider, "rival_scout")
                stages.append(("alternatives", "Checking the main market alternative", lambda job: _run_scan(
                    brand_id, provider, engine, True, job, compact=True,
                )))
            else:
                steps["alternatives"] = "reused"
            demand = market.demand(brand_id)
            if demand is None or recompiled:
                _require_search(provider, "audience_cartographer")
                stages.append(("buyers", "Comparing the strongest audience hypotheses", lambda job: _run_audience_map(
                    brand_id, provider, engine, job, compact=True,
                )))
            else:
                steps["buyers"] = "reused"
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
            candidates = [
                item for item in demand.ranked
                if item.name not in upgrade_audiences and item.assessment.compatibility != "incompatible"
                and (demand.admission_for(item, allow_topic_research=True).researchable
                     or research_from_map(item, demand.source_cache) is not None)
            ]

            def current_fit_first(item) -> tuple[int, int]:
                receipt = market.relevance_status(brand_id, item.name)
                ready = (receipt.status == "current" and receipt.dossier is not None
                         and receipt.dossier.recommendation is not None
                         and recommendation_for_request(receipt.dossier, request).readiness in _DRAFT_READINESS)
                return (0 if ready else 1,
                        0 if item.assessment.compatibility == "supported" else 1)

            # A ready, source-backed recommendation beats repurchasing research
            # for a higher-ranked but still unverified audience hypothesis.
            # Otherwise spend the two-audience budget on known product fit
            # before unresolved hypotheses, retaining market rank within each group.
            candidates = sorted(candidates, key=current_fit_first)[:2]
            if not candidates:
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
            previous_block = ""
            for index, candidate in enumerate(candidates):
                check_time()
                status.audience_attempt = index + 1
                status.audience = candidate.name
                research = market.store.latest_research(brand_id, candidate.name)
                if research is None:
                    _require_search(provider, "audience_researcher")
                    await stage("Checking evidence for the audience", lambda job, segment=candidate.name: _run_audience_research(
                        brand_id, provider, engine, job, segment=segment, compact=True,
                    ))
                receipt = market.relevance_status(brand_id, candidate.name)
                automatic_request = request if getattr(candidate, "added_by", "") == "cartographer" else ""
                saved_scope = getattr(receipt.dossier, "first_email_scope", None) if receipt.dossier else None
                needs_scope = (automatic_request and receipt.dossier is not None
                               and (saved_scope is None or saved_scope.request != request
                                    or saved_scope.audience_decision_question is None
                                    or (saved_scope.product_page_url is None
                                        and saved_scope.status != "addressed"
                                        and (saved := recommendation_for_request(receipt.dossier, request))
                                        is not None and saved.readiness is CampaignReadiness.DISCOVERY_ONLY)))
                if receipt.status != "current" or needs_scope:
                    await stage("Matching the audience's need to verified product facts", lambda job, segment=candidate.name, draft=automatic_request: _run_relevance_dossier(
                        brand_id, provider, engine, job, segment=segment, compact=True,
                        draft_request=draft,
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
                if (product is None and gaps and not can_draft
                        and not receipt.dossier.verified_product_questions and not recovery_attempted):
                    recovery_attempted = True
                    _require_search(provider, "material_researcher")
                    await stage("Checking the product questions that can change the recommendation",
                                lambda job, segment=candidate.name, questions=gaps,
                                knowledge_id=receipt.dossier.knowledge_id, draft=automatic_request: _run_relevance_dossier(
                                    brand_id, provider, engine, job, segment=segment,
                                    product_gaps=questions, expected_knowledge_id=knowledge_id, compact=True,
                                    draft_request=draft,
                                ))
                    receipt = market.relevance_status(brand_id, candidate.name)
                recommendation = recommendation_for_request(receipt.dossier, request) if receipt.dossier else None
                if receipt.status != "current" or recommendation is None:
                    finish("New evidence is saved. Recheck product fit in the audience map before drafting.")
                    return
                if recommendation.readiness in _DRAFT_READINESS:
                    break
                next_action = recommendation.recommended_next_action or "Review the evidence for this audience before drafting."
                current_scope = getattr(receipt.dossier, "first_email_scope", None)
                current_question = (current_scope.audience_decision_question
                                    if current_scope and current_scope.request == request else "")
                remaining = ([current_question] if current_question else
                             recommendation.reasons or receipt.dossier.product_gaps_to_verify()
                             or recommendation.unresolved_objections)
                explanation = " ".join([next_action, *remaining[:1]])
                status.say(f"Audience needs further verification: {candidate.name}. {explanation}")
                previous_block = f"The previous audience needed more verification. {explanation}"
                if index + 1 < len(candidates):
                    status.say(f"Checking the next audience: {candidates[index + 1].name}. "
                               "Using the saved product and market analysis.")
            else:
                finish("No email is ready for this objective. Your sources and research are saved. "
                       "Describe a narrower supported use below or review the audience evidence. "
                       + explanation)
                return

            steps["fit"] = "ready"
            steps["brief"] = "running"
            owner = db.get(User, brand.owner_id) if brand.owner_id else None
            if brand.owner_id and owner is None:
                raise MarketError("The brand owner is no longer available.")
            principal = Principal(owner)
            scope = receipt.dossier.first_email_scope
            page_url = (scope.product_page_url if scope is not None
                        and recommendation is not receipt.dossier.recommendation else None)
            campaign = CampaignService(db, provider, principal).create_campaign(CampaignCreateRequest(
                name=f"{product.name if product else brand.name[:226]} — first campaign",
                request=request,
                brand_id=brand_id,
                audience_segment=candidate.name,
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
            ))
            status.campaign_id = campaign.id
            steps["brief"] = "ready"
            finish(" ".join(filter(None, [
                previous_block,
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
