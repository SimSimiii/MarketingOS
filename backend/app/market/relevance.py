"""Verified Product x Audience x Market relevance, without campaign strategy.

The model proposes a compact dossier from three persisted inputs.  This module
is the trust boundary after that call: every product and audience reference is
resolved against the exact input snapshots, verdict mechanics are enforced in
code, and only the normalized result can be persisted.

There is deliberately no web access here. Ranking, fit, objections and
silences share one judgment. An automatic first-email workflow gets one
separate offer review before it can authorize a draft.
"""

import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field

from app.ai.model_router import ModelTier
from app.knowledge.artifacts import Grounding, KnowledgeArtifacts, Objection
from app.knowledge.corpus import contains_quote, fold
from app.knowledge.decision_context import evidence_record, product_offer_pages, select_evidence
from app.knowledge.ledger import (
    Evidence,
    EvidenceContext,
    EvidenceIndex,
    EvidenceKind,
    EvidenceLedger,
    EvidenceStrength,
    category_of,
    context_of,
    unconfirmed_billing,
    value_of,
)
from app.market.audience_research import AudienceResearch
from app.market.capabilities import (
    CapabilityState,
    ClaimVisibility,
    ProductCapabilityProfile,
)
from app.market.claims import Claim, ClaimAxis, same_claim
from app.market.positioning import PositioningMap, Territory, axis_for_evidence
from app.market.qualification import CompanyQualification, QualificationClass
from app.runtime.model_session import ModelSession

ROLE_ID = "relevance_analyst"
MAX_RANKED_EVIDENCE = 30
INTERPRETATION_VERSION = 33
# Older failed recovery receipts did not inspect captured source excerpts.
# Recheck them once; later editorial changes need not repurchase that search.
RECOVERY_SOURCE_CONTEXT_VERSION = 26
PRODUCT_PAGE_NOTE = (
    "This email invites readers to view the product page. It does not quote a price, promotion or availability."
)
PRICING_PAGE_NOTE = "Invite readers to view the official plans, without quoting prices or promising plan access."
_PRODUCT_PAGE_EXCLUSION = "Any price, promotion, availability, delivery promise or promise of immediate purchase."


class RelevanceBand(StrEnum):
    LEAD = "LEAD"
    SUPPORT = "SUPPORT"
    CONTEXT = "CONTEXT"
    WITHHOLD = "WITHHOLD"


class FitVerdict(StrEnum):
    SOLVED = "SOLVED"
    ADDRESSED = "ADDRESSED"
    PARTIAL = "PARTIAL"
    UNSUPPORTED = "UNSUPPORTED"
    IMMATERIAL = "IMMATERIAL"
    OFF_LIMITS = "OFF_LIMITS"


class RankedRelevanceProposal(BaseModel):
    evidence_id: str
    band: RelevanceBand
    why: str
    problem_ids: list[str] = Field(default_factory=list)


class ProblemFitProposal(BaseModel):
    problem_id: str
    verdict: FitVerdict
    evidence_ids: list[str] = Field(default_factory=list)
    capability_ids: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)
    caveat: str = ""
    why: str = ""
    materiality_basis: str = ""


class ObjectionProposal(BaseModel):
    objection: str
    severity: str = "strong"
    answer: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class SilenceProposal(BaseModel):
    problem_id: str
    reason: str
    question: str = ""


class DefiningNeedFit(BaseModel):
    """Product support for the whole selected workflow, not a count of features."""

    status: Literal["addressed", "partial", "unknown"] = "unknown"
    supported_alternative: str = ""
    setup_conditions: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    capability_ids: list[str] = Field(default_factory=list)
    unverified_requirements: list[str] = Field(default_factory=list)
    decision_gaps: list[str] = Field(default_factory=list)
    supported_core_workflow: str = ""
    unverified_requirement_basis: dict[str, str] = Field(default_factory=dict)
    caveat: str = ""
    why: str = ""


class FirstEmailScope(BaseModel):
    """A bounded draft proposal, assessed against the actual user request separately."""

    request: str = ""  # Bound by code, never trusted from the model.
    status: Literal["addressed", "partial", "unknown"] = "unknown"
    workflow: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    setup_conditions: list[str] = Field(default_factory=list)
    excluded_promises: list[str] = Field(default_factory=list)
    unmet_user_requirements: list[str] = Field(default_factory=list)
    # None identifies an older saved scope that has not assessed this question.
    audience_decision_question: str | None = Field(default=None, max_length=500)
    # None marks a saved scope from before this form of next step was assessed.
    product_page_url: str | None = Field(default=None, max_length=2048)


def _verified_product_page(scope: FirstEmailScope, ledger: EvidenceLedger) -> bool:
    if not scope.product_page_url:
        return False
    try:
        url = urlsplit(scope.product_page_url)
    except ValueError:
        return False
    if (url.scheme not in {"http", "https"} or not url.hostname
            or url.username is not None or url.password is not None or url.fragment):
        return False
    pricing = url.path.rstrip("/").endswith("/pricing") and not url.query
    if not pricing and not re.search(r"/products?/[^/]+/?$", url.path):
        return False
    for entry in ledger.entries:
        if entry.id not in scope.evidence_ids or entry.source != scope.product_page_url:
            continue
        context = context_of(entry)
        if context.source_kind not in {"official_documentation", "vendor_statement"}:
            continue
        if pricing:
            # A refreshed source can still contain the quote at the exact same
            # URL. Plan descriptions and listed features can anchor a visit to
            # the offer page. Claims about price or entitlement need their own proof.
            describes_offer = (entry.kind is EvidenceKind.PRICE and context.claim_scope == "offer")
            lists_feature = (entry.kind is EvidenceKind.FEATURE and context.claim_scope in {"offer", "capability"})
            if ((describes_offer or lists_feature)
                    and (context.verification == "quote_verified_in_material"
                         or any(ref.get("source") == entry.source and ref.get("source_type") == "website"
                                for ref in entry.source_references))):
                return True
        elif (context.claim_scope in {"offer", "capability"}
              and context.verification == "quote_verified_in_material"):
            return True
    return False


class ValuePropositionProposal(BaseModel):
    buyer_outcome: str
    problem_id: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class ValueProposition(ValuePropositionProposal):
    conditions: list[str] = Field(default_factory=list)


class RelevanceProposal(BaseModel):
    """The model's untrusted structured answer."""

    orientation: str = ""
    defining_need_fit: DefiningNeedFit | None = None
    first_email_scope: FirstEmailScope | None = None
    ranked_relevance: list[RankedRelevanceProposal] = Field(default_factory=list)
    problem_fits: list[ProblemFitProposal] = Field(default_factory=list)
    segment_objections: list[ObjectionProposal] = Field(default_factory=list)
    silences: list[SilenceProposal] = Field(default_factory=list)
    value_propositions: list[ValuePropositionProposal] = Field(default_factory=list)


class _WholeNeedFit(DefiningNeedFit):
    supported_alternative: Literal[""] = ""


class _WholeNeedProposal(RelevanceProposal):
    defining_need_fit: _WholeNeedFit | None = None


class RankedRelevanceItem(BaseModel):
    evidence_id: str
    band: RelevanceBand
    why: str
    problem_ids: list[str] = Field(default_factory=list)
    territory: Territory | None = None


class ProblemFit(BaseModel):
    problem_id: str
    verdict: FitVerdict
    evidence_ids: list[str] = Field(default_factory=list)
    capability_ids: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)
    caveat: str = ""
    why: str = ""
    materiality_basis: str = ""


class DossierSilence(BaseModel):
    problem_id: str
    reason: str
    question: str = ""


class DossierEvidence(BaseModel):
    """The exact licensed fact a persisted dossier reference resolved to."""

    id: str
    kind: EvidenceKind
    claim: str
    verbatim: str
    source: str = ""
    document_id: str | None = None
    context: EvidenceContext | None = None
    source_references: list[dict[str, str]] = Field(default_factory=list)
    strength: str
    category: str
    value_band: str

    @classmethod
    def of(cls, evidence: Evidence) -> "DossierEvidence":
        return cls(
            id=evidence.id,
            kind=evidence.kind,
            claim=evidence.claim,
            verbatim=evidence.verbatim,
            source=evidence.source,
            document_id=evidence.document_id,
            context=context_of(evidence),
            source_references=evidence.source_references,
            strength=str(evidence.strength),
            category=str(category_of(evidence)),
            value_band=str(value_of(evidence).band),
        )


class ValidationCounts(BaseModel):
    dropped_items: int = 0
    normalized_items: int = 0


def claim_identity(text: str, evidence_ids: Iterable[str] = ()) -> str:
    """The identity two claim rows must share to be the same claim.

    Evidence first, because that is what a claim actually spends: the ledger
    row licensing "Pro is $29/month" is the same fact whether the profile
    worded it as a customer claim or the contested-territory check worded it
    as one to hold back, and set arithmetic over *text* would never notice.
    Text is the fallback for claims that carry no ledger reference at all -
    a scope boundary, or a capability we have not verified.
    """
    ids = sorted({item for item in evidence_ids if item})
    if ids:
        return "evidence:" + "|".join(ids)
    return "text:" + " ".join(text.lower().split())


class ContractClaim(BaseModel):
    """One claim, under an identity stable enough to do set arithmetic on."""

    id: str
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    #: Why this claim landed in the set it landed in. Rendered to the operator,
    #: never to the writer.
    reason: str = ""


class ClaimContract(BaseModel):
    """What a campaign may say, must not say, and is choosing not to say.

    Four sets, of which exactly three are mutually exclusive and one is not.
    `verified_product_claims` is the broad internal inventory and deliberately
    overlaps everything - it is the record of what is true, not a licence to
    print it. The other three partition that inventory for one dossier, and
    `campaign_allowed_claims` is the only one the writer is ever handed.

    The separation that matters is forbidden against withheld. Forbidden is
    "this claim is not licensed": a scope boundary, or a capability nobody
    verified. An unknown capability is not established as false. Withheld is
    "this may well be true and we are not spending it here": a WITHHOLD ranking, evidence with no
    customer-copy licence, evidence irrelevant to any problem this audience
    has. Collapsing the two - which is what shipping both through one
    `forbidden_claims` list did - loses the distinction between a lie and a
    choice, and makes the operator read a pricing fact as a prohibition.
    """

    contract_version: int = 1
    verified_product_claims: list[ContractClaim] = Field(default_factory=list)
    campaign_allowed_claims: list[ContractClaim] = Field(default_factory=list)
    forbidden_claims: list[ContractClaim] = Field(default_factory=list)
    withheld_claims: list[ContractClaim] = Field(default_factory=list)
    #: Conflicts resolved and data-quality problems found while building. A
    #: non-empty list is not a failure; it is the audit trail of one.
    warnings: list[str] = Field(default_factory=list)

    @property
    def allowed_ids(self) -> set[str]:
        return {item.id for item in self.campaign_allowed_claims}

    @property
    def forbidden_ids(self) -> set[str]:
        return {item.id for item in self.forbidden_claims}

    @property
    def withheld_ids(self) -> set[str]:
        return {item.id for item in self.withheld_claims}

    @property
    def allowed_evidence_ids(self) -> list[str]:
        """Every ledger id the allowed set is licensed by, in a stable order."""
        ids: list[str] = []
        for claim in self.campaign_allowed_claims:
            ids.extend(claim.evidence_ids)
        return list(dict.fromkeys(ids))

    def conflicts(self) -> list[str]:
        """Any breach of the three-way disjointness invariant.

        Empty for anything `build_claim_contract` produced - it resolves
        conflicts rather than reporting them. This exists so a contract that
        arrived from anywhere else can be checked before it is trusted.
        """
        found: list[str] = []
        for left, right in (
            ("allowed", "forbidden"),
            ("allowed", "withheld"),
            ("forbidden", "withheld"),
        ):
            shared = getattr(self, f"{left}_ids") & getattr(self, f"{right}_ids")
            found.extend(
                f"Claim {item!r} is in both {left} and {right} claims."
                for item in sorted(shared)
            )
        return found


class RecommendationState(StrEnum):
    RECOMMENDED = "RECOMMENDED"
    RECOMMENDED_NARROW = "RECOMMENDED_NARROW"
    DISCOVERY_ONLY = "DISCOVERY_ONLY"
    NOT_RECOMMENDED = "NOT_RECOMMENDED"


class CampaignReadiness(StrEnum):
    GO = "GO"
    GO_NARROW = "GO_NARROW"
    DISCOVERY_ONLY = "DISCOVERY_ONLY"
    NO_GO = "NO_GO"


class QualifiedCompanySnapshot(BaseModel):
    prospect_id: UUID
    name: str
    url: str = ""
    qualification: CompanyQualification


class RecommendedCompany(BaseModel):
    prospect_id: UUID
    name: str
    url: str = ""
    classification: QualificationClass
    reason_codes: list[str] = Field(default_factory=list)
    hard_disqualifiers_triggered: list[str] = Field(default_factory=list)


class CampaignRecommendation(BaseModel):
    state: RecommendationState
    readiness: CampaignReadiness
    reasons: list[str] = Field(default_factory=list)
    eligible_subsegment: str = ""
    qualified_companies: list[RecommendedCompany] = Field(default_factory=list)
    adjacent_companies: list[RecommendedCompany] = Field(default_factory=list)
    excluded_companies: list[RecommendedCompany] = Field(default_factory=list)
    unverified_companies: list[RecommendedCompany] = Field(default_factory=list)
    allowed_claims: list[str] = Field(default_factory=list)
    allowed_evidence_ids: list[str] = Field(default_factory=list)
    forbidden_claims: list[str] = Field(default_factory=list)
    forbidden_capability_ids: list[str] = Field(default_factory=list)
    forbidden_evidence_ids: list[str] = Field(default_factory=list)
    unresolved_objections: list[str] = Field(default_factory=list)
    recommended_next_action: str = ""
    override_risk: str = ""
    #: The structured contract the four flat lists above are projections of.
    #: Optional so a V2 dossier persisted before the contract existed still
    #: loads; `None` means legacy, and readers tighten it themselves.
    claim_contract: ClaimContract | None = None


class RelevanceDossier(BaseModel):
    #: Payload V1 stays readable. Only newly normalized capability-aware rows
    #: are V2, and campaign adapters branch on this rather than rewriting V1.
    schema_version: int = 1
    interpretation_version: int = 1
    audience_research_id: UUID
    audience_name: str
    audience_research_version: int
    knowledge_id: UUID
    knowledge_version: int
    market_scan_id: UUID
    market_scan_version: int
    capability_profile_id: UUID | None = None
    capability_profile_version: int | None = None
    qualification_fingerprint: str = ""
    built_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    orientation: str = ""
    defining_need_fit: DefiningNeedFit | None = None
    first_email_scope: FirstEmailScope | None = None
    ranked_relevance: list[RankedRelevanceItem] = Field(default_factory=list)
    problem_fits: list[ProblemFit] = Field(default_factory=list)
    value_propositions: list[ValueProposition] = Field(default_factory=list)
    segment_objections: list[Objection] = Field(default_factory=list)
    silences: list[DossierSilence] = Field(default_factory=list)
    evidence: list[DossierEvidence] = Field(default_factory=list)
    validation_counts: ValidationCounts = Field(default_factory=ValidationCounts)
    validation_warnings: list[str] = Field(default_factory=list)
    #: Recovery-attempt receipt, not a statement that these questions were
    #: answered. Reusable only for the same knowledge/research inputs.
    verified_product_questions: list[str] = Field(default_factory=list)
    recommendation: CampaignRecommendation | None = None

    def uses_current_interpretation(self) -> bool:
        # Version 33 adds a recovery path for blocked guided drafts; ordinary
        # audience assessments and already approved scopes retain their meaning.
        return self.interpretation_version == INTERPRETATION_VERSION or (
            self.interpretation_version == 32
            and (self.first_email_scope is None or self.first_email_scope.status == "addressed")
        )

    def product_gaps_to_verify(self) -> list[str]:
        fit = self.defining_need_fit
        if fit is None:
            return []
        return list(dict.fromkeys(text.strip()[:500] for text in (
            *fit.unverified_requirements, *fit.decision_gaps
        ) if text.strip()))[:3]


class DossierState(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    MISSING = "missing"


class MissingPrerequisite(BaseModel):
    code: str
    message: str


class RelevanceStatus(BaseModel):
    audience_name: str
    status: DossierState
    stale_reasons: list[str] = Field(default_factory=list)
    missing_prerequisites: list[MissingPrerequisite] = Field(default_factory=list)
    dossier_id: UUID | None = None
    generation_version: int | None = None
    created_at: datetime | None = None
    dossier: RelevanceDossier | None = None


class RelevanceValidationError(RuntimeError):
    """Normalization could not produce a meaningful verified dossier."""


class RelevanceAnalyst:
    """Assess relevance and verify the offer for a scoped first email."""

    def __init__(self, session: ModelSession) -> None:
        self._session = session

    async def analyse(
        self,
        *,
        artifacts: KnowledgeArtifacts,
        knowledge_id: UUID,
        knowledge_version: int,
        research: AudienceResearch,
        research_id: UUID,
        research_version: int,
        positioning: PositioningMap,
        market_scan_id: UUID,
        market_scan_version: int,
        capability_profile: ProductCapabilityProfile | None = None,
        capability_profile_id: UUID | None = None,
        capability_profile_version: int | None = None,
        company_qualifications: list[QualifiedCompanySnapshot] | None = None,
        qualification_fingerprint: str = "",
        preferred_evidence_ids: list[str] | None = None,
        compact: bool = False,
        audience_scope: dict[str, str] | None = None,
        draft_request: str = "",
    ) -> RelevanceDossier:
        product_context = _product_context(
            artifacts,
            knowledge_id,
            knowledge_version,
            capability_profile=capability_profile,
            required_capability_ids=research.definition.required_product_capabilities,
            preferred_evidence_ids=preferred_evidence_ids,
            query=" ".join([draft_request, research.audience_name, *(item.statement for item in research.problems)]),
            problem_queries=[*([draft_request] if draft_request else []), research.audience_name,
                             *(item.description for item in research.definition.required_workflow_signals),
                             *(item.statement for item in research.problems)],
            compact=compact,
        )
        proposal = await self._session.structured(
            role=ROLE_ID,
            # Compact limits scope and output, not the quality of a decision
            # that can stop the whole first-campaign flow. Balanced repeatedly
            # invented native/real-time/universal prerequisites in live audits.
            tier=ModelTier.DEEP,
            template="relevance_dossier",
            variables={
                "product_context": product_context,
                "audience_context": _audience_context(
                    research, research_id, research_version
                ),
                "market_context": _market_context(
                    positioning, market_scan_id, market_scan_version, audience=research.audience_name
                ),
                "compact": compact,
                "audience_scope": audience_scope or {},
                "draft_request": draft_request,
            },
            task=(
                "Return one campaign-independent relevance dossier. Select and license; "
                "Describe supported buyer workflows when complementary capabilities serve the same result. "
                "Do not write a subject, opening, CTA, sequence, or email copy. "
                "Use only the exact evidence and problem ids supplied."
            ),
            schema=(
                RelevanceProposal
                if re.search(r"\b(?:or|ou)\b", fold(research.audience_name))
                else _WholeNeedProposal
            ),
            # This call must remain closed even if the role catalogue changes.
            tools=[],
        )
        scope = proposal.first_email_scope
        if compact and draft_request and scope and scope.workflow.strip() and not scope.unmet_user_requirements:
            withheld = {item.evidence_id for item in proposal.ranked_relevance
                        if item.band is RelevanceBand.WITHHOLD}
            evidence = json.loads(product_context)["selected_evidence_ledger"]
            offered = [item for item in evidence if item["id"] not in withheld]
            reviewed = await self._session.structured(
                role=ROLE_ID, tier=ModelTier.BALANCED, template="first_email_scope_review",
                variables={
                    "request": draft_request,
                    "audience": research.audience_name,
                    "audience_scope": audience_scope or {},
                    "scope": scope.model_dump_json(),
                    "evidence": json.dumps(offered, ensure_ascii=False),
                },
                task="Verify the proposed workflow or salvage one narrower use for the same buyer and offer.",
                schema=FirstEmailScope,
                tools=[],
            )
            if (not set(reviewed.evidence_ids) <= {item["id"] for item in offered}
                    or (scope.product_page_url and reviewed.status == "addressed"
                        and reviewed.product_page_url != scope.product_page_url)):
                reviewed = scope.model_copy(update={"status": "unknown"})
            reviewed.excluded_promises = list(dict.fromkeys(
                [*scope.excluded_promises, *reviewed.excluded_promises]
            ))
            proposal.first_email_scope = reviewed
        return normalize_dossier(
            proposal,
            ledger=artifacts.evidence,
            research=research,
            positioning=positioning,
            knowledge_id=knowledge_id,
            knowledge_version=knowledge_version,
            research_id=research_id,
            research_version=research_version,
            market_scan_id=market_scan_id,
            market_scan_version=market_scan_version,
            capability_profile=capability_profile,
            capability_profile_id=capability_profile_id,
            capability_profile_version=capability_profile_version,
            company_qualifications=company_qualifications or [],
            qualification_fingerprint=qualification_fingerprint,
            audience_scope=audience_scope,
            draft_request=draft_request,
        )


def normalize_dossier(
    proposal: RelevanceProposal,
    *,
    ledger: EvidenceLedger,
    research: AudienceResearch,
    positioning: PositioningMap,
    knowledge_id: UUID,
    knowledge_version: int,
    research_id: UUID,
    research_version: int,
    market_scan_id: UUID,
    market_scan_version: int,
    capability_ids: set[str] | None = None,
    constraint_ids: set[str] | None = None,
    capability_profile: ProductCapabilityProfile | None = None,
    capability_profile_id: UUID | None = None,
    capability_profile_version: int | None = None,
    company_qualifications: list[QualifiedCompanySnapshot] | None = None,
    qualification_fingerprint: str = "",
    audience_scope: dict[str, str] | None = None,
    draft_request: str = "",
) -> RelevanceDossier:
    """Resolve every model reference and enforce each verdict mechanically.

    Optional capability and constraint id sets make the boundary forward
    compatible.  V1 passes neither because the repository has neither a stable
    capability catalogue nor persisted product constraints.
    """

    if capability_profile is not None:
        capability_ids = {
            item.id
            for item in capability_profile.capabilities
            if item.state is CapabilityState.VERIFIED
        }
        constraint_ids = {item.id for item in capability_profile.constraints}

    evidence_by_id = {entry.id: entry for entry in ledger.entries}
    problems_by_id = {problem.id: problem for problem in research.problems}
    counts = ValidationCounts()
    warnings: list[str] = []

    orientation, orientation_changed = _orientation(proposal.orientation, ledger)
    if orientation_changed:
        counts.normalized_items += 1
        warnings.append("Orientation was shortened or removed by deterministic validation.")

    ranked: list[RankedRelevanceItem] = []
    ranked_ids: set[str] = set()
    for proposed in proposal.ranked_relevance:
        evidence = evidence_by_id.get(proposed.evidence_id)
        if evidence is None:
            counts.dropped_items += 1
            warnings.append(f"Dropped ranking with unknown evidence id {proposed.evidence_id!r}.")
            continue
        if proposed.evidence_id in ranked_ids:
            counts.dropped_items += 1
            warnings.append(
                f"Dropped duplicate ranking for evidence {proposed.evidence_id!r}; first band won."
            )
            continue
        why, why_changed = _short_sentence(proposed.why)
        if not why:
            counts.dropped_items += 1
            warnings.append(f"Dropped ranking for {proposed.evidence_id!r} without a reason.")
            continue
        problem_ids, problems_changed = _resolved_ids(
            proposed.problem_ids, set(problems_by_id)
        )
        territory = _territory_for(evidence, positioning)
        ranked.append(
            RankedRelevanceItem(
                evidence_id=evidence.id,
                band=proposed.band,
                why=why,
                problem_ids=problem_ids,
                territory=territory,
            )
        )
        ranked_ids.add(evidence.id)
        if why_changed or problems_changed:
            counts.normalized_items += 1
            warnings.append(f"Normalized ranking for evidence {evidence.id!r}.")

    if len(ranked) > MAX_RANKED_EVIDENCE:
        # Negative licensing decisions must survive the display budget too.
        # Otherwise a late WITHHOLD silently becomes campaign-safe again.
        withheld = [item for item in ranked if item.band is RelevanceBand.WITHHOLD]
        priority = {RelevanceBand.LEAD: 0, RelevanceBand.SUPPORT: 1,
                    RelevanceBand.WITHHOLD: 2, RelevanceBand.CONTEXT: 3}
        positives = sorted((item for item in ranked if item.band is not RelevanceBand.WITHHOLD),
                           key=lambda item: priority[item.band])
        retained = positives[:max(0, MAX_RANKED_EVIDENCE - len(withheld))] + withheld
        overflow = len(ranked) - len(retained)
        ranked = sorted(retained, key=lambda item: priority[item.band])
        counts.dropped_items += overflow
        warnings.append(f"Dropped {overflow} ranking(s) above the deterministic limit.")

    # Contested and withheld evidence cannot license an answer to an objection.
    # This has to be settled here, while the objections are still being built:
    # `recommend_campaign` runs afterwards and would only ever find an answer
    # that already reads as licensed.
    unlicensed_for_copy = withheld_evidence_ids(ranked)
    if capability_profile is not None:
        unlicensed_for_copy |= _unverified_capability_evidence(capability_profile) & set(
            evidence_by_id
        )

    fits: list[ProblemFit] = []
    fitted_problems: set[str] = set()
    for proposed in proposal.problem_fits:
        problem = problems_by_id.get(proposed.problem_id)
        if problem is None:
            counts.dropped_items += 1
            warnings.append(f"Dropped fit with unknown problem id {proposed.problem_id!r}.")
            continue
        if problem.id in fitted_problems:
            counts.dropped_items += 1
            warnings.append(f"Dropped duplicate fit for problem {problem.id!r}.")
            continue

        evidence_ids, evidence_changed = _resolved_ids(
            proposed.evidence_ids, set(evidence_by_id)
        )
        capabilities, capability_changed = _catalog_ids(
            proposed.capability_ids, capability_ids
        )
        blocked_by, constraints_changed = _catalog_ids(
            proposed.blocked_by, constraint_ids
        )
        caveat, caveat_changed = _short_sentence(proposed.caveat)
        why, why_changed = _short_sentence(proposed.why)
        materiality, materiality_changed = _short_sentence(
            proposed.materiality_basis
        )
        changed = any(
            (
                evidence_changed,
                capability_changed,
                constraints_changed,
                caveat_changed,
                why_changed,
                materiality_changed,
            )
        )

        verdict = proposed.verdict
        valid = True
        if verdict is FitVerdict.SOLVED:
            valid = any(
                evidence_by_id[evidence_id].kind
                in {EvidenceKind.METRIC, EvidenceKind.TESTIMONIAL}
                for evidence_id in evidence_ids
            )
        elif verdict is FitVerdict.PARTIAL:
            valid = bool(evidence_ids or capabilities) and bool(caveat)
        elif verdict is FitVerdict.UNSUPPORTED:
            # Unsupported is the absence of a licensed bridge.  Persuasive
            # prose cannot turn the references the model supplied into one.
            if evidence_ids or capabilities or blocked_by:
                evidence_ids, capabilities, blocked_by = [], [], []
                changed = True
        elif verdict is FitVerdict.IMMATERIAL:
            valid = bool(evidence_ids) and bool(problem.cost) and bool(materiality)
        elif verdict is FitVerdict.ADDRESSED:
            valid = capability_ids is not None and bool(capabilities)
        elif verdict is FitVerdict.OFF_LIMITS:
            valid = constraint_ids is not None and bool(blocked_by)

        if not valid:
            counts.dropped_items += 1
            warnings.append(
                f"Dropped {verdict} fit for {problem.id!r}; its mechanical requirements failed."
            )
            continue

        fits.append(
            ProblemFit(
                problem_id=problem.id,
                verdict=verdict,
                evidence_ids=evidence_ids,
                capability_ids=capabilities,
                blocked_by=blocked_by,
                caveat=caveat,
                why=why,
                materiality_basis=materiality,
            )
        )
        fitted_problems.add(problem.id)
        if changed:
            counts.normalized_items += 1
            warnings.append(f"Normalized fit for problem {problem.id!r}.")

    objections: list[Objection] = []
    seen_objections: set[str] = set()
    for proposed in proposal.segment_objections:
        objection, objection_changed = _short_sentence(proposed.objection)
        if not objection:
            counts.dropped_items += 1
            warnings.append("Dropped an empty segment-specific objection.")
            continue
        key = " ".join(objection.lower().split())
        if key in seen_objections:
            counts.dropped_items += 1
            warnings.append("Dropped a duplicate segment-specific objection.")
            continue
        evidence_ids, evidence_changed = _resolved_ids(
            proposed.evidence_ids, set(evidence_by_id)
        )
        licensed = [item for item in evidence_ids if item not in unlicensed_for_copy]
        if licensed != evidence_ids:
            warnings.append(
                f"Stripped withheld evidence from the answer to {objection!r}: "
                + ", ".join(sorted(set(evidence_ids) - set(licensed)))
                + "."
            )
            evidence_ids = licensed
            evidence_changed = True
        answer, answer_changed = _short_sentence(proposed.answer)
        if answer and not evidence_ids:
            answer = ""
            answer_changed = True
        objections.append(
            Objection(
                objection=objection,
                severity=proposed.severity.strip() or "strong",
                answer=answer,
                grounding=Grounding.INFERRED,
                evidence_ids=evidence_ids,
            )
        )
        seen_objections.add(key)
        if objection_changed or evidence_changed or answer_changed:
            counts.normalized_items += 1
            warnings.append(f"Normalized objection {objection!r}.")

    silences: list[DossierSilence] = []
    silenced_problems: set[str] = set()
    for proposed in proposal.silences:
        problem = problems_by_id.get(proposed.problem_id)
        if problem is None:
            counts.dropped_items += 1
            warnings.append(f"Dropped silence with unknown problem id {proposed.problem_id!r}.")
            continue
        if problem.id in silenced_problems:
            counts.dropped_items += 1
            warnings.append(f"Dropped duplicate silence for problem {problem.id!r}.")
            continue
        reason, reason_changed = _short_sentence(proposed.reason)
        question, question_changed = _short_sentence(proposed.question)
        if not reason:
            counts.dropped_items += 1
            warnings.append(f"Dropped silence for {problem.id!r} without a reason.")
            continue
        silences.append(
            DossierSilence(problem_id=problem.id, reason=reason, question=question)
        )
        silenced_problems.add(problem.id)
        if reason_changed or question_changed:
            counts.normalized_items += 1
            warnings.append(f"Normalized silence for problem {problem.id!r}.")

    if not ranked and not fits and not silences:
        raise RelevanceValidationError(
            "The relevance proposal contained no verified ranking, problem fit, or meaningful "
            "silence after deterministic validation. No dossier was saved."
        )

    need_fit = proposal.defining_need_fit or DefiningNeedFit(
        why="Support for the complete selected audience need has not been assessed."
    )
    need_evidence, _ = _catalog_ids(need_fit.evidence_ids, set(evidence_by_id))
    need_capabilities, _ = _catalog_ids(need_fit.capability_ids, capability_ids)
    missing = list(dict.fromkeys(text.strip() for text in need_fit.unverified_requirements if text.strip()))[:8]
    need_status = need_fit.status
    decision_gaps = list(need_fit.decision_gaps)
    core_support = need_fit.supported_core_workflow.strip()
    if audience_scope is not None:
        scope_text = fold(" ".join([
            research.audience_name, *audience_scope.values(),
            *(item.description or item.code for item in research.definition.required_workflow_signals),
            *(item.description or item.code for item in research.definition.required_structural_signals),
        ]))
        scoped_missing = [
            text for text in missing
            if len(basis := fold(need_fit.unverified_requirement_basis.get(text, ""))) >= 12
            and basis in scope_text
        ]
        unscoped = [text for text in missing if text not in scoped_missing]
        decision_gaps.extend(unscoped)
        missing = scoped_missing
        if unscoped:
            warnings.append("Moved product questions without an explicit audience requirement to decision gaps.")
        core = audience_scope.get("need", "").strip()
        if core_support and missing:
            # Preserve the stricter verdict without spending a semantic repair
            # call on a contradictory answer. Source recovery may settle it.
            core_support = ""
            need_status = "partial"
            warnings.append("Contradictory core support and missing requirements; kept the fit provisional.")
        if need_status == "addressed" and core and fold(core_support) != fold(core):
            need_status = "unknown"
            warnings.append("Complete support was not tied to the exact selected core task.")
        if (need_status == "partial" and not missing and core
                and fold(core_support) == fold(core)
                and (need_evidence or need_capabilities)):
            need_status = "addressed"
            warnings.append("The cited core workflow is supported; optional decision questions remain separate.")
    alternative = need_fit.supported_alternative.strip()
    # A narrower branch is legal only for an explicitly disjunctive audience,
    # never a way to drop one of a required conjunction's components.
    audience_name = fold(research.audience_name)
    if alternative and (
        not re.search(r"\b(?:or|ou)\b", audience_name)
        or not re.search(r"(?<!\w)" + re.escape(fold(alternative)) + r"(?!\w)", audience_name)
    ):
        missing.append("The proposed scope is not a stated alternative in the selected audience.")
        need_status = "partial"
        alternative = ""
    if not (need_evidence or need_capabilities):
        need_status = "unknown"
    elif need_status == "addressed" and missing:
        need_status = "partial"
    if need_status == "partial" and not (missing or need_fit.caveat.strip()):
        need_status = "unknown"
    need_fit = need_fit.model_copy(update={
        "status": need_status, "evidence_ids": need_evidence,
        "capability_ids": need_capabilities, "unverified_requirements": missing,
        "supported_alternative": alternative,
        "supported_core_workflow": core_support,
        "decision_gaps": list(dict.fromkeys(
            text.strip()[:500] for text in decision_gaps if text.strip()
        ))[:3],
    })
    if proposal.defining_need_fit is None or need_fit != proposal.defining_need_fit:
        warnings.append("Defining audience need is unassessed or its references required normalization.")

    scope = proposal.first_email_scope
    if (draft_request and scope and scope.status == "addressed" and not scope.unmet_user_requirements
            and scope.evidence_ids and set(scope.evidence_ids) <= set(evidence_by_id)):
        # The same analyst selected these for the bounded email, separately
        # from the complete audience assessment. Apply the ordinary contract
        # checks; an explicit WITHHOLD ranking always keeps precedence.
        already_ranked = {item.evidence_id for item in ranked}
        ranked.extend(RankedRelevanceItem(
            evidence_id=id_, band=RelevanceBand.SUPPORT,
            why="Selected for the documented first-email scope; not proof of complete audience fit.",
        ) for id_ in dict.fromkeys(scope.evidence_ids) if id_ not in already_ranked)

    supported_problems = {
        fit.problem_id: fit for fit in fits
        if fit.verdict in {FitVerdict.ADDRESSED, FitVerdict.SOLVED}
        and not fit.blocked_by and problems_by_id[fit.problem_id].grounding is Grounding.GROUNDED
    }
    mechanisms = {
        item.evidence_id: evidence_by_id[item.evidence_id]
        for item in ranked if item.band in {RelevanceBand.LEAD, RelevanceBand.SUPPORT}
        and item.evidence_id not in unlicensed_for_copy
        and evidence_by_id[item.evidence_id].kind in {EvidenceKind.FEATURE, EvidenceKind.INTEGRATION}
        and context_of(evidence_by_id[item.evidence_id]).claim_scope not in {"comparison", "launch", "customer_outcome"}
    }
    value_propositions: list[ValueProposition] = []
    seen_value_problems: set[str] = set()
    for candidate in proposal.value_propositions:
        outcome = candidate.buyer_outcome.strip()
        problem_id = candidate.problem_id.strip()
        ids = list(dict.fromkeys(candidate.evidence_ids))
        fit = supported_problems.get(problem_id)
        hypothesis = (not problem_id and not research.problems and need_status == "addressed"
                      and bool(core_support) and not missing and not alternative)
        workflow_ids = fit.evidence_ids if fit else need_evidence if hypothesis else []
        if (not outcome or len(outcome) > 280 or problem_id in seen_value_problems
                or not 2 <= len(ids) <= 4 or not set(ids) <= mechanisms.keys()
                or not set(ids) <= set(workflow_ids)
                or len({fold(mechanisms[ref].claim) for ref in ids}) < 2):
            counts.dropped_items += 1
            warnings.append("Dropped a value proposition without separate licensed mechanisms for the same supported workflow.")
            continue
        conditions = [fit.caveat] if fit and fit.caveat else []
        if hypothesis or set(ids) & set(need_evidence):
            conditions.extend(need_fit.setup_conditions)
        value_propositions.append(ValueProposition(
            buyer_outcome=outcome, problem_id=problem_id, evidence_ids=ids,
            conditions=list(dict.fromkeys(conditions)),
        ))
        seen_value_problems.add(problem_id)
        if len(value_propositions) == 3:
            break

    referenced = set(need_evidence)
    referenced.update(item.evidence_id for item in ranked)
    for fit in fits:
        referenced.update(fit.evidence_ids)
    for objection in objections:
        referenced.update(objection.evidence_ids)
    evidence_snapshot = [
        DossierEvidence.of(entry) for entry in ledger.entries if entry.id in referenced
    ]

    dossier = RelevanceDossier(
        interpretation_version=INTERPRETATION_VERSION,
        schema_version=2 if capability_profile is not None else 1,
        audience_research_id=research_id,
        audience_name=research.audience_name,
        audience_research_version=research_version,
        knowledge_id=knowledge_id,
        knowledge_version=knowledge_version,
        market_scan_id=market_scan_id,
        market_scan_version=market_scan_version,
        capability_profile_id=capability_profile_id,
        capability_profile_version=capability_profile_version,
        qualification_fingerprint=qualification_fingerprint,
        orientation=orientation,
        defining_need_fit=need_fit,
        ranked_relevance=ranked,
        problem_fits=fits,
        value_propositions=value_propositions,
        segment_objections=objections,
        silences=silences,
        evidence=evidence_snapshot,
        validation_counts=counts,
        validation_warnings=list(dict.fromkeys(warnings)),
    )
    if capability_profile is not None:
        dossier.recommendation = recommend_campaign(
            dossier,
            profile=capability_profile,
            research=research,
            companies=company_qualifications or [],
            ledger=ledger,
        )
        allowed = set(dossier.recommendation.allowed_evidence_ids)
        dossier.value_propositions = [
            value for value in dossier.value_propositions if set(value.evidence_ids) <= allowed
        ]
        scope = proposal.first_email_scope
        if draft_request:
            dossier.first_email_scope = (scope or FirstEmailScope()).model_copy(update={
                "request": draft_request, "status": "unknown",
                "audience_decision_question": (scope.audience_decision_question or "").strip() if scope else "",
                "product_page_url": "",
            })
        if (draft_request and scope and scope.status == "addressed" and scope.workflow.strip()
                and not scope.unmet_user_requirements and not (scope.audience_decision_question or "").strip()):
            refs = set(scope.evidence_ids)
            mechanism = any(entry.id in refs and entry.kind in {EvidenceKind.FEATURE, EvidenceKind.INTEGRATION}
                            for entry in ledger.entries)
            if refs and refs <= allowed and mechanism and (
                not scope.product_page_url or _verified_product_page(scope, ledger)
            ):
                # The reviewed scope licenses this use. Broader research fits
                # and silences remain on the dossier for audience decisions.
                trial = dossier.model_copy(update={
                    "defining_need_fit": DefiningNeedFit(
                        status="addressed", evidence_ids=scope.evidence_ids,
                        supported_core_workflow=scope.workflow,
                    ),
                    "problem_fits": [],
                    "silences": [],
                })
                scoped = recommend_campaign(trial, profile=capability_profile,
                                           research=research.model_copy(update={"problems": []}),
                                           companies=company_qualifications or [], ledger=ledger)
                if scoped.readiness in {CampaignReadiness.GO, CampaignReadiness.GO_NARROW}:
                    dossier.first_email_scope = scope.model_copy(update={
                        "request": draft_request, "audience_decision_question": "",
                        "product_page_url": scope.product_page_url or "",
                        "excluded_promises": list(dict.fromkeys([
                            *scope.excluded_promises,
                            *([_PRODUCT_PAGE_EXCLUSION] if scope.product_page_url else []),
                        ])),
                    })
                    captured = {entry.id for entry in dossier.evidence}
                    dossier.evidence.extend(DossierEvidence.of(entry) for entry in ledger.entries
                                            if entry.id in refs and entry.id not in captured)
    return dossier


def recommendation_for_request(dossier: RelevanceDossier, request: str) -> CampaignRecommendation | None:
    """A draft licence never upgrades audience/company qualification or another request."""
    recommendation = dossier.recommendation
    scope = getattr(dossier, "first_email_scope", None)
    if (recommendation is not None and recommendation.readiness is not CampaignReadiness.NO_GO
            and scope is not None and scope.request and scope.request == request
            and scope.unmet_user_requirements):
        return recommendation.model_copy(update={
            "state": RecommendationState.DISCOVERY_ONLY,
            "readiness": CampaignReadiness.DISCOVERY_ONLY,
            "reasons": list(scope.unmet_user_requirements),
            "recommended_next_action": "Verify the missing requirements of your email objective or change that objective.",
        })
    if (recommendation is not None and recommendation.readiness is CampaignReadiness.GO_NARROW
            and scope is not None and scope.request == request and scope.audience_decision_question):
        return recommendation.model_copy(update={
            "state": RecommendationState.DISCOVERY_ONLY,
            "readiness": CampaignReadiness.DISCOVERY_ONLY,
            "reasons": [scope.audience_decision_question],
            "recommended_next_action": "Verify the product fact that would make this email relevant to the audience.",
        })
    if (recommendation is None
            or recommendation.readiness is CampaignReadiness.NO_GO
            or (recommendation.readiness is not CampaignReadiness.DISCOVERY_ONLY
                and (scope is None or not scope.product_page_url))
            or scope is None or scope.status != "addressed" or scope.unmet_user_requirements
            or scope.audience_decision_question
            or not scope.request or scope.request != request or not scope.workflow.strip()
            or not scope.evidence_ids or not set(scope.evidence_ids) <= set(recommendation.allowed_evidence_ids)):
        return recommendation
    next_action = "Draft this documented use. Treat recipient circumstances as unconfirmed."
    if scope.product_page_url:
        next_action = (PRICING_PAGE_NOTE if urlsplit(scope.product_page_url).path.rstrip("/").endswith("/pricing")
                       else PRODUCT_PAGE_NOTE)
    return recommendation.model_copy(update={
        "state": RecommendationState.RECOMMENDED_NARROW,
        "readiness": CampaignReadiness.GO_NARROW,
        "eligible_subsegment": scope.workflow,
        "reasons": ["Verified product facts support this first-email scope: " + scope.workflow],
        "recommended_next_action": next_action,
        "override_risk": "This draft does not establish the broader audience hypothesis or qualify any recipient.",
    })


def withheld_evidence_ids(ranked: Iterable[RankedRelevanceItem]) -> set[str]:
    """Only an explicit WITHHOLD ranking excludes evidence from this argument.

    Competitive overlap is a positioning judgment, not a factual violation:
    a documented price or function stays usable when a rival offers it too.
    """
    return {
        item.evidence_id
        for item in ranked
        if item.band is RelevanceBand.WITHHOLD
    }


def _unverified_capability_evidence(profile: ProductCapabilityProfile) -> set[str]:
    """Ledger ids whose only job was to establish a capability nobody verified."""
    return {
        entry.evidence_id
        for item in profile.capabilities
        if item.state is not CapabilityState.VERIFIED
        for entry in item.evidence
    }


def relevant_evidence_ids(
    ranked: Iterable[RankedRelevanceItem], fits: Iterable[ProblemFit]
) -> set[str]:
    """Evidence this dossier actually connected to this audience.

    Two ways in, because the verdicts that carry a real fit reference evidence
    differently: SOLVED and PARTIAL name ledger ids directly, while ADDRESSED
    is licensed by a capability and may name none at all. A LEAD or SUPPORT
    ranking is the dossier's own judgment that a fact belongs in this
    conversation, so it counts on its own.

    Other facts do not become arguments automatically. The contract separately
    admits verified operational details and official offer terms as support;
    unranked proof and outcomes remain unavailable.
    """
    relevant = {
        item.evidence_id
        for item in ranked
        if item.band in {RelevanceBand.LEAD, RelevanceBand.SUPPORT}
    }
    for fit in fits:
        if fit.verdict in {FitVerdict.SOLVED, FitVerdict.ADDRESSED, FitVerdict.PARTIAL}:
            relevant.update(fit.evidence_ids)
    return relevant


def _dedupe_claims(claims: Iterable[ContractClaim]) -> list[ContractClaim]:
    """First row of each identity wins; input order is preserved."""
    seen: dict[str, ContractClaim] = {}
    for claim in claims:
        seen.setdefault(claim.id, claim)
    return list(seen.values())


def _withhold_reason(evidence_id: str, ranked: Iterable[RankedRelevanceItem]) -> str:
    item = next((row for row in ranked if row.evidence_id == evidence_id), None)
    if item is None:
        return "Withheld from this campaign."
    return "Ranked WITHHOLD for this audience."


def _unusable_reason(
    evidence_id: str,
    ranked: Iterable[RankedRelevanceItem],
    forbidden_evidence: set[str],
) -> str:
    """Why one referenced id cannot be spent. Names the cause, not the symptom.

    "Contested territory" tells an operator something they can act on;
    "rests on unusable evidence E-price" only tells them to go and look.
    """
    if evidence_id in forbidden_evidence:
        return "Establishes a capability nobody verified."
    return _withhold_reason(evidence_id, ranked)


_UNUSED = "No addressed or partial problem for this audience uses it."


def _supporting_fact(entry: Evidence, verified_capability_ids: set[str]) -> bool:
    """License operational detail, never an unranked customer outcome.

    Ranking chooses the argument. It must not erase the verified mechanism or
    plan conditions a reader needs to evaluate that argument. Only an exact,
    single ledger fact can use this path; explicit exclusions still win below.
    """
    if (
        entry.kind in {EvidenceKind.FEATURE, EvidenceKind.INTEGRATION}
        and entry.id in verified_capability_ids
    ):
        return True
    context = entry.context
    return bool(
        entry.kind in {
            EvidenceKind.FEATURE, EvidenceKind.INTEGRATION,
            EvidenceKind.PRICE, EvidenceKind.GUARANTEE,
        }
        and entry.strength is EvidenceStrength.STRONG
        and context
        and context.source_kind == "official_documentation"
        and context.claim_scope == "offer"
        and context.subject.strip()
    )


def build_claim_contract(
    *,
    profile: ProductCapabilityProfile,
    ledger: EvidenceLedger,
    ranked: list[RankedRelevanceItem],
    fits: list[ProblemFit],
) -> ClaimContract:
    """Partition product truth into what this one campaign may spend.

    Safe by construction rather than by afterthought: a claim has to earn its
    way into the allowed set past four separate tests, and anything that fails
    any of them lands in a set the writer never sees. Where a claim qualifies
    for more than one set the precedence is fixed - forbidden beats withheld
    beats allowed - so the same inputs always yield the same contract and an
    operator can re-derive any row by hand.
    """
    warnings: list[str] = []
    valid_ids = ledger.ids
    withheld_evidence = withheld_evidence_ids(ranked)
    forbidden_evidence = _unverified_capability_evidence(profile) & valid_ids
    uncertain_prices = {entry.id for entry in ledger.entries if unconfirmed_billing(entry)}
    unusable = withheld_evidence | forbidden_evidence | uncertain_prices
    relevant = relevant_evidence_ids(ranked, fits)
    verified_capability_ids = {
        evidence.evidence_id
        for capability in profile.capabilities
        if capability.state is CapabilityState.VERIFIED
        for evidence in capability.evidence
        if evidence.evidence_id in valid_ids
    }

    verified: list[ContractClaim] = []
    allowed: list[ContractClaim] = []
    withheld: list[ContractClaim] = []
    forbidden: list[ContractClaim] = []

    for claim in profile.claims:
        ids = [item for item in dict.fromkeys(claim.evidence_ids) if item in valid_ids]
        identity = claim_identity(claim.text, ids)
        verified.append(
            ContractClaim(
                id=identity,
                text=claim.text,
                evidence_ids=ids,
                reason=claim.reason or f"Product truth ({claim.visibility}).",
            )
        )

        held = ""
        supporting = False
        if claim.visibility is not ClaimVisibility.CUSTOMER:
            held = "Not licensed for customer-facing copy."
        elif not ids:
            warnings.append(
                f"Customer claim {claim.text!r} names no ledger evidence that still exists."
            )
            held = "No surviving ledger evidence licenses this claim."
        elif set(claim.evidence_ids) - valid_ids:
            held = "Some referenced ledger evidence no longer exists."
        elif blocked := sorted(set(ids) & unusable):
            # Any blocked reference disqualifies the whole claim. Keeping a
            # claim because *some other* id survived is how a contested price
            # ended up campaign-safe.
            warnings.append(
                f"Claim {claim.text!r} rests on withheld or forbidden evidence "
                f"({', '.join(blocked)}) and is not campaign-safe."
            )
            held = " ".join(
                dict.fromkeys(
                    "Price payment conditions need confirmation." if item in uncertain_prices
                    else _unusable_reason(item, ranked, forbidden_evidence) for item in blocked
                )
            )
        elif not set(ids) & relevant:
            entry = ledger.get(ids[0]) if len(ids) == 1 else None
            supporting = bool(
                entry
                and claim_identity(claim.text) == claim_identity(entry.claim)
                and _supporting_fact(entry, verified_capability_ids)
            )
            if not supporting:
                held = _UNUSED

        target = withheld if held else allowed
        target.append(
            ContractClaim(
                id=identity,
                text=claim.text,
                evidence_ids=ids,
                reason=held or (
                    "Verified supporting fact: explain the mechanism or offer conditions; "
                    "editorial ranking still chooses the primary argument."
                    if supporting else claim.reason or "Licensed, relevant, and customer-safe."
                ),
            )
        )

    for evidence_id in sorted(uncertain_prices):
        entry = ledger.get(evidence_id)
        forbidden.append(ContractClaim(
            id=claim_identity(entry.claim, [evidence_id]),
            text=entry.claim,
            evidence_ids=[evidence_id],
            reason="Price payment conditions need confirmation.",
        ))

    for boundary in profile.constraints:
        forbidden.append(
            ContractClaim(
                id=claim_identity(boundary.statement),
                text=boundary.statement,
                reason=f"Scope boundary {boundary.id}.",
            )
        )
    for capability in profile.capabilities:
        if capability.state is CapabilityState.VERIFIED:
            continue
        ids = [item.evidence_id for item in capability.evidence if item.evidence_id]
        forbidden.append(
            ContractClaim(
                id=claim_identity(capability.label, ids),
                text=f"Do not claim {capability.label}; its capability state is {capability.state}.",
                evidence_ids=[item for item in ids if item in valid_ids],
                reason=f"Capability {capability.id} is {capability.state}.",
            )
        )

    for evidence_id in sorted(withheld_evidence):
        entry = ledger.get(evidence_id)
        if entry is None:
            warnings.append(
                f"Ranked evidence {evidence_id!r} is no longer in the ledger."
            )
            continue
        withheld.append(
            ContractClaim(
                id=claim_identity(entry.claim, [evidence_id]),
                text=entry.claim,
                evidence_ids=[evidence_id],
                reason=_withhold_reason(evidence_id, ranked),
            )
        )

    # Precedence: forbidden beats withheld beats allowed. Matched on identity
    # *and* on wording, because the two arrive keyed differently - a scope
    # boundary carries no evidence id, so a prohibition worded exactly like a
    # licensed claim would otherwise slip past an id-only comparison.
    forbidden_rows = _dedupe_claims(forbidden)
    forbidden_keys = {item.id for item in forbidden_rows} | {
        claim_identity(item.text) for item in forbidden_rows
    }
    withheld_rows: list[ContractClaim] = []
    for claim in _dedupe_claims(withheld):
        if {claim.id, claim_identity(claim.text)} & forbidden_keys:
            warnings.append(
                f"Claim {claim.text!r} was both forbidden and withheld; forbidden won."
            )
            continue
        withheld_rows.append(claim)
    # Text identity blocks a reworded copy of a claim held back for what it
    # *says* - contested, unlicensed, resting on unusable evidence. A row held
    # back only because nobody here used its evidence says nothing about the
    # same sentence licensed by evidence that *was* used: the profile states
    # "The Free plan connects up to 3 channels" once per source page, and the
    # unranked duplicate was withholding the ranked one.
    withheld_keys = {item.id for item in withheld_rows} | {
        claim_identity(item.text) for item in withheld_rows if item.reason != _UNUSED
    }
    allowed_rows: list[ContractClaim] = []
    for claim in _dedupe_claims(allowed):
        keys = {claim.id, claim_identity(claim.text)}
        if keys & forbidden_keys:
            warnings.append(
                f"Claim {claim.text!r} was both allowed and forbidden; forbidden won."
            )
            continue
        if keys & withheld_keys:
            warnings.append(
                f"Claim {claim.text!r} was both allowed and withheld; withheld won."
            )
            continue
        allowed_rows.append(claim)

    return ClaimContract(
        verified_product_claims=_dedupe_claims(verified),
        campaign_allowed_claims=allowed_rows,
        forbidden_claims=forbidden_rows,
        withheld_claims=withheld_rows,
        warnings=list(dict.fromkeys(warnings)),
    )


def recommend_campaign(
    dossier: RelevanceDossier,
    *,
    profile: ProductCapabilityProfile,
    research: AudienceResearch,
    companies: list[QualifiedCompanySnapshot],
    ledger: EvidenceLedger,
) -> CampaignRecommendation:
    """Derive a persisted recommendation from normalized, inspectable facts."""
    grouped: dict[QualificationClass, list[RecommendedCompany]] = {
        item: [] for item in QualificationClass
    }
    for item in companies:
        qualification = item.qualification
        grouped[qualification.classification].append(
            RecommendedCompany(
                prospect_id=item.prospect_id,
                name=item.name,
                url=item.url,
                classification=qualification.classification,
                reason_codes=qualification.reason_codes,
                hard_disqualifiers_triggered=qualification.hard_disqualifiers_triggered,
            )
        )

    required_unavailable = [
        capability_id
        for capability_id in research.definition.required_product_capabilities
        if profile.state_of(capability_id) is CapabilityState.UNSUPPORTED
    ]
    required_unknown = [
        capability_id for capability_id in research.definition.required_product_capabilities
        if profile.state_of(capability_id) is CapabilityState.UNKNOWN
    ]
    positive = [
        item
        for item in dossier.problem_fits
        if item.verdict in {FitVerdict.SOLVED, FitVerdict.ADDRESSED}
    ]
    partial = [item for item in dossier.problem_fits if item.verdict is FitVerdict.PARTIAL]
    unsupported = [
        item
        for item in dossier.problem_fits
        if item.verdict in {FitVerdict.UNSUPPORTED, FitVerdict.OFF_LIMITS}
    ]
    contract = build_claim_contract(
        profile=profile, ledger=ledger, ranked=dossier.ranked_relevance, fits=dossier.problem_fits,
    )
    reasons: list[str] = []
    hypothesis_only = False

    if required_unavailable:
        state = RecommendationState.NOT_RECOMMENDED
        reasons.extend(
            f"Required product capability is explicitly unsupported: {capability_id}."
            for capability_id in required_unavailable
        )
    elif companies and not grouped[QualificationClass.QUALIFIED] and grouped[QualificationClass.EXCLUDED]:
        state = RecommendationState.NOT_RECOMMENDED
        reasons.append("No researched company qualified; one or more hard exclusions fired.")
        reasons.extend(f"Product support also needs verification: {capability_id}." for capability_id in required_unknown)
    elif required_unknown:
        state = RecommendationState.DISCOVERY_ONLY
        reasons.extend(f"Required product support is unknown: {capability_id}; verify targeted product documentation before deciding fit."
                       for capability_id in required_unknown)
    elif dossier.interpretation_version >= 13 and (
        dossier.defining_need_fit is None or dossier.defining_need_fit.status != "addressed"
    ):
        state = RecommendationState.DISCOVERY_ONLY
        reasons.append("The defining audience need is not fully supported by verified product evidence; a broader subsegment label does not resolve it.")
        if dossier.defining_need_fit:
            reasons.extend(dossier.defining_need_fit.unverified_requirements)
    elif companies and not grouped[QualificationClass.QUALIFIED]:
        state = RecommendationState.DISCOVERY_ONLY
        reasons.append("No researched company has complete direct qualification evidence.")
    elif dossier.defining_need_fit and dossier.defining_need_fit.supported_alternative:
        state = RecommendationState.RECOMMENDED_NARROW
        reasons.append("Verified product evidence covers only the stated alternative: "
                       + dossier.defining_need_fit.supported_alternative + ".")
    elif positive and not unsupported and not dossier.silences:
        if (
            partial
            or grouped[QualificationClass.ADJACENT]
            or grouped[QualificationClass.EXCLUDED]
            or grouped[QualificationClass.UNVERIFIED]
        ):
            state = RecommendationState.RECOMMENDED_NARROW
            reasons.append("A licensed product bridge exists only for the qualified slice.")
        else:
            state = RecommendationState.RECOMMENDED
            reasons.append("Verified product evidence addresses the researched audience problem.")
    elif positive or partial:
        state = RecommendationState.RECOMMENDED_NARROW
        reasons.append("The current product fit is partial or carries unresolved scope limits.")
    elif (not research.problems and not companies and not unsupported and not dossier.silences
          and dossier.defining_need_fit and dossier.defining_need_fit.status == "addressed"
          and dossier.defining_need_fit.supported_core_workflow and contract.campaign_allowed_claims):
        # A draft may evaluate a product-supported audience hypothesis. This
        # does not establish demand, recipient circumstances or qualified leads.
        state = RecommendationState.RECOMMENDED_NARROW
        hypothesis_only = True
        reasons.append("Verified product facts support this audience hypothesis; no firsthand buyer problem has been verified.")
    elif unsupported or dossier.silences:
        state = RecommendationState.DISCOVERY_ONLY
        reasons.append("Research found a need, but the current product evidence does not bridge it.")
    else:
        state = RecommendationState.DISCOVERY_ONLY
        reasons.append("There is not enough licensed evidence to recommend a truthful campaign.")

    readiness = {
        RecommendationState.RECOMMENDED: CampaignReadiness.GO,
        RecommendationState.RECOMMENDED_NARROW: CampaignReadiness.GO_NARROW,
        RecommendationState.DISCOVERY_ONLY: CampaignReadiness.DISCOVERY_ONLY,
        RecommendationState.NOT_RECOMMENDED: CampaignReadiness.NO_GO,
    }[state]

    forbidden_capability_ids = [
        item.id
        for item in profile.capabilities
        if item.state is not CapabilityState.VERIFIED
    ]
    # Every ledger id the campaign may not reference at all: the contested and
    # withheld rankings, plus whatever was only ever there to establish a
    # capability nobody verified. `intelligence.py` subtracts this from the
    # usable set, so it has to be the union, not just the rankings.
    unusable_evidence = withheld_evidence_ids(dossier.ranked_relevance) | (
        _unverified_capability_evidence(profile) & ledger.ids
    ) | {entry.id for entry in ledger.entries if unconfirmed_billing(entry)}
    unresolved = [
        item.objection for item in dossier.segment_objections if not item.answer.strip()
    ]
    unresolved.extend(item.question or item.reason for item in dossier.silences)

    eligible = next(iter(research.definition.eligible_subsegments), "")
    if dossier.defining_need_fit and dossier.defining_need_fit.supported_alternative:
        eligible = dossier.defining_need_fit.supported_alternative
    if state is RecommendationState.NOT_RECOMMENDED:
        next_action = (
            f"Narrow the audience to {eligible}."
            if eligible
            else "Narrow the audience to a workflow the current verified capabilities support."
        )
        risk = (
            "Generating anyway risks implying product capabilities or company problems that "
            "the current evidence does not establish. Copy will remain claim-constrained."
        )
    elif state is RecommendationState.DISCOVERY_ONLY:
        next_action = (
            "Verify the required capabilities in product documentation: " + ", ".join(required_unknown) + "."
            if required_unknown else "Gather direct product and company evidence before treating this as an outreach list."
        )
        risk = (
            "Generating now will require audience-level hypotheses and may produce a weak "
            "campaign because company-specific fit is unresolved."
        )
    elif state is RecommendationState.RECOMMENDED_NARROW:
        next_action = (
            f"Target only {eligible}." if eligible
            else "Target only companies classified QUALIFIED." if companies
            else "Draft only around the addressed needs and the dossier's scope limits. "
                 "No companies have been qualified; verify recipient fit before outreach."
        )
        risk = (
            "Generating outside the eligible slice risks writing to a structurally similar "
            "company whose actual need the product cannot support."
        )
    else:
        next_action = "Proceed with the qualified audience and licensed claims."
        risk = "No material qualification mismatch is currently known."

    if hypothesis_only:
        next_action = "Draft a product evaluation using verified facts. Treat recipient needs as unconfirmed."
        risk = "Audience demand and individual recipient fit remain unverified; this is an exploratory draft."
        contract = contract.model_copy(update={"warnings": [*contract.warnings, risk]})

    return CampaignRecommendation(
        state=state,
        readiness=readiness,
        reasons=list(dict.fromkeys(reasons)),
        eligible_subsegment=eligible,
        qualified_companies=grouped[QualificationClass.QUALIFIED],
        adjacent_companies=grouped[QualificationClass.ADJACENT],
        excluded_companies=grouped[QualificationClass.EXCLUDED],
        unverified_companies=grouped[QualificationClass.UNVERIFIED],
        # The four flat lists stay, as projections of the contract, so every
        # existing reader keeps working. They are now the narrow sets.
        allowed_claims=[item.text for item in contract.campaign_allowed_claims],
        allowed_evidence_ids=contract.allowed_evidence_ids,
        forbidden_claims=[item.text for item in contract.forbidden_claims],
        forbidden_capability_ids=list(dict.fromkeys(forbidden_capability_ids)),
        forbidden_evidence_ids=sorted(unusable_evidence),
        unresolved_objections=list(dict.fromkeys(unresolved)),
        recommended_next_action=next_action,
        override_risk=risk,
        claim_contract=contract,
    )


def _product_context(
    artifacts: KnowledgeArtifacts,
    knowledge_id: UUID,
    knowledge_version: int,
    *,
    capability_profile: ProductCapabilityProfile | None = None,
    required_capability_ids: list[str] | None = None,
    preferred_evidence_ids: list[str] | None = None,
    query: str = "",
    problem_queries: list[str] | None = None,
    compact: bool = False,
) -> str:
    # The catalogue describes the whole product. Pinning every capability's
    # references can consume (or exceed) the budget before pricing and other
    # decision facts are retrieved. Only this audience's requirements are hard
    # assignments; unrelated capabilities still compete on query relevance.
    required = set(required_capability_ids or [])
    preferred = sorted({ref.evidence_id for item in capability_profile.capabilities if item.id in required
                        for ref in item.evidence[:2]}) if capability_profile else []
    preferred.extend(item for item in (preferred_evidence_ids or [])[:12] if item in artifacts.evidence.ids)
    # PRICE also includes trials and ancillary fees. One representative of
    # that kind can therefore hide every actual plan. Anchor a small sample
    # of the offer's plans to matching ledger quotations, never to the model's
    # unsourced summary. Keep the ordinary selection cap and all conditions.
    plan_names_by_source: dict[str, list[str]] = {}
    for plan in artifacts.offer.plans[:3]:
        provenance = plan.provenance
        if provenance is None or len(fold(provenance.quote)) < 12:
            continue
        fragments = [fold(part) for part in re.split(r"\.{3}|…", provenance.quote)
                     if len(fold(part)) >= 12]
        candidates = [
            entry for entry in artifacts.evidence.entries
            if entry.kind is EvidenceKind.PRICE
            and context_of(entry).claim_scope not in {"customer_outcome", "comparison", "launch"}
            and (not provenance.source or entry.source == provenance.source)
        ]
        anchor = next((entry for entry in candidates if entry.id == provenance.evidence_id), None)
        match = anchor if anchor and contains_quote(anchor.verbatim, provenance.quote) else next(
            (entry for entry in candidates if any(fragment in fold(entry.verbatim) for fragment in fragments)),
            None,
        )
        if match is not None:
            preferred.append(match.id)
            if match.source and plan.name.strip():
                plan_names_by_source.setdefault(match.source, []).append(plan.name)
    # Keep a bounded set of additional scoped price terms from the same offer
    # source. The price and the seller's own transaction fees travel together.
    # This does not license terms for any other plan.
    price_terms = [
        entry.id for entry in artifacts.evidence.entries
        if entry.id not in preferred and entry.kind is EvidenceKind.PRICE
        and context_of(entry).claim_scope not in {"customer_outcome", "comparison", "launch"}
        and any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", entry.verbatim, re.IGNORECASE)
                for name in plan_names_by_source.get(entry.source, ()))
    ]
    preferred.extend(price_terms[:6])
    business = artifacts.business
    product_pages = product_offer_pages(
        artifacts.evidence, f"{business.what_it_does} {business.category}", query,
    )
    for page in product_pages:
        preferred.extend(page["price_evidence_ids"])
        preferred.extend(page["availability_or_purchase_evidence_ids"])
    selection = select_evidence(artifacts.evidence, query, preferred_ids=preferred, cap=24 if compact else 48,
                                problem_queries=problem_queries)
    selected_ids = selection.ledger.ids
    evidence = []
    for entry in selection.ledger.entries:
        value = value_of(entry)
        evidence.append(
            {
                **evidence_record(entry),
                "id": entry.id,
                "kind": str(entry.kind),
                "shelf": str(category_of(entry)),
                "value_band": str(value.band),
                "strength": str(entry.strength),
                "claim": entry.claim,
                "verbatim_grounding": entry.verbatim,
                "source": entry.source,
                "document_id": entry.document_id,
                "context": context_of(entry).model_dump(mode="json"),
                "user_attested": entry.user_attested,
            }
        )
    return json.dumps(
        {
            "knowledge_id": str(knowledge_id),
            "knowledge_version": knowledge_version,
            "product_identity": {
                "company_name": artifacts.business.company_name,
                "what_it_does": artifacts.business.what_it_does,
                "category": artifacts.business.category,
            },
            "selected_evidence_ledger": evidence,
            "direct_product_offer_pages": product_pages,
            "evidence_selection": selection.render_manifest(),
            "capability_catalogue_available": capability_profile is not None,
            "constraint_catalogue_available": capability_profile is not None,
            "capability_profile": (
                {
                    "capabilities": [{
                        "id": item.id, "label": item.label, "description": item.description,
                        "state": str(item.state), "aliases": item.aliases,
                        "customer_copy_visibility": str(item.customer_copy_visibility),
                        "evidence_ids": [ref.evidence_id for ref in item.evidence],
                        "unlicensed_evidence_ids": item.unlicensed_evidence_ids, "note": item.note,
                    } for item in capability_profile.capabilities
                        if not compact or item.id in required or any(
                            ref.evidence_id in selected_ids for ref in item.evidence
                        )],
                    "constraints": [item.model_dump(mode="json") for item in capability_profile.constraints],
                    "additional_claims": [item.model_dump(mode="json") for item in capability_profile.claims
                                          if item.text not in {entry.claim for entry in artifacts.evidence.entries}],
                }
                if capability_profile is not None
                else None
            ),
        },
        ensure_ascii=False,
        indent=2,
    )


def _audience_context(
    research: AudienceResearch, research_id: UUID, research_version: int
) -> str:
    return json.dumps(
        {
            "audience_research_id": str(research_id),
            "audience_research_version": research_version,
            "research": research.model_dump(mode="json"),
        },
        ensure_ascii=False,
        indent=2,
    )


def _market_context(
    positioning: PositioningMap, market_scan_id: UUID, market_scan_version: int, *, audience: str = ""
) -> str:
    return json.dumps(
        {
            "market_scan_id": str(market_scan_id),
            "market_scan_version": market_scan_version,
            "positioning_map": positioning.render_for_strategy(audience=audience),
        },
        ensure_ascii=False,
        indent=2,
    )


def _territory_for(
    evidence: Evidence, positioning: PositioningMap
) -> Territory | None:
    axis = axis_for_evidence(evidence)
    # `OTHER` is where the classifier puts what it could not place, not a
    # territory anybody competes on: its members have nothing structural in
    # common (see `claims.same_claim`). Reading a territory off it withheld every
    # unclassified fact whenever rivals also made some unclassified claim - on a
    # measured Buffer run, the official queue-reordering facts the campaign was
    # asked to explain, which left the writer paraphrasing a testimonial.
    if axis is ClaimAxis.OTHER:
        return None
    claim = Claim(text=evidence.claim, verbatim=evidence.verbatim, source=evidence.source, axis=axis,
                  **({"context": evidence.context} if evidence.context else {}))
    readings = [item for item in positioning.readings if item.axis is axis
                and any(same_claim(claim, candidate) for candidate in item.ours)]
    return readings[0].territory if len(readings) == 1 else None


def _resolved_ids(proposed: list[str], valid: set[str]) -> tuple[list[str], bool]:
    cleaned = [item for item in dict.fromkeys(proposed) if item in valid]
    return cleaned, cleaned != proposed


def _catalog_ids(
    proposed: list[str], catalogue: set[str] | None
) -> tuple[list[str], bool]:
    if catalogue is None:
        return [], bool(proposed)
    return _resolved_ids(proposed, catalogue)


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WHITESPACE = re.compile(r"\s+")
_CTA = re.compile(
    r"\b(?:click|reply|book|schedule|sign\s*up|start\s+(?:now|today|a\s+trial)|"
    r"try\s+(?:it|this)|learn\s+more|buy\s+now)\b",
    re.IGNORECASE,
)


def _short_sentence(value: str, limit: int = 240) -> tuple[str, bool]:
    original = value
    text = _WHITESPACE.sub(" ", value).strip().strip('"“”')
    parts = _SENTENCE_SPLIT.split(text, maxsplit=1)
    if parts:
        text = parts[0]
    # Keep a complete first sentence: cutting at a word boundary can remove a
    # condition or turn "does not establish ..." into a different assertion.
    # Reject pathological output instead of manufacturing an unfinished claim.
    if len(text) > max(limit, 1200):
        return "", True
    if text and text[-1] not in ".!?":
        text += "."
    return text, text != original.strip()


def _orientation(value: str, ledger: EvidenceLedger) -> tuple[str, bool]:
    orientation, changed = _short_sentence(value)
    if not orientation:
        return "", changed
    if _CTA.search(orientation) or EvidenceIndex(ledger).unsupported(orientation):
        return "", True
    return orientation, changed
