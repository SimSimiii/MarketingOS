import statistics
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session, col, select

from app.ai.base import AIProvider
from app.ai.roles import validate_overrides
from app.auth.principal import Principal
from app.auth.scope import owned
from app.knowledge.store import ArtifactScope, ArtifactStore, fingerprint_documents
from app.marketing.acquisition import acquisition_choices
from app.marketing.contract import parse_contract
from app.marketing.direct import direct_brief, focused_activation
from app.marketing.forecast import forecast
from app.marketing.intent import CampaignIntent
from app.marketing.policy import resolve_policy
from app.marketing.request import CampaignRequest
from app.marketing.steering import (
    CampaignSteering,
    SteeringCheck,
    check_steering,
    claim_boundary,
    steering_options,
)
from app.models.agent_execution import AgentExecution
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.campaign_run_state import CampaignRunState
from app.models.enums import CampaignStatus, ExecutionStatus, LogLevel
from app.models.execution_log import ExecutionLog
from app.models.generated_asset import GeneratedAsset
from app.models.knowledge_artifacts import KnowledgeArtifactSet
from app.models.knowledge_document import KnowledgeDocument
from app.models.market import ProspectRow
from app.models.product_offer import ProductOffer
from app.orchestration import execution_manager
from app.orchestration.execution_registry import registry
from app.repositories.agent_execution_repository import AgentExecutionRepository
from app.repositories.brand_repository import BrandRepository
from app.repositories.campaign_execution_repository import CampaignExecutionRepository
from app.repositories.campaign_repository import CampaignRepository
from app.repositories.execution_log_repository import ExecutionLogRepository
from app.repositories.generated_asset_repository import GeneratedAssetRepository
from app.repositories.knowledge_repository import KnowledgeDocumentRepository
from app.schemas.campaign import (
    CampaignBriefUpdate,
    CampaignCreateRequest,
    CampaignGenerationAdvice,
    CampaignPolicyUpdate,
    RunForecast,
)

#: Rough conversion from the word count a document stores to the characters
#: the evidence pass reads. Only ever feeds a call-count estimate, and the
#: estimate is a range: an average English word plus its space is close
#: enough that a page either does or does not need a second reading.
_CHARS_PER_WORD = 6


#: The keys `update_policy` reconstructs itself. Everything else in the
#: policy dict is an ExecutionPolicy field override, carried forward as a
#: group when a request does not restate it.
_REBUILT_KEYS = frozenset({"preset", "email_tier"})


def _audience_key(value: str) -> str:
    return " ".join(value.casefold().split())


class CampaignAlreadyRunningError(Exception):
    """Raised when a campaign already has an execution in flight - starting
    a second one concurrently would let two pipelines write the same
    campaign's story at once."""


class NoExecutionToRestartError(Exception):
    """Raised when /restart is called on a campaign that has never run."""


class ExecutionNotCancellableError(Exception):
    """Raised when /cancel is called on an execution that isn't running."""


class ExecutionNotResumableError(ValueError):
    """The saved run can no longer be continued."""


class CampaignTargetError(ValueError):
    """A company target does not belong to this brand/audience."""


class CampaignService:
    """Business logic for campaigns: CRUD, lifecycle, and kicking off / reading runs."""

    def __init__(
        self, session: Session, ai_provider: AIProvider, principal: Principal | None = None
    ) -> None:
        self._session = session
        #: The engine backing THIS request's session - not a hardcoded
        #: global - so a background run (see execution_manager.launch) opens
        #: its own session against the same database, real or test.
        self._engine = session.get_bind()
        #: Who is asking. None where there is no caller - the background runner
        #: constructs this service with no principal and reads by id.
        self._principal = principal
        self._campaigns = CampaignRepository(session, principal)
        self._executions = CampaignExecutionRepository(session)
        self._agent_executions = AgentExecutionRepository(session)
        self._generated_assets = GeneratedAssetRepository(session)
        self._logs = ExecutionLogRepository(session)
        self._knowledge = KnowledgeDocumentRepository(session)
        self._ai_provider = ai_provider

    # --------------------------------------------------------------- CRUD

    def _bind_product_offer(
        self, brand_id: UUID | None, fields: dict, intent: CampaignIntent | None,
    ) -> None:
        product = self._session.get(ProductOffer, brand_id) if brand_id else None
        if product is None:
            return
        if not intent or not intent.own_offer_acquisition or intent.affiliate_purchase:
            raise CampaignTargetError("This product workspace prepares own-offer acquisition emails.")
        if any(fields.get(key) not in {None, "", product.url} for key in ("product_url", "cta_url")):
            raise CampaignTargetError("Use the saved product page as the campaign destination.")
        fields.update(product_url=product.url, cta_url=product.url)

    def create_campaign(self, data: CampaignCreateRequest) -> Campaign:
        fields = data.model_dump(
            exclude={"policy_preset", "model_overrides", "force_recompile", "email_tier", "strategy_mode"}
        )
        policy: dict | None = None
        if data.policy_preset is not None:
            policy = {"preset": data.policy_preset}
        if data.strategy_mode is not None:
            policy = {**(policy or {}), "strategy_mode": data.strategy_mode}
        if data.force_recompile is not None:
            policy = {**(policy or {}), "force_recompile": data.force_recompile}
        if data.email_tier is not None:
            # Into the policy dict, which is where `_presentation` reads it
            # from. Stored as its value rather than the enum so the JSON column
            # round-trips to a plain string.
            policy = {**(policy or {}), "email_tier": str(data.email_tier)}
        if data.prospect_id is not None:
            prospect = self._session.get(ProspectRow, data.prospect_id)
            if prospect is None:
                raise CampaignTargetError("The selected company no longer exists.")
            if data.brand_id is None or prospect.brand_id != data.brand_id:
                raise CampaignTargetError("The selected company does not belong to this brand.")
            if data.audience_segment and _audience_key(prospect.segment) != _audience_key(
                data.audience_segment
            ):
                raise CampaignTargetError(
                    "The selected company was qualified for a different audience segment."
                )
            fields["audience_segment"] = prospect.segment
        # A campaign inherits its brand's knowledge, market and proof, so
        # attaching one to a brand the caller cannot see would hand them
        # everything under it. Same message as a missing brand: whether the id
        # exists is not something to confirm.
        if data.brand_id is not None and (
            BrandRepository(self._session, self._principal).get(data.brand_id) is None
        ):
            raise CampaignTargetError("That brand does not exist.")
        self._bind_product_offer(data.brand_id, fields, data.intent)
        return self._campaigns.create(
            Campaign(
                **fields,
                owner_id=self._principal.owner_id if self._principal else None,
                policy=policy,
                # Checked before the row exists. An override that names an
                # agent nothing answers to, or a model that cannot do what the
                # agent needs, is a mistake worth catching at the dialog rather
                # than thirteen minutes into the run it breaks.
                model_overrides=validate_overrides(data.model_overrides) or None,
            )
        )

    def get_campaign(self, campaign_id: UUID) -> Campaign | None:
        return self._campaigns.get(campaign_id)

    def list_campaigns(self, include_archived: bool = False, *, limit: int | None = None,
                       offset: int = 0, brand_id: UUID | None = None) -> list[Campaign]:
        read = self._campaigns.list_all if include_archived else self._campaigns.list_active
        return read(limit, offset, brand_id)

    def latest_run_by_campaign(self, campaign_ids=None) -> dict[UUID, tuple[ExecutionStatus, datetime, bool, int]]:
        """Feeds CampaignRead.last_run_status for a whole list in one query."""
        return self._executions.latest_by_campaign(campaign_ids)  # type: ignore[return-value]

    def delete_campaign(self, campaign: Campaign) -> None:
        """Remove the campaign and everything that belongs to it.

        Done as a handful of bulk statements in ONE transaction rather than
        row-by-row: a campaign with a few runs owns hundreds of log, asset and
        agent-execution rows, and the per-row repository helpers commit on
        every single one. Children go first - assets and logs reference the
        agent executions and campaign executions above them.
        """
        if registry.is_campaign_running(campaign.id):
            raise CampaignAlreadyRunningError(
                "Cannot delete a campaign with a run in progress - cancel it first."
            )

        execution_ids = [
            execution.id for execution in self._executions.list_by_campaign(campaign.id)
        ]
        if execution_ids:
            self._session.execute(
                delete(CampaignRunState).where(col(CampaignRunState.execution_id).in_(execution_ids))
            )
            for model in (GeneratedAsset, ExecutionLog, AgentExecution):
                self._session.execute(
                    delete(model).where(col(model.campaign_execution_id).in_(execution_ids))
                )
            self._session.execute(
                delete(CampaignExecution).where(col(CampaignExecution.id).in_(execution_ids))
            )
        self._session.execute(
            delete(KnowledgeDocument).where(col(KnowledgeDocument.campaign_id) == campaign.id)
        )
        # Knowledge compiled for this campaign alone dies with it; a brand's
        # artifacts outlive any one campaign and are never touched here.
        self._session.execute(
            delete(KnowledgeArtifactSet).where(
                col(KnowledgeArtifactSet.campaign_id) == campaign.id
            )
        )
        self._session.delete(campaign)
        self._session.commit()

    def archive_campaign(self, campaign: Campaign) -> Campaign:
        campaign.status = CampaignStatus.ARCHIVED
        campaign.archived_at = datetime.now(UTC)
        campaign.updated_at = datetime.now(UTC)
        return self._campaigns.update(campaign)

    def update_brief(self, campaign: Campaign, data: CampaignBriefUpdate) -> Campaign:
        if registry.is_campaign_running(campaign.id) or self._executions.list_by_campaign(campaign.id):
            raise CampaignAlreadyRunningError(
                "This campaign has execution history. Duplicate it before editing its brief."
            )
        if campaign.channel and data.intent and data.intent.guided_acquisition:
            raise CampaignTargetError("Guided acquisition is an email campaign.")
        fields = data.model_dump()
        self._bind_product_offer(campaign.brand_id, fields, data.intent)
        for field, value in fields.items():
            setattr(campaign, field, value)
        campaign.updated_at = datetime.now(UTC)
        return self._campaigns.update(campaign)

    def steering_check(
        self, campaign: Campaign, steering: CampaignSteering | None = None
    ) -> SteeringCheck:
        """What this campaign can be steered with, and what collides. Free:
        a read of the stored analyses and a few set comparisons."""
        from app.orchestration.campaign_orchestrator import _DbKnowledgeGateway

        gateway = _DbKnowledgeGateway(self._session, campaign)
        stored = gateway.load()
        artifacts = stored.artifacts if stored else None
        boundary: frozenset[str] = frozenset()
        # The audience's researched claim contract, read the way a run reads
        # it - database only, no model call - so the form never offers as
        # "usable" a fact the run will refuse.
        if artifacts is not None and (bundle := gateway.campaign_intelligence(artifacts)):
            bundle.context.validate_against(bundle.artifacts.evidence)
            artifacts = bundle.artifacts
            boundary = claim_boundary(bundle.context, artifacts)
        options = steering_options(
            artifacts, gateway.positioning() if stored else None, boundary
        )
        current = steering or CampaignSteering.model_validate(campaign.steering or {})
        if campaign.channel:
            count: int | None = 1
        else:
            contract = parse_contract(campaign.request)
            count = contract.count if contract.count_is_explicit else None
        return SteeringCheck(
            options=options,
            conflicts=check_steering(current, options, email_count=count),
            knowledge_ready=stored is not None,
        )

    def update_steering(self, campaign: Campaign, steering: CampaignSteering) -> SteeringCheck:
        """Save the choices the next run will honour.

        Allowed after earlier runs, unlike the brief: each run keeps the
        choices it was planned with inside its own stored brief, so changing
        them rewrites no history. Only a run in flight forbids it - it has
        already read the campaign, and a change now would apply to nothing.
        """
        if registry.is_campaign_running(campaign.id):
            raise CampaignAlreadyRunningError(
                "A run is in progress. Change the content choices once it finishes."
            )
        campaign.steering = None if steering.is_empty else steering.model_dump(mode="json")
        campaign.updated_at = datetime.now(UTC)
        self._campaigns.update(campaign)
        return self.steering_check(campaign, steering)

    def unarchive_campaign(self, campaign: Campaign) -> Campaign:
        campaign.status = CampaignStatus.ACTIVE
        campaign.archived_at = None
        campaign.updated_at = datetime.now(UTC)
        return self._campaigns.update(campaign)

    def duplicate_campaign(self, campaign: Campaign) -> Campaign:
        """Copies the brief and attached knowledge - never past executions,
        which belong to the run that produced them, not to the campaign."""
        clone = self._campaigns.create(
            Campaign(
                name=f"{campaign.name} (copy)",
                brand_id=campaign.brand_id,
                # Every other field here is the brief; this one is tenancy, and
                # leaving it out did not fail loudly - it created an ownerless
                # row. The POST returned 201 and the very next GET of the clone
                # returned 404, because scoping filters on exactly this column.
                # Taken from the source row rather than the principal: reaching
                # this campaign at all already proved the caller owns it.
                owner_id=campaign.owner_id,
                request=campaign.request,
                product_description=campaign.product_description,
                product_url=campaign.product_url,
                target_market=campaign.target_market,
                goals=campaign.goals,
                intent=campaign.intent,
                audience_segment=campaign.audience_segment,
                prospect_id=campaign.prospect_id,
                sender_name=campaign.sender_name,
                sender_role=campaign.sender_role,
                cta_url=campaign.cta_url,
                policy=campaign.policy,
                model_overrides=campaign.model_overrides,
                steering=campaign.steering,
            )
        )
        for document in self._knowledge.list_by_campaign(campaign.id):
            self._knowledge.create(
                KnowledgeDocument(
                    campaign_id=clone.id,
                    brand_id=document.brand_id,
                    title=document.title,
                    source_type=document.source_type,
                    content=document.content,
                    source_url=document.source_url,
                    word_count=document.word_count,
                    document_metadata=document.document_metadata,
                )
            )
        return clone

    def update_policy(self, campaign: Campaign, data: CampaignPolicyUpdate) -> Campaign:
        from app.core.config import get_settings

        if get_settings().credit_billing_enabled and (
            data.model_overrides or (data.overrides or {}).get("model_overrides")
        ):
            raise ValueError("Model selection is managed by the service.")
        # Validated eagerly so a bad preset/override never reaches a running
        # campaign - the router only sees good data.
        resolve_policy(data.preset, data.overrides)
        # `policy` is rebuilt rather than merged, so every key stored in it that
        # this request does not carry has to be put back by hand - in all three
        # directions, not one. The preset, the field overrides and the tier are
        # each set from a different screen, so whichever is absent from a
        # request is exactly the one that would otherwise be silently reset.
        #
        # Only the tier direction was wired, because at the time no request
        # arrived without a preset. One does: saving a model pin carries neither
        # preset nor tier, and quietly moved a `maximum` campaign back to
        # `balanced` - a different number of drafts, different judges and a
        # different budget than the user chose.
        #
        # `None` leaves what is stored alone and `{}` clears it, matching
        # model_overrides below.
        stored = campaign.policy or {}
        preset = data.preset if data.preset is not None else stored.get("preset")
        overrides = (
            data.overrides
            if data.overrides is not None
            else {key: value for key, value in stored.items() if key not in _REBUILT_KEYS}
        )
        tier = data.email_tier if data.email_tier is not None else stored.get("email_tier")

        policy: dict = {"preset": preset} if preset else {}
        policy.update(overrides)
        if tier is not None:
            policy["email_tier"] = str(tier)
        campaign.policy = policy or None
        if data.model_overrides is not None:
            # `None` leaves the stored pins alone; `{}` is how the picker says
            # "back to the preset's models". The two have to stay distinct, or
            # changing the preset from a screen that does not show the picker
            # would clear it.
            campaign.model_overrides = validate_overrides(data.model_overrides) or None
        campaign.updated_at = datetime.now(UTC)
        return self._campaigns.update(campaign)

    # ----------------------------------------------------------- forecast

    def forecast_run(self, campaign: Campaign) -> RunForecast:
        """What running this campaign will cost, before it is bought.

        Two grounded numbers and no invented ones. The call count is
        arithmetic - nothing in the pipeline spends a model call deciding what
        happens next, so the shape of a run is fixed by the policy and by the
        number of emails parsed out of the request. The money is the user's
        own history: what past runs on this preset actually cost, which is a
        measurement rather than a price list, and which gets better the more
        they run.

        Deliberately no cost-per-call conversion between the two. That would
        be a made-up constant sitting between two real numbers, and it is
        exactly the sort of figure that gets quoted back as though somebody
        had measured it.
        """
        policy = resolve_policy(
            (campaign.policy or {}).get("preset"),
            {k: v for k, v in (campaign.policy or {}).items() if k != "preset"} or None,
        )
        store = ArtifactStore(self._session)
        scope = ArtifactScope.for_campaign(campaign)
        documents = store.source_documents(scope)
        stored = store.load(scope)
        reused = (
            stored is not None
            and stored.fingerprint == fingerprint_documents(documents)
            and not policy.force_recompile
        )
        brand = BrandRepository(self._session, self._principal).get(campaign.brand_id) if campaign.brand_id else None
        request = CampaignRequest(
            name=campaign.name, request=campaign.request,
            intent=CampaignIntent.model_validate(campaign.intent) if campaign.intent else None,
            cta_url=campaign.cta_url, channel=campaign.channel,
            product_url=campaign.product_url, brand_website_url=brand.website_url if brand else None,
        )
        contract = request.deliverable_contract()
        estimate = forecast(
            policy,
            contract,
            material_chars=sum(document.word_count * _CHARS_PER_WORD for document in documents),
            knowledge_reused=reused,
            direct_eligible=(
                direct_brief(request, stored.artifacts, contract, policy) is not None
                if reused and not campaign.audience_segment and not campaign.prospect_id else None
            ),
            focused_activation=focused_activation(request),
            required_fact=bool(request.effective_intent.required_fact.strip()),
            guided_acquisition=request.effective_intent.guided_acquisition,
        )
        # Read once. Both figures below describe the same set of past runs,
        # and finding it walks every campaign the user has ever made.
        runs = self._comparable_runs(campaign)
        return RunForecast(
            preset=(campaign.policy or {}).get("preset") or "balanced",
            emails=contract.count,
            deliverable=contract.noun,
            count_is_explicit=contract.count_is_explicit,
            low=estimate.low,
            high=estimate.high,
            compile_low=estimate.compile_low,
            compile_high=estimate.compile_high,
            knowledge_reused=reused,
            observed_runs=len(runs),
            observed_cost_per_email=_observed_cost(runs),
        )

    def _comparable_runs(self, campaign: Campaign) -> list[tuple[float, int]]:
        """(cost, emails delivered) for finished runs configured like this one.

        Same preset, because the preset is what decides how many calls a run
        makes. Across campaigns, because a new campaign has no history of its
        own and the user's other runs are the best evidence there is.

        Only runs that **finished and delivered**. A run that died on its
        first call cost a penny, and quoting that as the bottom of the range
        would say a campaign might cost a penny - it says nothing except that
        something went wrong.
        """
        preset = (campaign.policy or {}).get("preset") or "balanced"
        strategy_mode = (campaign.policy or {}).get("strategy_mode", "planned")
        wanted = {
            other.id
            for other in self._campaigns.list_all()
            if ((other.policy or {}).get("preset") or "balanced") == preset
            and (other.policy or {}).get("strategy_mode", "planned") == strategy_mode
        }
        runs: list[tuple[float, int]] = []
        for execution in self._executions.list_by_campaigns(wanted):
            delivered = ((execution.result or {}).get("report") or {}).get("delivered") or 0
            if (
                execution.status is ExecutionStatus.COMPLETED
                and execution.estimated_cost_usd > 0
                and delivered > 0
            ):
                runs.append((execution.estimated_cost_usd, int(delivered)))
        return runs

    # ---------------------------------------------------------- execution

    def generation_advice(self, campaign: Campaign) -> CampaignGenerationAdvice:
        """Free deterministic preflight; it never launches or calls a model."""
        from app.market.qualification import QualificationClass
        from app.market.relevance import (
            CampaignReadiness,
            CampaignRecommendation,
            DossierState,
            RecommendationState,
            recommendation_for_request,
        )
        from app.services.market_service import MarketService

        selected = (campaign.audience_segment or "").strip()
        if campaign.brand_id is None or not selected:
            return CampaignGenerationAdvice(
                campaign_id=campaign.id,
                readiness=CampaignReadiness.GO,
                reasons=["No persisted market recommendation applies to this campaign."],
                user_message="No audience-level qualification recommendation applies.",
            )

        market = MarketService(self._session)
        status = market.relevance_status(campaign.brand_id, selected)
        recommendation = recommendation_for_request(status.dossier, campaign.request) if status.dossier else None
        if recommendation is None:
            recommendation = CampaignRecommendation(
                state=RecommendationState.DISCOVERY_ONLY,
                readiness=CampaignReadiness.DISCOVERY_ONLY,
                reasons=[
                    "No current V2 recommendation establishes product-to-audience fit."
                ],
                recommended_next_action=(
                    "Build or rebuild the Relevance Dossier V2, or generate explicitly as "
                    "an audience-level hypothesis."
                ),
                override_risk=(
                    "The campaign may be weak because product fit has not been qualified. "
                    "Copy remains limited to licensed product claims."
                ),
            )
        elif status.status is not DossierState.CURRENT:
            recommendation = recommendation.model_copy(
                update={
                    "state": RecommendationState.DISCOVERY_ONLY,
                    "readiness": CampaignReadiness.DISCOVERY_ONLY,
                    "reasons": [
                        *recommendation.reasons,
                        "The V2 recommendation is stale against its current inputs.",
                    ],
                    "recommended_next_action": (
                        "Rebuild the relevance dossier before treating this audience or "
                        "its companies as qualified."
                    ),
                    "override_risk": (
                        "The product profile, research, market scan, or company "
                        "qualifications changed after this recommendation was built."
                    ),
                }
            )

        reasons = list(recommendation.reasons)
        need_fit = status.dossier.defining_need_fit if status.dossier else None
        need_gaps = (
            need_fit.unverified_requirements
            if status.status is DossierState.CURRENT
            and recommendation.readiness is CampaignReadiness.DISCOVERY_ONLY
            and need_fit is not None
            and need_fit.status != "addressed"
            else []
        )
        if need_gaps:
            # The persisted recommendation retains its diagnostic references.
            # Explain the missing workflow support to the user in its own words.
            reasons = list(need_gaps)
        selected_name = ""
        selected_qualification = None
        company_requires_override = False
        if campaign.prospect_id is not None:
            row = self._session.get(ProspectRow, campaign.prospect_id)
            if row is None or row.brand_id != campaign.brand_id:
                reasons.append("The selected company is no longer available for qualification.")
                company_requires_override = True
            else:
                selected_name = row.name
                selected_qualification = market.current_company_qualification(
                    campaign.brand_id, selected, row
                )
                if selected_qualification.classification is not QualificationClass.QUALIFIED:
                    reasons.append(
                        f"{row.name} is {selected_qualification.classification}, not QUALIFIED."
                    )
                    company_requires_override = True

        negative = recommendation.readiness in {
            CampaignReadiness.DISCOVERY_ONLY,
            CampaignReadiness.NO_GO,
        }
        narrow_outside = (
            recommendation.readiness is CampaignReadiness.GO_NARROW
            and campaign.prospect_id is not None
            and company_requires_override
        )
        override_required = negative or narrow_outside or company_requires_override
        message = (
            recommendation.override_risk
            if override_required
            else recommendation.recommended_next_action
        )
        if need_gaps and not company_requires_override:
            message = (
                "The available product evidence does not establish that the offer meets "
                "this audience's main need. Add product sources addressing the gaps below, "
                "then rebuild the relevance dossier before generating."
            )
        choices = []
        contract = parse_contract(campaign.request)
        if (not override_required and not campaign.channel and campaign.intent
                and CampaignIntent.model_validate(campaign.intent).guided_acquisition
                and contract.count == 1 and status.status is DossierState.CURRENT
                and status.dossier_id and status.dossier and status.dossier.schema_version >= 2):
            research = market.store.latest_research(campaign.brand_id, selected)
            artifacts = market.artifacts_for(campaign.brand_id)
            if research and artifacts:
                steering = CampaignSteering.model_validate(campaign.steering or {})
                excluded = {item.id.removeprefix("evidence:") for item in steering.items
                            if item.choice == "exclude" and item.id.startswith("evidence:")}
                choices = acquisition_choices(
                    status.dossier_id, status.dossier, recommendation, research[1],
                    artifacts.evidence, campaign.request, excluded,
                )
        return CampaignGenerationAdvice(
            campaign_id=campaign.id,
            readiness=recommendation.readiness,
            recommendation=recommendation,
            dossier_status=str(status.status),
            selected_company_name=selected_name,
            selected_company_qualification=selected_qualification,
            reasons=list(dict.fromkeys(reasons)),
            override_required=override_required,
            user_message=message,
            acquisition_choices=choices,
        )

    async def start_execution(
        self, campaign: Campaign, *, generate_anyway: bool = False, acquisition_argument_id: str | None = None,
    ) -> CampaignExecution:
        from app.core.config import get_settings

        if get_settings().credit_billing_enabled and (
            campaign.model_overrides or (campaign.policy or {}).get("model_overrides")
        ):
            raise CampaignTargetError(
                "Remove saved model overrides before starting a prepaid campaign."
            )
        if registry.is_campaign_running(campaign.id):
            raise CampaignAlreadyRunningError(
                "This campaign already has a run in progress."
            )
        advice = self.generation_advice(campaign)
        snapshot = advice.model_dump(mode="json")
        if acquisition_argument_id is not None:
            choice = next((item for item in advice.acquisition_choices if item.id == acquisition_argument_id), None)
            if choice is None:
                raise CampaignTargetError("This argument no longer has current evidence for the campaign. Refresh the choices.")
            snapshot["acquisition_argument"] = choice.model_dump(mode="json")
        # The recommendation is advisory, not an API permission system. The
        # UI uses ``generate_anyway`` to record that the warning was the
        # deliberate action the operator clicked; API clients remain free to
        # launch without a confirmation handshake, and the receipt still says
        # the run happened despite a negative/narrow recommendation.
        snapshot["override_explicit"] = generate_anyway
        from app.orchestration import workflow_dispatch

        launch = workflow_dispatch.launch if workflow_dispatch.enabled() else execution_manager.launch
        return launch(
            campaign,
            self._ai_provider,
            self._engine,
            recommendation_snapshot=snapshot,
            generated_despite_recommendation=advice.override_required,
        )

    async def restart_execution(
        self, campaign: Campaign, *, generate_anyway: bool = False, acquisition_argument_id: str | None = None,
    ) -> CampaignExecution:
        executions = self._executions.list_by_campaign(campaign.id)
        if not executions:
            raise NoExecutionToRestartError("This campaign has never been run.")
        return await self.start_execution(
            campaign, generate_anyway=generate_anyway, acquisition_argument_id=acquisition_argument_id,
        )

    async def resume_execution(self, execution: CampaignExecution) -> CampaignExecution:
        from app.core.config import get_settings
        from app.orchestration import workflow_dispatch

        settings = get_settings()
        if workflow_dispatch.enabled():
            from app.orchestration.stepped_runner import SteppedRunError, finalize_saved_email

            previous = self._executions.list_by_campaign(execution.campaign_id)
            if not previous or previous[0].id != execution.id:
                raise ExecutionNotResumableError("Open the latest run to finish this campaign.")
            try:
                return finalize_saved_email(self._session, execution.id, self._ai_provider)
            except SteppedRunError as exc:
                raise ExecutionNotResumableError(str(exc)) from exc
        checkpoint = (execution.result or {}).get("_quota_checkpoint")
        if (not execution.resume_message or not checkpoint
                or settings.ai_billing != "subscription" or settings.credit_billing_enabled):
            raise ExecutionNotResumableError("This run has no resumable generation checkpoint.")
        campaign = self.get_campaign(execution.campaign_id)
        if campaign is None or campaign.updated_at.isoformat() != checkpoint["campaign_updated_at"]:
            raise ExecutionNotResumableError("The campaign changed. Start a new run to use its current settings.")
        previous = self._executions.list_by_campaign(campaign.id)
        if not previous or previous[0].id != execution.id or registry.is_campaign_running(campaign.id):
            raise ExecutionNotResumableError("Open the latest run to continue this campaign.")
        snapshot = self.generation_advice(campaign).model_dump(mode="json")
        original = execution.recommendation_snapshot or {}
        if argument := original.get("acquisition_argument"):
            if argument not in snapshot["acquisition_choices"]:
                raise ExecutionNotResumableError("The chosen argument changed. Choose a current argument for a new run.")
            snapshot["acquisition_argument"] = argument
        if snapshot.get("override_required") and (
            not original.get("override_explicit") or original.get("recommendation") != snapshot.get("recommendation")
            or original.get("dossier_status") != snapshot.get("dossier_status")
        ):
            raise ExecutionNotResumableError("Review the current campaign recommendation before generating.")
        snapshot["override_explicit"] = bool(original.get("override_explicit") and snapshot.get("override_required"))
        return execution_manager.launch(
            campaign, self._ai_provider, self._engine, recommendation_snapshot=snapshot,
            generated_despite_recommendation=bool(snapshot.get("override_required")), resume_from=checkpoint,
        )

    def cancel_execution(self, execution: CampaignExecution) -> None:
        from app.orchestration import workflow_dispatch

        if workflow_dispatch.enabled():
            workflow_dispatch.cancel(self._session, execution)
            return
        if not registry.cancel(execution.id):
            raise ExecutionNotCancellableError("This execution isn't currently running.")

    def list_executions(self, campaign_id: UUID) -> list[CampaignExecution]:
        return self._executions.list_by_campaign(campaign_id)

    def get_execution(self, execution_id: UUID) -> CampaignExecution | None:
        """A run, if it belongs to a campaign the caller can see.

        Every route under /executions resolves the run through here - status,
        result, assets, logs, timeline, cancel and the SSE stream. Scoping it
        once is what keeps a run id from being a readable handle on somebody
        else's campaign, and returning None rather than raising keeps the
        route's existing 404 as the answer.
        """
        execution = self._executions.get(execution_id)
        if execution is None:
            return None
        if self._principal is None:
            return execution
        return execution if self._campaigns.get(execution.campaign_id) is not None else None

    def get_agent_executions(self, execution_id: UUID) -> list[AgentExecution]:
        return self._agent_executions.list_by_execution(execution_id)

    def get_generated_assets(self, execution_id: UUID) -> list[GeneratedAsset]:
        return self._generated_assets.list_by_execution(execution_id)

    def is_execution_running(self, execution_id: UUID) -> bool:
        from app.orchestration import workflow_dispatch

        if workflow_dispatch.enabled():
            execution = self._executions.get(execution_id)
            return execution is not None and execution.completed_at is None
        return registry.get(execution_id) is not None

    # ------------------------------------------------------------- live view

    def get_execution_logs(
        self,
        execution_id: UUID,
        agent_id: str | None = None,
        levels: list[LogLevel] | None = None,
        after_sequence: int | None = None,
        limit: int | None = None,
    ) -> list[ExecutionLog]:
        return self._logs.list_by_execution(
            execution_id,
            agent_id=agent_id,
            levels=levels,
            after_sequence=after_sequence,
            limit=limit,
        )

    def get_execution_timeline(self, execution_id: UUID) -> tuple[list[dict], int]:
        """Replay of everything broadcast for this run, plus the position to
        resume the live stream from.

        Rows written before events carried payloads (or by an older schema)
        are rebuilt from their message, so an old run still renders as a
        timeline instead of an empty page.
        """
        rows = self._logs.list_by_execution(execution_id)
        events = [row.data or _payload_from_row(row) for row in rows]
        last_sequence = max((row.sequence for row in rows), default=0)
        return events, last_sequence

    def list_running_executions(self) -> list[tuple[CampaignExecution, Campaign | None]]:
        """In-flight runs paired with the campaign they belong to, so the
        dashboard can name them without a request per row."""
        statement = select(CampaignExecution, Campaign).join(
            Campaign, Campaign.id == CampaignExecution.campaign_id
        ).where(CampaignExecution.status == ExecutionStatus.RUNNING)
        if self._principal is not None:
            statement = owned(statement, Campaign, self._principal)
        return list(self._session.exec(statement.order_by(CampaignExecution.started_at.desc())))


def _observed_cost(runs: list[tuple[float, int]]) -> float:
    """What a delivered email has typically cost, over `_comparable_runs`. The
    middle run, not the average one and not the range.

    Per email rather than per run, because past runs were different lengths
    and a figure across them would be mostly noise about how long each one
    was. The median for the same reason `PanelRead.pull` uses one: a single
    run that died two calls in, or one that hit every rewrite it was allowed,
    should not be the number a user plans around. Multiplying it by the emails
    this campaign asks for is left to them - doing that arithmetic here would
    join two real measurements with an assumption and present the result as
    though it had been measured.

    Takes the runs rather than the campaign because the caller already has
    them: computing the set twice per forecast is what this argument replaced.
    """
    each = sorted(cost / delivered for cost, delivered in runs)
    return statistics.median(each) if each else 0.0


def _payload_from_row(row: ExecutionLog) -> dict:
    return {
        "type": row.event_type or "log",
        "execution_id": str(row.campaign_execution_id),
        "agent_id": row.agent_id,
        "step": row.step,
        "level": row.level.value,
        "message": row.message,
        "at": row.created_at.isoformat(),
    }
