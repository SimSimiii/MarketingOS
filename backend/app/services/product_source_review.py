from sqlmodel import Session, col, select

from app.knowledge.corpus import contains_quote
from app.knowledge.store import ArtifactScope, ArtifactStore, fingerprint_documents
from app.models.campaign import Campaign
from app.models.campaign_execution import CampaignExecution
from app.models.enums import AssetType
from app.models.generated_asset import GeneratedAsset
from app.models.product_offer import ProductOffer
from app.schemas.brand import ProductSourceImpact, ProductSourceReview


def product_source_review(session: Session, product: ProductOffer) -> ProductSourceReview:
    scope = ArtifactScope(brand_id=product.id)
    store = ArtifactStore(session)
    documents = store.source_documents(scope)
    stored = store.load(scope)
    if not documents:
        return ProductSourceReview()
    document = documents[0]
    impacts = []
    emails = session.exec(
        select(GeneratedAsset, CampaignExecution.campaign_id)
        .join(CampaignExecution, GeneratedAsset.campaign_execution_id == CampaignExecution.id)
        .join(Campaign, CampaignExecution.campaign_id == Campaign.id)
        .where(Campaign.brand_id == product.id, GeneratedAsset.asset_type == AssetType.EMAIL)
        .order_by(col(GeneratedAsset.created_at).desc(), col(GeneratedAsset.id).desc())
        .limit(40)
    )
    for asset, campaign_id in emails:
        review = (asset.asset_metadata or {}).get("semantic_review") or {}
        if not review.get("approved"):
            continue
        passages = []
        sources = review.get("sources") or {}
        for claim in (review.get("decision") or {}).get("claims", []):
            if claim.get("status") != "supported" or not claim.get("text"):
                continue
            quotes = [
                citation["quote"] for citation in claim.get("citations", [])
                if citation.get("quote") and sources.get(citation.get("source_id")) == product.url
            ]
            if any(not contains_quote(quote, document.content) for quote in quotes):
                passages.append(claim["text"])
        if passages:
            impacts.append(ProductSourceImpact(
                asset_id=asset.id, title=asset.title, campaign_id=campaign_id, execution_id=asset.campaign_execution_id,
                passages=list(dict.fromkeys(passages)),
            ))
    return ProductSourceReview(
        captured_at=document.created_at,
        evidence_needs_refresh=stored is not None and stored.fingerprint != fingerprint_documents(documents),
        impacts=impacts,
    )
