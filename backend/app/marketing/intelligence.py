"""The bounded audience intelligence one campaign may carry into strategy.

Audience research and relevance dossiers are durable market artifacts.  A
campaign reads them; it never creates or refreshes them.  This module is the
adapter between those artifacts and the deliberately older, smaller campaign
types: it resolves one selected audience, renders only the verified facts the
Strategist needs, and makes the few mechanical dossier rules deterministic.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from app.knowledge.artifacts import (
    Fact,
    Grounding,
    KnowledgeArtifacts,
    Objection,
    Provenance,
    Segment,
)
from app.knowledge.ledger import EvidenceLedger, EvidenceStrength, context_of
from app.market.audience_research import (
    AudienceProblem,
    AudienceResearch,
    BuyerPhrase,
    EvidenceReference,
    ReportedMethod,
    SourcedObservation,
    interpretation_reversal,
    review_research_interpretations,
)
from app.market.qualification import CompanyQualification, SignalGrounding
from app.market.relevance import (
    CampaignReadiness,
    ClaimContract,
    ContractClaim,
    DossierState,
    FitVerdict,
    RecommendationState,
    RelevanceBand,
    RelevanceDossier,
    RelevanceStatus,
    claim_identity,
)
from app.marketing.briefs import BuyerSwitchContext, BuyerTrigger
from app.models.market import AudienceResearchRow

_WORD_RE = re.compile(r"[a-z0-9]+")
_GENERIC_AUDIENCE_WORDS = frozenset(
    {
        "audience",
        "business",
        "businesses",
        "buyer",
        "buyers",
        "company",
        "companies",
        "customer",
        "customers",
        "developer",
        "developers",
        "people",
        "person",
        "professional",
        "professionals",
        "team",
        "teams",
        "user",
        "users",
        "with",
        "who",
        "that",
        "their",
    }
)

MAX_RESEARCH_PROBLEMS = 12
MAX_RESEARCH_OBSERVATIONS = 8
MAX_BUYER_PHRASES = 12
MAX_DOSSIER_RANKINGS = 30
MAX_DOSSIER_OBJECTIONS = 12
MAX_VALIDATION_WARNINGS = 20


class AudienceResolution(StrEnum):
    LOADED = "audience_research_loaded"
    MISSING = "audience_research_missing"
    AMBIGUOUS = "audience_research_ambiguous"


class DossierPosture(StrEnum):
    CURRENT = "current"
    STALE = "stale"
    MISSING = "missing"


class IntelligenceObservation(BaseModel):
    text: str
    grounding: str
    evidence: list[EvidenceReference] = Field(default_factory=list)
    inference_basis: str = ""


class IntelligenceProblem(BaseModel):
    id: str
    statement: str
    grounding: str
    evidence: list[EvidenceReference] = Field(default_factory=list)
    corroboration: int = 0
    cost: str = ""
    review_notes: list[str] = Field(default_factory=list)
    current_method: ReportedMethod | None = None


class IntelligencePhrase(BaseModel):
    text: str
    kind: str


class IntelligenceRanking(BaseModel):
    evidence_id: str
    band: RelevanceBand
    why: str = ""
    problem_ids: list[str] = Field(default_factory=list)


class IntelligenceFit(BaseModel):
    problem_id: str
    verdict: FitVerdict
    evidence_ids: list[str] = Field(default_factory=list)
    blocked_by: list[str] = Field(default_factory=list)
    caveat: str = ""
    why: str = ""
    materiality_basis: str = ""


class IntelligenceSilence(BaseModel):
    problem_id: str
    reason: str
    question: str = ""


class CampaignIntelligenceTrace(BaseModel):
    selected_audience: str
    audience_resolution_status: AudienceResolution
    audience_research_id: UUID | None = None
    audience_research_version: int | None = None
    dossier_status: DossierPosture = DossierPosture.MISSING
    dossier_id: UUID | None = None
    dossier_version: int | None = None
    dossier_schema_version: int = 1
    stale_reasons: list[str] = Field(default_factory=list)
    legacy_fallback_used: bool = True
    qualified_subsegment: str = ""
    withhold_evidence_selected: list[str] = Field(default_factory=list)
    partial_caveats_injected: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)

    def warn(self, warning: str) -> None:
        warning = _compact(warning)
        if (
            warning
            and warning not in self.validation_warnings
            and len(self.validation_warnings) < MAX_VALIDATION_WARNINGS
        ):
            self.validation_warnings.append(warning)


class CampaignIntelligence(BaseModel):
    """The selected audience, discovery hypotheses and verified context."""

    selected_audience: str
    first_email_scope_applied: bool = False
    selected_need: str = ""
    situation: IntelligenceObservation | None = None
    problems: list[IntelligenceProblem] = Field(default_factory=list)
    incumbent_behaviour: list[IntelligenceObservation] = Field(default_factory=list)
    triggers: list[IntelligenceObservation] = Field(default_factory=list)
    desired_outcomes: list[IntelligenceObservation] = Field(default_factory=list)
    sophistication: str = ""
    buyer_phrases: list[IntelligencePhrase] = Field(default_factory=list)
    signals: list[IntelligenceObservation] = Field(default_factory=list)
    where: list[IntelligenceObservation] = Field(default_factory=list)
    orientation: str = ""
    ranked_evidence: list[IntelligenceRanking] = Field(default_factory=list)
    problem_fits: list[IntelligenceFit] = Field(default_factory=list)
    objections: list[Objection] = Field(default_factory=list)
    silences: list[IntelligenceSilence] = Field(default_factory=list)
    recommendation_state: RecommendationState | None = None
    readiness: CampaignReadiness | None = None
    recommendation_reasons: list[str] = Field(default_factory=list)
    eligible_subsegment: str = ""
    scope_constraints: list[str] = Field(default_factory=list)
    scope_workflow_steps: list[str] = Field(default_factory=list)
    purchase_condition_evidence_ids: list[str] = Field(default_factory=list)
    recommended_next_action: str = ""
    allowed_claims: list[str] = Field(default_factory=list)
    allowed_evidence_ids: list[str] = Field(default_factory=list)
    forbidden_claims: list[str] = Field(default_factory=list)
    forbidden_capability_ids: list[str] = Field(default_factory=list)
    forbidden_evidence_ids: list[str] = Field(default_factory=list)
    #: True, and deliberately unspent here. Carried so the operator can audit
    #: the choice; never rendered to the writer as usable material.
    withheld_claims: list[str] = Field(default_factory=list)
    #: `None` for a legacy dossier that predates the contract.
    claim_contract: ClaimContract | None = None
    selected_company_name: str = ""
    selected_company_url: str = ""
    selected_company_qualification: CompanyQualification | None = None
    trace: CampaignIntelligenceTrace

    @property
    def research_loaded(self) -> bool:
        return self.trace.audience_resolution_status is AudienceResolution.LOADED

    @property
    def dossier_current(self) -> bool:
        return self.trace.dossier_status is DossierPosture.CURRENT

    def buyer_triggers(self) -> dict[str, BuyerTrigger]:
        if not self.research_loaded or not self.dossier_current:
            return {}
        return {
            f"T{index}": BuyerTrigger(
                text=item.text,
                source_quotes={
                    f"audience:{ref.source_id}:{number}": ref.quote
                    for number, ref in enumerate(item.evidence, start=1)
                },
                qualification=item.inference_basis,
            )
            for index, item in enumerate(self.triggers, start=1)
            if item.grounding == Grounding.GROUNDED
            and any(ref.quote.strip() for ref in item.evidence)
            and "Review required" not in item.inference_basis
            and "Historical sources" not in item.inference_basis
        }

    def switch_context_for(self, problem_ids: list[str], evidence_ids: list[str]) -> BuyerSwitchContext | None:
        if not self.research_loaded or not self.dossier_current or len(problem_ids) != 1:
            return None
        problem = next((item for item in self.problems if item.id == problem_ids[0]), None)
        if problem is None or problem.grounding != Grounding.GROUNDED or problem.current_method is None:
            return None
        friction = next((ref for ref in problem.evidence if ref.source_id == problem.current_method.use.source_id
                         and ref.quote.strip()), None)
        if friction is None:
            return None
        supporting = set(evidence_ids) & set(self.allowed_evidence_ids) - set(self.forbidden_evidence_ids)
        if not any(
            fit.problem_id == problem.id and not fit.blocked_by
            and fit.verdict in {FitVerdict.ADDRESSED, FitVerdict.SOLVED}
            and supporting.intersection(fit.evidence_ids)
            for fit in self.problem_fits
        ):
            return None
        return BuyerSwitchContext(
            current_method=problem.current_method, reported_friction=problem.statement, friction_evidence=friction,
        )

    def render_for_strategy(self) -> str:
        """Compact and deterministic; source pages and the full ledger stay out."""
        lines = [
            "Source authority (highest first):",
            "1. Complete Evidence Ledger: final authority on every product claim.",
            "2. Current Relevance Dossier: ranking and product/problem fit judgment.",
            "3. Verified Audience Research: sourced observations about relevant market members.",
            "4. Positioning Map: authority on current market territory.",
            "5. Discovery map: hypotheses and fallback only.",
            "6. Compiled stated audience: the company's view and final fallback.",
            "",
            f"Selected audience: {self.selected_audience}",
            f"Audience resolution: {self.trace.audience_resolution_status}",
        ]
        if self.selected_need:
            lines.extend([
                ("Documented-use scope for this request: " if self.first_email_scope_applied
                 else "Discovery job hypothesis (not an additional campaign requirement): ") + self.selected_need,
                (
                    "The user's request and the qualified campaign scope govern this draft. "
                    "The automatically mapped audience remains a hypothesis, not a promise of every desired outcome. "
                    if self.first_email_scope_applied else
                    "The exact selected audience above supplies the target constraints. This "
                    "mapped hypothesis may mix a desired result with suggested methods. Those "
                    "methods are optional, not user instructions or proof of buyer needs. Choose "
                    "a supported approach from research and licensed product facts, preserving "
                    "the selected audience's stated job or format. Do not infer recipient history, "
                    "deadlines, tools or likely results."
                ),
            ])
        if not self.research_loaded:
            if self.trace.audience_resolution_status is AudienceResolution.AMBIGUOUS:
                lines.append(
                    "More than one researched audience matched. Use discovery and compiled "
                    "audience material; do not borrow from any research row."
                )
            else:
                lines.append(
                    "No matching verified research exists. Use discovery and compiled audience "
                    "material exactly as the fallback."
                )
            return "\n".join(lines)

        lines.extend(
            [
                (
                    "Audience Research: "
                    f"{self.trace.audience_research_id} v{self.trace.audience_research_version}"
                ),
                f"Researched situation: {self.situation.model_dump_json() if self.situation else 'not established'}",
                f"Observed sophistication: {self.sophistication or 'not established'}",
            ]
        )
        _render_observations(lines, "Incumbent behaviour", self.incumbent_behaviour)
        _render_observations(lines, "Verified triggers", self.triggers)
        if triggers := self.buyer_triggers():
            lines.append("Source-backed trigger choices for acquisition (use the ID if it motivates this offer):")
            lines.extend(f"- [{id_}] {trigger.text}" for id_, trigger in triggers.items())
        _render_observations(lines, "Desired outcomes", self.desired_outcomes)
        if self.problems:
            lines.append("Verified problems (felt_need must come from one of these):")
            lines.extend(
                f"- [{item.id}] {item.statement} "
                f"(grounding={item.grounding}, corroboration={item.corroboration}"
                + (f", cost={item.cost}" if item.cost else "")
                + (f"; limits={'; '.join(item.review_notes)}" if item.review_notes else "")
                + f"; source references={item.evidence})"
                for item in self.problems
            )
        if self.buyer_phrases:
            lines.append(
                "Buyer vocabulary (word choice only; never present these as attributed product "
                "quotations):"
            )
            lines.extend(f"- ({item.kind}) {item.text}" for item in self.buyer_phrases)
        _render_observations(lines, "Observable signals", self.signals)
        _render_observations(lines, "Where this audience is found", self.where)

        lines.extend(
            [
                "",
                f"Relevance Dossier status: {self.trace.dossier_status}",
            ]
        )
        if self.trace.dossier_status is DossierPosture.MISSING:
            lines.append(
                "No current dossier establishes a product/problem bridge. Audience problems "
                "remain sourced context, not proof that the assigned product capability solves "
                "them. A functional announcement or activation may proceed without a pain "
                "or failing alternative. Preserve the facts and keep that limit explicit."
            )
            return "\n".join(lines)
        lines.append(f"Dossier: {self.trace.dossier_id} v{self.trace.dossier_version}")
        if self.recommendation_state is not None:
            # One label. `readiness` is the same fact under a second name, and
            # printing both taught the reader there were two verdicts to weigh.
            lines.append(f"Campaign recommendation: {self.recommendation_state}")
            lines.extend(f"- {item}" for item in self.recommendation_reasons)
            if self.dossier_current and self.eligible_subsegment:
                lines.append("Qualified campaign scope: " + self.eligible_subsegment)
                lines.append(
                    "The selected map audience may be broader. Keep the argument and reader "
                    "inside this qualified slice; do not present its fit as established for "
                    "every member of the broader audience."
                )
            if self.dossier_current and self.recommended_next_action:
                lines.append("Recommended next action: " + self.recommended_next_action)
            if self.dossier_current and self.scope_constraints:
                lines.append("Required scope and documented setup:")
                lines.extend("- " + item for item in self.scope_constraints)
            if self.dossier_current and self.scope_workflow_steps:
                lines.append("Workflow considered by the dossier. Choose the steps relevant to the "
                             "email; verify independently what is available through the chosen CTA.")
                lines.extend("- " + item for item in self.scope_workflow_steps)
            lines.append(
                "The claims below are the complete set of product facts this campaign may "
                "assert. Anything not listed is unavailable to you, however true it is "
                "elsewhere in the product's knowledge."
            )
            if self.allowed_claims:
                lines.append("Campaign-safe product claims:")
                lines.extend(f"- {item}" for item in self.allowed_claims)
                lines.append(
                    "This set includes verified supporting details, not only priority "
                    "arguments. Use ranked evidence to choose the focus; use other licensed "
                    "facts only to explain its mechanism, prerequisites or offer limits. "
                    "An available feature does not establish a buyer outcome."
                )
            else:
                lines.append(
                    "Campaign-safe product claims: none. Do not assert a product fact."
                )
            if self.forbidden_claims:
                lines.append("Never claim any of these:")
                lines.extend(f"- {item}" for item in self.forbidden_claims)
            # `withheld_claims` is deliberately NOT rendered here. Those are
            # true, attractive facts we chose not to spend, and a list of them
            # under "do not use" is an invitation to use them. They stay on the
            # context object for the operator's audit view and go no further.

        if self.selected_company_name:
            lines.append(
                f"Selected company: {self.selected_company_name}"
                + (f" ({self.selected_company_url})" if self.selected_company_url else "")
            )
            if self.selected_company_qualification is None:
                lines.append(
                    "No company qualification is available. Write at audience or hypothesis "
                    "level; do not assert anything about this company's internal workflow."
                )
            else:
                qualification = self.selected_company_qualification
                lines.append(f"Company classification: {qualification.classification}")
                direct = [
                    item
                    for item in qualification.evidence
                    if item.grounding is SignalGrounding.DIRECT
                ]
                if direct:
                    lines.append("Direct company evidence (background, not product proof):")
                    lines.extend(
                        f"- {item.code}={item.value}: {item.quote} "
                        f"[source: {item.source_identifier or 'company site'}]"
                        for item in direct
                    )
                else:
                    lines.append(
                        "No direct company workflow evidence is available. Use audience-level "
                        "or explicitly hypothetical language."
                    )
        if self.trace.dossier_status is DossierPosture.STALE:
            lines.append(
                "STALE ADVISORY ONLY. Do not force its orientation or ranking. Stale because: "
                + ", ".join(self.trace.stale_reasons)
            )
        elif self.orientation:
            lines.append(
                "Current licensed orientation (normalization will use this): " + self.orientation
            )

        if self.ranked_evidence:
            lines.append(
                "Ranked ledger references: prefer LEAD, strengthen with SUPPORT, use CONTEXT "
                + (
                    "only to explain. Withheld references are already gone "
                    "from this list and from the claims above; there is nothing here you "
                    "have to hold back by judgment."
                    if self.v2_claim_boundary
                    else "only to explain, and normally avoid WITHHOLD. WITHHOLD remains "
                    "licensed by the complete ledger and is advisory, not deletion."
                )
            )
            lines.extend(
                f"- [{item.evidence_id}] {item.band}: {item.why}"
                + (f" (problems: {', '.join(item.problem_ids)})" if item.problem_ids else "")
                for item in self.ranked_evidence
            )
        if self.problem_fits:
            lines.append("Verified product/problem fits:")
            for fit in self.problem_fits:
                detail = f"- [{fit.problem_id}] {fit.verdict}"
                if fit.evidence_ids:
                    detail += f" via {', '.join(fit.evidence_ids)}"
                if fit.caveat:
                    detail += f"; required caveat: {fit.caveat}"
                if fit.materiality_basis:
                    detail += f"; materiality: {fit.materiality_basis}"
                lines.append(detail)
        if self.objections:
            lines.append("Segment-specific objections:")
            lines.extend(item.render() for item in self.objections)
        if self.silences:
            lines.append("Problems this campaign must not promise to solve:")
            lines.extend(
                f"- [{item.problem_id}] {item.reason}"
                + (f"; unanswered question: {item.question}" if item.question else "")
                for item in self.silences
            )
        unsupported = [
            fit.problem_id for fit in self.problem_fits if fit.verdict is FitVerdict.UNSUPPORTED
        ]
        if unsupported:
            lines.append(
                "UNSUPPORTED problems must not become product promises: "
                + ", ".join(unsupported)
            )
        if self.trace.validation_warnings:
            lines.append(
                "Validation warnings: " + "; ".join(self.trace.validation_warnings)
            )
        return "\n".join(lines)

    def problem_statement(self, problem_id: str) -> str:
        return next(
            (item.statement for item in self.problems if item.id == problem_id), ""
        )

    def normalized_felt_need(
        self, proposed: str, evidence_ids: list[str] | None = None,
        problem_ids: list[str] | None = None,
    ) -> str:
        """Keep a supported need without substituting an unrelated first problem.

        A dossier link is an interpretation, so a mismatch constrains the
        argument and is reported; it does not become a factual blocking gate.
        Empty need is valid for announcements, activation and functional copy.
        """
        if not proposed.strip() and not problem_ids:
            return ""
        if not self.dossier_current:
            self.trace.warn(
                "No current dossier establishes a link between the selected product evidence "
                "and the proposed buyer problem. The sourced problem remains available as "
                "audience context, but the argument must use the documented function without "
                "claiming to resolve it."
            )
            return ""
        supported_problems = [item for item in self.problems
                              if item.grounding in {str(Grounding.GROUNDED), str(Grounding.USER_STATED)}
                              or self._conditional_problem(item, evidence_ids or [])]
        referenced = [item for item in supported_problems if item.id in (problem_ids or [])]
        if problem_ids:
            # Explicit references select a researched premise; the wording is
            # canonicalized rather than treated as a new source assertion.
            if len(referenced) != len(set(problem_ids)):
                self.trace.warn("The proposition referenced an unknown or unsupported problem id.")
                return ""
            supported: list[str] = []
            for problem in referenced:
                linked = {item.evidence_id for item in self.ranked_evidence if problem.id in item.problem_ids}
                linked.update(id_ for fit in self.problem_fits if fit.problem_id == problem.id
                              and fit.verdict in {FitVerdict.SOLVED, FitVerdict.ADDRESSED, FitVerdict.PARTIAL}
                              for id_ in fit.evidence_ids)
                if not linked.intersection(evidence_ids or []):
                    self.trace.warn(f"Problem {problem.id} has no supported link to the assigned evidence.")
                    return ""
                supported.append(problem.statement)
            return " ".join(supported)
        matched = _one_text_match(proposed, [item.statement for item in supported_problems])
        if not matched and evidence_ids and self.dossier_current:
            linked_problems = {problem_id for item in self.ranked_evidence
                               if item.evidence_id in evidence_ids for problem_id in item.problem_ids}
            linked_problems.update(fit.problem_id for fit in self.problem_fits
                                   if set(fit.evidence_ids).intersection(evidence_ids)
                                   and fit.verdict in {FitVerdict.SOLVED, FitVerdict.ADDRESSED, FitVerdict.PARTIAL})
            candidates = [item for item in supported_problems if item.id in linked_problems]
            if len(candidates) == 1:
                matched = candidates[0].statement
                self.trace.warn("The proposed buyer problem was replaced by the single researched problem linked to the selected product evidence: " + matched)
        if not matched:
            self.trace.warn("The proposed buyer problem was not established by the selected audience research; no substitute pain was inserted.")
            return ""
        problem = next(item for item in self.problems if item.statement == matched)
        if evidence_ids is not None:
            linked = {item.evidence_id for item in self.ranked_evidence if problem.id in item.problem_ids}
            for fit in self.problem_fits:
                if fit.problem_id == problem.id and fit.verdict in {FitVerdict.SOLVED, FitVerdict.ADDRESSED, FitVerdict.PARTIAL}:
                    linked.update(fit.evidence_ids)
            if not linked.intersection(evidence_ids):
                self.trace.warn("The selected product evidence has no dossier link to the proposed buyer problem; describe the supported function without promising to solve that problem.")
                return ""
        return matched

    def normalized_status_quo(self, proposed: str) -> str:
        choices = [item.text for item in self.incumbent_behaviour
                   if item.grounding in {str(Grounding.GROUNDED), str(Grounding.USER_STATED)}]
        if not proposed.strip():
            return ""
        matched = _one_text_match(proposed, choices)
        if not matched:
            self.trace.warn("The proposed current alternative was not established by audience research; it remains unknown.")
        return matched

    def _conditional_problem(self, problem: IntelligenceProblem, evidence_ids: list[str]) -> bool:
        """An inferred audience need is a conditional angle, never a buyer fact."""
        if (not self.dossier_current or not self.v2_claim_boundary
                or problem.grounding != str(Grounding.INFERRED)
                or not problem.evidence
                or interpretation_reversal(problem.statement, problem.evidence)):
            return False
        licensed = (set(evidence_ids) & set(self.allowed_evidence_ids)
                    - set(self.forbidden_evidence_ids))
        return any(
            fit.problem_id == problem.id
            and fit.verdict in {FitVerdict.ADDRESSED, FitVerdict.PARTIAL, FitVerdict.SOLVED}
            and bool(licensed.intersection(fit.evidence_ids))
            and (fit.verdict is not FitVerdict.PARTIAL or bool(fit.caveat))
            for fit in self.problem_fits
        )

    def validate_against(self, ledger: EvidenceLedger) -> None:
        """Recheck every dossier reference at the campaign boundary."""
        valid_evidence = ledger.ids
        self.allowed_evidence_ids = [
            item for item in self.allowed_evidence_ids if item in valid_evidence
        ]
        self.forbidden_evidence_ids = [
            item for item in self.forbidden_evidence_ids if item in valid_evidence
        ]
        usable_evidence = (
            valid_evidence - set(self.forbidden_evidence_ids)
            if self.v2_claim_boundary
            else valid_evidence
        )
        if self.claim_contract is not None:
            # A campaign-safe claim needs *every* id it rests on to still be
            # usable. Partial survival is what let a claim outlive the evidence
            # that licensed it.
            safe = [
                item
                for item in self.claim_contract.campaign_allowed_claims
                if item.evidence_ids and set(item.evidence_ids) <= usable_evidence
            ]
            dropped = len(self.claim_contract.campaign_allowed_claims) - len(safe)
            if dropped:
                self.trace.warn(
                    f"Dropped {dropped} campaign-safe claim(s) whose evidence no longer "
                    "licenses them."
                )
            self.claim_contract = self.claim_contract.model_copy(
                update={"campaign_allowed_claims": safe}
            )
            self.allowed_claims = [item.text for item in safe]
            self.allowed_evidence_ids = self.claim_contract.allowed_evidence_ids

        valid_problems = {item.id for item in self.problems}
        rankings: list[IntelligenceRanking] = []
        for item in self.ranked_evidence:
            if item.evidence_id not in usable_evidence:
                self.trace.warn(
                    f"Ignored unavailable dossier ranking {item.evidence_id}."
                )
                continue
            problem_ids = [id_ for id_ in item.problem_ids if id_ in valid_problems]
            if len(problem_ids) != len(item.problem_ids):
                self.trace.warn(
                    f"Ignored unknown problem references on ranking {item.evidence_id}."
                )
            item.problem_ids = problem_ids
            rankings.append(item)
        self.ranked_evidence = rankings

        fits: list[IntelligenceFit] = []
        for fit in self.problem_fits:
            if fit.problem_id not in valid_problems:
                self.trace.warn(
                    f"Ignored dossier fit with unknown problem id {fit.problem_id}."
                )
                continue
            if (
                not self.v2_claim_boundary
                and fit.verdict in {FitVerdict.ADDRESSED, FitVerdict.OFF_LIMITS}
            ):
                self.trace.warn(
                    f"Ignored unavailable {fit.verdict} fit for problem {fit.problem_id}."
                )
                continue
            evidence_ids = [id_ for id_ in fit.evidence_ids if id_ in usable_evidence]
            if len(evidence_ids) != len(fit.evidence_ids):
                self.trace.warn(
                    f"Ignored unknown evidence references on fit {fit.problem_id}."
                )
            fit.evidence_ids = evidence_ids
            if fit.verdict in {FitVerdict.UNSUPPORTED, FitVerdict.OFF_LIMITS}:
                fit.evidence_ids = []
            if fit.verdict in {FitVerdict.SOLVED, FitVerdict.ADDRESSED} and not fit.evidence_ids:
                self.trace.warn(
                    f"Ignored {fit.verdict} fit for {fit.problem_id} without licensed evidence."
                )
                continue
            if fit.verdict is FitVerdict.PARTIAL and (
                not fit.evidence_ids or not fit.caveat
            ):
                self.trace.warn(
                    f"Ignored PARTIAL fit for {fit.problem_id} without evidence and caveat."
                )
                continue
            fits.append(fit)
        self.problem_fits = fits

        objections: list[Objection] = []
        for objection in self.objections:
            ids = [id_ for id_ in objection.evidence_ids if id_ in usable_evidence]
            if len(ids) != len(objection.evidence_ids):
                self.trace.warn(
                    f"Ignored unknown evidence references on objection "
                    f"{objection.objection!r}."
                )
            objections.append(
                objection.model_copy(
                    update={"evidence_ids": ids, "answer": objection.answer if ids else ""}
                )
            )
        self.objections = objections
        silences: list[IntelligenceSilence] = []
        for silence in self.silences:
            if silence.problem_id not in valid_problems:
                self.trace.warn(
                    f"Ignored dossier silence with unknown problem id {silence.problem_id}."
                )
                continue
            silences.append(silence)
        self.silences = silences

    def constraints_for(self, evidence_ids: list[str], ledger: EvidenceLedger) -> list[str]:
        """Safety constraints mechanically implied by selected, still-licensed ids."""
        selected = set(evidence_ids) & ledger.ids
        caveats: list[str] = list(self.scope_constraints)
        for problem in self.problems:
            if self._conditional_problem(problem, list(selected)):
                caveats.append(
                    f"Problem {problem.id} is an inferred audience hypothesis: {problem.statement} "
                    "Use it only conditionally (if this is relevant to the reader), not as a "
                    "known current pain, behavior or outcome of the recipient. Product fit "
                    "does not establish current demand or a demonstrated customer outcome."
                )
                caveats.extend(problem.review_notes)
        for fit in self.problem_fits:
            valid_ids = set(fit.evidence_ids) & ledger.ids
            if (
                fit.verdict in {FitVerdict.PARTIAL, FitVerdict.ADDRESSED, FitVerdict.SOLVED}
                and fit.caveat
                and selected & valid_ids
            ):
                caveats.append(fit.caveat)
        return _distinct(caveats)

    def selected_withhold(self, evidence_ids: list[str], ledger: EvidenceLedger) -> list[str]:
        valid = set(evidence_ids) & ledger.ids
        return _distinct(
            [
                item.evidence_id
                for item in self.ranked_evidence
                if item.band is RelevanceBand.WITHHOLD and item.evidence_id in valid
            ]
        )

    @property
    def v2_claim_boundary(self) -> bool:
        return self.trace.dossier_schema_version >= 2 and self.recommendation_state is not None

    def admit_automatically_recovered(self, ledger: EvidenceLedger) -> None:
        """Add verified recovery facts to an older dossier's claim boundary.

        A relevance dossier is a snapshot of the ledger that existed when it
        was built. Automatic material recovery enlarges that ledger after a
        critic names a campaign-critical gap. Without this bridge, the facts
        are shown to the Strategist and then removed during normalization.
        """
        if not self.v2_claim_boundary:
            return
        forbidden = set(self.forbidden_evidence_ids)
        recovered = [
            entry
            for entry in ledger.entries
            if re.fullmatch(r"R\d+", entry.id)
            and entry.id not in forbidden
            and entry.strength is EvidenceStrength.STRONG
            and entry.source.startswith(("https://", "http://"))
        ]
        if not recovered:
            return

        if self.claim_contract is not None:
            known = self.claim_contract.allowed_ids
            additions = [
                ContractClaim(
                    id=claim_identity(entry.claim, [entry.id]),
                    text=entry.claim,
                    evidence_ids=[entry.id],
                    reason=(
                        "Automatically recovered from an official source after the "
                        "campaign critic identified a missing-material gap."
                    ),
                )
                for entry in recovered
                if claim_identity(entry.claim, [entry.id]) not in known
            ]
            if additions:
                self.claim_contract = self.claim_contract.model_copy(
                    update={
                        "verified_product_claims": [
                            *self.claim_contract.verified_product_claims,
                            *additions,
                        ],
                        "campaign_allowed_claims": [
                            *self.claim_contract.campaign_allowed_claims,
                            *additions,
                        ],
                    }
                )
                self.allowed_claims = [
                    item.text for item in self.claim_contract.campaign_allowed_claims
                ]
                self.allowed_evidence_ids = self.claim_contract.allowed_evidence_ids
        else:
            self.allowed_claims = list(
                dict.fromkeys([*self.allowed_claims, *(entry.claim for entry in recovered)])
            )
            self.allowed_evidence_ids = list(
                dict.fromkeys(
                    [*self.allowed_evidence_ids, *(entry.id for entry in recovered)]
                )
            )


@dataclass(frozen=True)
class CampaignIntelligenceBundle:
    artifacts: KnowledgeArtifacts
    context: CampaignIntelligence


@dataclass(frozen=True)
class AudienceResearchMatch:
    status: AudienceResolution
    row: AudienceResearchRow | None = None
    research: AudienceResearch | None = None


def resolve_audience_research(
    selected_audience: str, rows: list[AudienceResearchRow]
) -> AudienceResearchMatch:
    """Exact normalized identity first; forgiving containment only when unique."""
    wanted = _audience_key(selected_audience)
    if not wanted:
        return AudienceResearchMatch(status=AudienceResolution.MISSING)

    parsed: list[tuple[AudienceResearchRow, AudienceResearch]] = []
    for row in rows:
        try:
            parsed.append((row, review_research_interpretations(AudienceResearch.model_validate(row.payload))))
        except ValidationError:
            continue

    exact = [(row, research) for row, research in parsed if row.audience_key == wanted]
    if len(exact) == 1:
        return AudienceResearchMatch(
            status=AudienceResolution.LOADED, row=exact[0][0], research=exact[0][1]
        )
    if len(exact) > 1:
        return AudienceResearchMatch(status=AudienceResolution.AMBIGUOUS)

    candidates = [
        (row, research)
        for row, research in parsed
        if _forgiving_audience_match(wanted, row.audience_key)
    ]
    if len(candidates) == 1:
        return AudienceResearchMatch(
            status=AudienceResolution.LOADED,
            row=candidates[0][0],
            research=candidates[0][1],
        )
    return AudienceResearchMatch(
        status=(
            AudienceResolution.AMBIGUOUS if len(candidates) > 1 else AudienceResolution.MISSING
        )
    )


def build_campaign_intelligence(
    *,
    selected_audience: str,
    match: AudienceResearchMatch,
    dossier_status: RelevanceStatus | None,
    ledger: EvidenceLedger,
    selected_need: str = "",
    campaign_request: str = "",
) -> CampaignIntelligence:
    trace = CampaignIntelligenceTrace(
        selected_audience=selected_audience,
        audience_resolution_status=match.status,
    )
    if match.row is None or match.research is None:
        return CampaignIntelligence(
            selected_audience=selected_audience, selected_need=selected_need, trace=trace
        )

    research = review_research_interpretations(match.research)
    trace.audience_research_id = match.row.id
    trace.audience_research_version = match.row.version
    context = CampaignIntelligence(
        selected_audience=selected_audience,
        selected_need=selected_need,
        situation=_observation(research.situation),
        problems=[_problem(item) for item in research.problems[:MAX_RESEARCH_PROBLEMS]],
        incumbent_behaviour=_observations(research.incumbent_behaviour),
        triggers=_observations(research.triggers),
        desired_outcomes=_observations(research.desired_outcomes),
        sophistication=str(research.sophistication or ""),
        buyer_phrases=[_phrase(item) for item in research.buyer_phrases[:MAX_BUYER_PHRASES]],
        signals=_observations(research.signals),
        where=_observations(research.where),
        trace=trace,
    )
    for warning in research.interpretation_warnings:
        trace.warn(warning)
    if dossier_status is None or dossier_status.dossier is None:
        return context

    trace.dossier_status = (
        DossierPosture.CURRENT
        if dossier_status.status is DossierState.CURRENT
        else DossierPosture.STALE
    )
    trace.dossier_id = dossier_status.dossier_id
    trace.dossier_version = dossier_status.generation_version
    trace.stale_reasons = list(dossier_status.stale_reasons)
    trace.legacy_fallback_used = trace.dossier_status is not DossierPosture.CURRENT
    dossier = dossier_status.dossier
    trace.dossier_schema_version = dossier.schema_version
    if {"knowledge_changed", "interpretation_changed"}.intersection(trace.stale_reasons):
        # Recompilation can renumber every ledger id. A dossier's old claim
        # contract would then license or reject entirely different facts.
        trace.warn("Ignored stale dossier claims and rankings after knowledge or interpretation changed.")
        return context
    _add_dossier(context, dossier, ledger, campaign_request=campaign_request)
    context.admit_automatically_recovered(ledger)
    return context


def adapt_researched_audience(
    artifacts: KnowledgeArtifacts,
    research: AudienceResearch,
    context: CampaignIntelligence,
) -> KnowledgeArtifacts:
    """Replace only the selected primary segment and keep every legacy fallback."""
    merged = artifacts.model_copy(deep=True)
    base = _selected_segment(merged, context.trace.selected_audience, research.audience_name)
    desired = _best_observation(research.desired_outcomes)
    trigger = "; ".join(_distinct([item.text for item in research.triggers])[:3])
    situation = research.situation.text if research.situation else base.situation
    segment = Segment(
        name=context.trace.selected_audience or research.audience_name,
        situation=situation,
        situation_grounding=research.situation.grounding if research.situation else base.situation_grounding,
        situation_provenance=[_provenance(ref, research) for ref in research.situation.evidence] if research.situation else base.situation_provenance,
        job_to_be_done=(context.selected_need if context.first_email_scope_applied
                        else desired.text if desired is not None else base.job_to_be_done),
        trigger=trigger or base.trigger,
        sophistication=research.sophistication or base.sophistication,
        pains=[_problem_fact(item, research) for item in research.problems],
    )
    remove = {
        _audience_key(context.trace.selected_audience),
        _audience_key(research.audience_name),
        _audience_key(base.name),
    }
    merged.audience.segments = [
        item for item in merged.audience.segments if _audience_key(item.name) not in remove
    ]
    merged.audience.segments.insert(0, segment)
    if context.dossier_current:
        _merge_objections(merged, context.objections)
    return merged


def attach_selected_dossier_objection(
    artifacts: KnowledgeArtifacts,
    context: CampaignIntelligence,
    selected_objections: list[str],
) -> None:
    """Give the unchanged Writer the answer for only objections the brief chose."""
    if context.dossier_current:
        return
    chosen: list[Objection] = []
    for proposed in selected_objections:
        match = _matching_objection(proposed, context.objections)
        if match is not None:
            chosen.append(match)
    _merge_objections(artifacts, chosen)


def _add_dossier(
    context: CampaignIntelligence, dossier: RelevanceDossier, ledger: EvidenceLedger,
    *, campaign_request: str = "",
) -> None:
    valid_evidence = ledger.ids
    valid_problems = {item.id for item in context.problems}
    context.orientation = _compact(dossier.orientation)
    context.trace.validation_warnings = _distinct([
        *context.trace.validation_warnings, *dossier.validation_warnings,
    ])[
        :MAX_VALIDATION_WARNINGS
    ]
    if dossier.schema_version >= 2 and dossier.recommendation is not None:
        from app.market.relevance import recommendation_for_request

        recommendation = (recommendation_for_request(dossier, campaign_request)
                          if context.dossier_current else dossier.recommendation)
        scoped = recommendation is not dossier.recommendation and context.dossier_current
        context.recommendation_state = recommendation.state
        context.readiness = recommendation.readiness
        context.recommendation_reasons = list(recommendation.reasons)
        if context.dossier_current:
            context.eligible_subsegment = recommendation.eligible_subsegment.strip()
            if scoped and dossier.first_email_scope is not None:
                context.first_email_scope_applied = True
                scope = dossier.first_email_scope
                context.selected_need = scope.workflow
                need = dossier.defining_need_fit
                context.scope_workflow_steps = list(scope.setup_conditions)
                context.scope_constraints = _distinct([
                    *("Do not promise: " + text for text in scope.excluded_promises),
                    *(["Not established: " + text for text in need.unverified_requirements] if need else []),
                    "This is a documented-use draft, not proof of the broader audience hypothesis or recipient fit.",
                ])
            elif dossier.defining_need_fit is not None:
                need = dossier.defining_need_fit
                context.scope_constraints = _distinct([
                    *(["Restrict this campaign to " + need.supported_alternative + "."]
                      if need.supported_alternative else []),
                    *need.setup_conditions,
                    *([need.caveat] if need.caveat else []),
                ])
            context.recommended_next_action = recommendation.recommended_next_action.strip()
            if recommendation.state is RecommendationState.RECOMMENDED_NARROW:
                context.trace.qualified_subsegment = context.eligible_subsegment
        context.allowed_claims = list(recommendation.allowed_claims)
        context.allowed_evidence_ids = list(recommendation.allowed_evidence_ids)
        context.forbidden_claims = list(recommendation.forbidden_claims)
        context.forbidden_capability_ids = list(
            recommendation.forbidden_capability_ids
        )
        context.forbidden_evidence_ids = list(recommendation.forbidden_evidence_ids)
        if context.dossier_current:
            conditions = list(dossier.defining_need_fit.setup_conditions) if dossier.defining_need_fit else []
            if context.first_email_scope_applied:
                conditions.extend(context.scope_workflow_steps)
            refs = set(re.findall(r"\b[A-Z]+\d+\b", " ".join(conditions)))
            licensed = refs & set(context.allowed_evidence_ids) - set(context.forbidden_evidence_ids)
            context.purchase_condition_evidence_ids = [
                saved.id for saved in dossier.evidence if saved.id in licensed
                and (entry := ledger.get(saved.id)) is not None
                and (entry.verbatim, entry.source) == (saved.verbatim, saved.source)
                and entry.verbatim.strip() and entry.source.strip()
                and (terms := context_of(entry)).claim_scope == "offer"
                and terms.verification == "quote_verified_in_material"
                and terms.source_kind in {"official_documentation", "vendor_statement"}
            ]
        context.claim_contract = recommendation.claim_contract
        if recommendation.claim_contract is None:
            # A V2 dossier persisted before the contract existed. Its two lists
            # were built independently and can overlap, so tighten them here
            # rather than hand a writer a claim its own dossier forbids.
            forbidden = set(context.forbidden_claims)
            kept = [item for item in context.allowed_claims if item not in forbidden]
            if len(kept) != len(context.allowed_claims):
                context.trace.warn(
                    "Legacy dossier allowed a claim it also forbids; forbidden won."
                )
            context.allowed_claims = kept
        else:
            context.withheld_claims = [
                item.text for item in recommendation.claim_contract.withheld_claims
            ]

    for item in dossier.ranked_relevance[:MAX_DOSSIER_RANKINGS]:
        if item.evidence_id not in valid_evidence:
            context.trace.warn(
                f"Ignored dossier ranking with unknown evidence id {item.evidence_id}."
            )
            continue
        context.ranked_evidence.append(
            IntelligenceRanking(
                evidence_id=item.evidence_id,
                band=item.band,
                why=_compact(item.why),
                problem_ids=[id_ for id_ in item.problem_ids if id_ in valid_problems],
            )
        )

    for fit in dossier.problem_fits[:MAX_RESEARCH_PROBLEMS]:
        if fit.problem_id not in valid_problems:
            context.trace.warn(
                f"Ignored dossier fit with unknown problem id {fit.problem_id}."
            )
            continue
        if (
            not context.v2_claim_boundary
            and fit.verdict in {FitVerdict.ADDRESSED, FitVerdict.OFF_LIMITS}
        ):
            context.trace.warn(
                f"Ignored unavailable {fit.verdict} fit for problem {fit.problem_id}."
            )
            continue
        evidence_ids = [id_ for id_ in fit.evidence_ids if id_ in valid_evidence]
        if len(evidence_ids) != len(fit.evidence_ids):
            context.trace.warn(
                f"Ignored unknown evidence references on fit {fit.problem_id}."
            )
        if fit.verdict is FitVerdict.UNSUPPORTED:
            evidence_ids = []
        if fit.verdict is FitVerdict.SOLVED and not evidence_ids:
            context.trace.warn(
                f"Ignored SOLVED fit for {fit.problem_id} without licensed evidence."
            )
            continue
        if fit.verdict is FitVerdict.PARTIAL and (
            not evidence_ids or not fit.caveat.strip()
        ):
            context.trace.warn(
                f"Ignored PARTIAL fit for {fit.problem_id} without evidence and caveat."
            )
            continue
        context.problem_fits.append(
            IntelligenceFit(
                problem_id=fit.problem_id,
                verdict=fit.verdict,
                evidence_ids=evidence_ids,
                blocked_by=fit.blocked_by,
                caveat=_compact(fit.caveat),
                why=_compact(fit.why),
                materiality_basis=_compact(fit.materiality_basis),
            )
        )

    for objection in dossier.segment_objections[:MAX_DOSSIER_OBJECTIONS]:
        evidence_ids = [id_ for id_ in objection.evidence_ids if id_ in valid_evidence]
        answer = _compact(objection.answer) if evidence_ids else ""
        if len(evidence_ids) != len(objection.evidence_ids):
            context.trace.warn(
                f"Ignored unknown evidence references on objection {objection.objection!r}."
            )
        context.objections.append(
            objection.model_copy(
                update={
                    "objection": _compact(objection.objection),
                    "answer": answer,
                    "evidence_ids": evidence_ids,
                }
            )
        )

    for silence in dossier.silences[:MAX_RESEARCH_PROBLEMS]:
        if silence.problem_id not in valid_problems:
            context.trace.warn(
                f"Ignored dossier silence with unknown problem id {silence.problem_id}."
            )
            continue
        context.silences.append(
            IntelligenceSilence(
                problem_id=silence.problem_id,
                reason=_compact(silence.reason),
                question=_compact(silence.question),
            )
        )


def _observation(item: SourcedObservation | None) -> IntelligenceObservation | None:
    if item is None or not item.text.strip():
        return None
    notes = re.findall(
        r"Historical sources \([^)]{0,200}\); present applicability is not corroborated\."
        r"|Publication date unknown; retrieval today does not establish current applicability\.",
        item.inference_basis,
    )
    if "Review required:" in item.inference_basis:
        notes.append("Review required: interpretation may reverse cited source meaning.")
    return IntelligenceObservation(text=_compact(item.text), grounding=str(item.grounding),
                                   evidence=item.evidence, inference_basis="; ".join(notes))


def _observations(items: list[SourcedObservation]) -> list[IntelligenceObservation]:
    return [
        found
        for item in items[:MAX_RESEARCH_OBSERVATIONS]
        if (found := _observation(item)) is not None
    ]


def _problem(item: AudienceProblem) -> IntelligenceProblem:
    return IntelligenceProblem(
        id=item.id,
        statement=_compact(item.statement),
        grounding=str(item.grounding),
        evidence=item.evidence,
        corroboration=item.corroboration,
        cost=_compact(item.cost),
        review_notes=list(item.review_notes),
        current_method=item.current_method,
    )


def _phrase(item: BuyerPhrase) -> IntelligencePhrase:
    return IntelligencePhrase(text=_compact(item.text), kind=str(item.kind))


def _problem_fact(item: AudienceProblem, research: AudienceResearch) -> Fact:
    reference = item.evidence[0] if item.evidence else None
    return Fact(
        statement=item.statement + (" [Source limits: " + "; ".join(item.review_notes) + "]"
                                    if item.review_notes else ""),
        grounding=item.grounding,
        provenance=_provenance(reference, research) if reference else None,
    )


def _provenance(
    reference: EvidenceReference, research: AudienceResearch
) -> Provenance:
    source = next((item for item in research.sources if item.id == reference.source_id), None)
    return Provenance(
        source=source.final_url if source is not None else "",
        quote=reference.quote,
    )


def _best_observation(items: list[SourcedObservation]) -> SourcedObservation | None:
    if not items:
        return None
    order = {
        Grounding.GROUNDED: 3, Grounding.USER_STATED: 2,
        Grounding.VENDOR_CLAIM: 1, Grounding.INFERRED: 0,
    }
    return max(items, key=lambda item: (order[item.grounding], len(item.evidence)))


def _selected_segment(
    artifacts: KnowledgeArtifacts, selected: str, researched_name: str
) -> Segment:
    wanted = {_audience_key(selected), _audience_key(researched_name)}
    exact = [
        item for item in artifacts.audience.segments if _audience_key(item.name) in wanted
    ]
    if len(exact) == 1:
        return exact[0]
    forgiving = [
        item
        for item in artifacts.audience.segments
        if any(_forgiving_audience_match(key, _audience_key(item.name)) for key in wanted)
    ]
    if len(forgiving) == 1:
        return forgiving[0]
    return Segment(name=researched_name)


def _merge_objections(artifacts: KnowledgeArtifacts, objections: list[Objection]) -> None:
    existing = {_audience_key(item.objection) for item in artifacts.audience.objections}
    for objection in reversed(objections):
        key = _audience_key(objection.objection)
        if key and key not in existing:
            artifacts.audience.objections.insert(0, objection)
            existing.add(key)


def _matching_objection(proposed: str, objections: list[Objection]) -> Objection | None:
    choices = [item.objection for item in objections]
    matched = _one_text_match(proposed, choices)
    return next((item for item in objections if item.objection == matched), None)


def _one_text_match(proposed: str, choices: list[str]) -> str:
    wanted = _audience_key(proposed)
    if not wanted:
        return ""
    exact = [choice for choice in choices if _audience_key(choice) == wanted]
    if len(exact) == 1:
        return exact[0]
    contained = [
        choice
        for choice in choices
        if wanted in _audience_key(choice) or _audience_key(choice) in wanted
    ]
    return contained[0] if len(contained) == 1 else ""


def _render_observations(
    lines: list[str], label: str, observations: list[IntelligenceObservation]
) -> None:
    if observations:
        lines.append(label + ":")
        lines.extend(f"- {item.text} (grounding={item.grounding}; source references={item.evidence}"
                     + (f"; interpretation: {item.inference_basis}" if item.inference_basis else "")
                     + ")" for item in observations)


def _forgiving_audience_match(left: str, right: str) -> bool:
    if not left or not right or not (left in right or right in left):
        return False
    smaller = left if len(left) <= len(right) else right
    meaningful = {
        word
        for word in _WORD_RE.findall(smaller)
        if len(word) > 3 and word not in _GENERIC_AUDIENCE_WORDS
    }
    return len(meaningful) >= 2


def _audience_key(value: str) -> str:
    return " ".join(value.casefold().split())


def _compact(value: str, limit: int = 360) -> str:
    compact = " ".join(value.split())
    return compact if len(compact) <= limit else compact[: limit - 1].rstrip() + "…"


def _distinct(items: list[str]) -> list[str]:
    seen: set[str] = set()
    kept: list[str] = []
    for item in items:
        key = _audience_key(item)
        if key and key not in seen:
            kept.append(item)
            seen.add(key)
    return kept
