"""Relevance-dossier evidence suitable for a choice before writing."""

from hashlib import sha256
from uuid import UUID

from pydantic import BaseModel, Field

from app.knowledge.artifacts import Grounding
from app.knowledge.corpus import fold
from app.knowledge.ledger import EvidenceKind, EvidenceLedger, context_of
from app.market.audience_research import AudienceResearch, ProblemImportanceKind
from app.market.claims import significant_words
from app.market.relevance import (
    CampaignReadiness,
    CampaignRecommendation,
    FitVerdict,
    RelevanceBand,
    RelevanceDossier,
)

DEFAULT_ACQUISITION_OBJECTIVE = (
    "Introduce our product to a prospective customer with one documented next step toward buying."
)


class ArgumentProof(BaseModel):
    evidence_id: str
    quote: str
    source: str
    conditions: list[str]


class AcquisitionChoice(BaseModel):
    id: str
    dossier_id: UUID
    argument: str
    buyer_reason: str
    proof: list[ArgumentProof] = Field(min_length=1)
    problem_id: str = ""
    conditions: list[str] = Field(default_factory=list)

    @property
    def evidence_ids(self) -> list[str]:
        return [item.evidence_id for item in self.proof]


def acquisition_choices(
    dossier_id: UUID,
    dossier: RelevanceDossier,
    recommendation: CampaignRecommendation,
    research: AudienceResearch,
    ledger: EvidenceLedger,
    request: str,
    excluded_evidence: set[str],
) -> list[AcquisitionChoice]:
    held = {item.evidence_id for item in dossier.ranked_relevance if item.band is RelevanceBand.WITHHOLD}
    if claim_contract := recommendation.claim_contract:
        held |= {ref for claim in [*claim_contract.withheld_claims, *claim_contract.forbidden_claims]
                 for ref in claim.evidence_ids}
    licensed = set(recommendation.allowed_evidence_ids) - set(recommendation.forbidden_evidence_ids) - held - excluded_evidence
    proof: dict[str, ArgumentProof] = {}
    claims: dict[str, str] = {}
    for saved in dossier.evidence:
        entry = ledger.get(saved.id)
        if (saved.id not in licensed or entry is None or not entry.verbatim.strip() or not entry.source.strip()
                or (saved.verbatim, saved.source, saved.claim) != (entry.verbatim, entry.source, entry.claim)):
            continue
        context = context_of(entry)
        if context.claim_scope in {"comparison", "launch", "customer_outcome"}:
            continue
        proof[entry.id] = ArgumentProof(
            evidence_id=entry.id, quote=entry.verbatim, source=entry.source,
            conditions=list(dict.fromkeys(filter(None, (context.conditions, context.limitations, context.temporal_scope)))),
        )
        if entry.kind in {EvidenceKind.FEATURE, EvidenceKind.INTEGRATION} and entry.claim.strip():
            claims[entry.id] = entry.claim

    def option(
        argument: str, reason: str, evidence_ids: list[str], problem_id: str = "",
        conditions: list[str] | None = None,
    ) -> AcquisitionChoice:
        key = sha256(repr((dossier_id, request, evidence_ids, problem_id, argument, conditions)).encode()).hexdigest()
        return AcquisitionChoice(
            id=key, dossier_id=dossier_id, argument=argument, buyer_reason=reason,
            proof=[proof[ref] for ref in evidence_ids], problem_id=problem_id, conditions=conditions or [],
        )

    sources = {item.id for item in research.sources}
    grounded = {item.id: item.statement for item in research.problems
                if item.grounding is Grounding.GROUNDED and item.statement.strip()
                and any(ref.source_id in sources and ref.quote.strip() for ref in item.evidence)}
    fits = {(item.problem_id, ref): item.caveat.strip() for item in dossier.problem_fits
            if item.verdict in {FitVerdict.ADDRESSED, FitVerdict.SOLVED}
            and not item.blocked_by for ref in item.evidence_ids}
    leads = [item for item in dossier.ranked_relevance if item.band is RelevanceBand.LEAD and item.evidence_id in claims]
    default_objective = request == f"Write exactly one email. {DEFAULT_ACQUISITION_OBJECTIVE}"
    importance: dict[str, tuple[int, int, bool, int]] = {}
    if default_objective:
        for problem in research.problems:
            if problem.id not in grounded:
                continue
            kinds = {signal.kind for signal in problem.importance_signals
                     if signal.evidence.source_id in sources and signal.evidence.quote.strip()}
            substantial = kinds & {ProblemImportanceKind.IMPACT, ProblemImportanceKind.SEEKING_SOLUTION}
            method = problem.current_method
            has_method = bool(method and method.use.source_id in sources and method.use.quote.strip())
            source_count = len({ref.source_id for ref in problem.evidence if ref.source_id in sources and ref.quote.strip()})
            # A bounded core stays first on ties. Use richer context to choose
            # among fully supported arguments for a broad acquisition brief.
            if recommendation.readiness is CampaignReadiness.GO:
                importance[problem.id] = (len(substantial), len(kinds), has_method, source_count)
            else:
                importance[problem.id] = (len(substantial), len(kinds), False, 0)

    def problem_priority(problem_id: str) -> tuple[int, int, bool, int]:
        return importance.get(problem_id, (0, 0, False, 0))

    allow_alternatives = default_objective and recommendation.readiness is CampaignReadiness.GO
    choices: list[AcquisitionChoice] = []
    scope_problems: set[str] = set()
    scope = dossier.first_email_scope
    need = dossier.defining_need_fit
    scoped = scope is not None and scope.request == request and scope.status == "addressed"
    unscoped_narrow = (
        not scoped and default_objective and recommendation.readiness is CampaignReadiness.GO_NARROW
        and not recommendation.eligible_subsegment and need is not None and need.status == "addressed"
        and bool(need.supported_core_workflow.strip()) and not need.unverified_requirements
    )
    if scoped:
        ids = list(dict.fromkeys(scope.evidence_ids))
        if (scope.unmet_user_requirements or scope.audience_decision_question or not scope.workflow.strip()
                or not set(ids) <= proof.keys() or not set(ids) & claims.keys()):
            return []
        scope_problems = {problem for problem, ref in fits if problem in grounded and ref in ids}
        scope_problem = next(iter(scope_problems)) if len(scope_problems) == 1 else ""
        reason = grounded.get(scope_problem) or (need.supported_core_workflow if need and need.status == "addressed" else "")
        choices.append(option(scope.workflow, reason, ids, scope_problem, scope.setup_conditions))
        if not allow_alternatives or not scope_problems:
            return choices
    elif recommendation.readiness is CampaignReadiness.GO_NARROW and need and need.supported_alternative:
        ids = list(dict.fromkeys(need.evidence_ids))
        if set(ids) <= proof.keys() and set(ids) & claims.keys():
            return [option(need.supported_alternative, need.why, ids, conditions=need.setup_conditions)]
        return []
    elif unscoped_narrow:
        # Limits on other problems do not invalidate the verified core workflow
        # or a separate problem the dossier explicitly found addressed.
        if core := next((lead for lead in leads if lead.evidence_id in need.evidence_ids), None):
            choices.append(option(claims[core.evidence_id], need.supported_core_workflow,
                                  [core.evidence_id], conditions=need.setup_conditions))
            scope_problems.update(core.problem_ids)
            allow_alternatives = True
    candidates: list[AcquisitionChoice] = []
    if default_objective and (allow_alternatives or unscoped_narrow):
        for value in dossier.value_propositions:
            ids = value.evidence_ids
            problem = value.problem_id
            if not 2 <= len(set(ids)) <= 4 or not set(ids) <= claims.keys():
                continue
            if not problem:
                if not unscoped_narrow or research.problems or not set(ids) <= set(need.evidence_ids):
                    continue
                return [option(value.buyer_outcome, need.supported_core_workflow, ids, conditions=value.conditions)]
            if problem not in grounded or not all((problem, ref) in fits for ref in ids):
                continue
            combined = option(value.buyer_outcome, grounded[problem], ids, problem, value.conditions)
            if problem not in scope_problems:
                candidates.append(combined)
            elif unscoped_narrow and set(ids) <= set(need.evidence_ids):
                # Expand the same already licensed narrow core, not the audience scope.
                choices[0] = combined

    for lead in leads:
        ref = lead.evidence_id
        problem = max(
            (p for p in lead.problem_ids if p in grounded and (p, lead.evidence_id) in fits),
            key=problem_priority, default="",
        )
        if problem and problem not in scope_problems:
            caveat = fits[problem, ref]
            candidates.append(option(claims[ref], grounded[problem], [ref], problem, [caveat] if caveat else None))
    candidates.sort(key=lambda choice: problem_priority(choice.problem_id), reverse=True)
    for candidate in candidates:
        words = significant_words(candidate.argument)
        if any(candidate.problem_id == choice.problem_id or fold(candidate.buyer_reason) == fold(choice.buyer_reason)
               or set(candidate.evidence_ids) <= set(choice.evidence_ids)
               or len(words & significant_words(choice.argument)) / max(1, len(words | significant_words(choice.argument))) >= .7
               for choice in choices):
            continue
        choices.append(candidate)
        if len(choices) == 3 or not allow_alternatives:
            break
    if choices:
        # A scoped workflow retains its place. An unscoped fallback can yield
        # to a documented, covered problem with direct buying signals.
        if not scoped:
            choices.sort(key=lambda choice: problem_priority(choice.problem_id), reverse=True)
        return choices
    if need and need.status == "addressed":
        ref = next((ref for ref in need.evidence_ids if ref in claims), None)
        if ref:
            return [option(claims[ref], need.supported_core_workflow or need.why, [ref], conditions=need.setup_conditions)]
    return []
