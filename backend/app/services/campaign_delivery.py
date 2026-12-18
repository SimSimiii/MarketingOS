"""Resolve delivery explanations against the source versions used by the run."""

from uuid import UUID

from pydantic import ValidationError
from sqlmodel import Session

from app.knowledge.ledger import EvidenceLedger, context_of
from app.market.audience_research import AudienceResearch, review_research_interpretations
from app.marketing.acquisition import ArgumentProof
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.knowledge_artifacts import KnowledgeArtifactSet
from app.models.market import AudienceResearchRow, RelevanceDossierRow
from app.schemas.campaign import CampaignCommercialSources, GeneratedAssetRead


def _recorded_id(value: str | None) -> UUID | None:
    try:
        return UUID(value) if value else None
    except (ValueError, TypeError, AttributeError):
        return None


def commercial_sources(
    db: Session, campaign: Campaign | None, execution: CampaignExecution, assets: list[GeneratedAssetRead],
) -> CampaignCommercialSources:
    """Use recorded research and dossier versions, without rebuilding evidence.

    The selected brief already contains its argument quotations. This adds the
    source URLs for the audience research and quotations for the supporting
    presentation and buying action, where the original records still exist.
    """
    sources = CampaignCommercialSources()
    if campaign is None or campaign.brand_id is None or not assets:
        return sources
    result = execution.result or {}
    intelligence = result.get("intelligence") or {}
    # CampaignRunResult stores the compact trace, rather than the whole
    # campaign intelligence prompt. Read the underlying historical research.
    trace = intelligence.get("trace") or intelligence
    referenced = set()
    problem_ids = set()
    for asset in assets:
        brief = (asset.asset_metadata or {}).get("selected_brief") or {}
        forbidden = set(brief.get("forbidden_evidence_ids") or [])
        referenced.update(set(brief.get("evidence_ids") or []) - forbidden)
        referenced.update(set(brief.get("next_step_evidence_ids") or []) - forbidden)
        choice = brief.get("acquisition_argument") or {}
        problem_ids.update([choice["problem_id"]] if choice.get("problem_id") else brief.get("problem_ids") or [])
    research_id = _recorded_id(trace.get("audience_research_id"))
    research = db.get(AudienceResearchRow, research_id) if research_id else None
    if (research is not None and research.brand_id == campaign.brand_id
            and research.version == trace.get("audience_research_version")):
        try:
            recorded = review_research_interpretations(AudienceResearch.model_validate(research.payload))
        except ValidationError:
            recorded = None
        if recorded is not None:
            sources.audience_problems = [item for item in recorded.problems if item.id in problem_ids]
            cited = {ref.source_id for item in sources.audience_problems for ref in item.evidence}
            sources.audience = {item.id: item.final_url or item.requested_url for item in recorded.sources if item.id in cited}

    dossier_id = _recorded_id(trace.get("dossier_id"))
    dossier = db.get(RelevanceDossierRow, dossier_id) if dossier_id else None
    if (dossier is None or dossier.brand_id != campaign.brand_id
            or dossier.knowledge_version != result.get("knowledge_version")):
        return sources
    knowledge = db.get(KnowledgeArtifactSet, dossier.knowledge_id)
    if (knowledge is None or knowledge.brand_id != campaign.brand_id
            or knowledge.version != dossier.knowledge_version):
        return sources
    try:
        ledger = EvidenceLedger.model_validate(knowledge.payload.get("evidence"))
    except ValidationError:
        return sources

    for entry in ledger.entries:
        if entry.id not in referenced or not entry.verbatim.strip() or not entry.source.strip():
            continue
        context = context_of(entry)
        sources.product[entry.id] = ArgumentProof(
            evidence_id=entry.id, quote=entry.verbatim, source=entry.source,
            conditions=list(dict.fromkeys(filter(None, (context.conditions, context.limitations, context.temporal_scope)))),
        )
    return sources
