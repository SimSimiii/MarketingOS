import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Campaign, CampaignGenerationAdvice, RelevanceStatus } from "@/lib/types";

export function AcquisitionArgument({
  campaign, advice, relevance,
}: {
  campaign: Campaign;
  advice: CampaignGenerationAdvice;
  relevance: RelevanceStatus;
}) {
  const { dossier } = relevance;
  const recommendation = advice.recommendation;
  if (!dossier || !recommendation || relevance.status !== "current" || advice.dossier_status !== "current"
      || advice.override_required || !advice.can_generate) return null;

  const savedScope = dossier.first_email_scope;
  const scope = savedScope?.request === campaign.request && savedScope.status === "addressed" ? savedScope : null;
  const allowed = new Set(recommendation.allowed_evidence_ids);
  const forbidden = new Set(recommendation.forbidden_evidence_ids);
  const ranked = dossier.ranked_relevance.filter((item) => item.band === "LEAD");
  const ids = scope?.evidence_ids.length ? scope.evidence_ids : ranked.map((item) => item.evidence_id);
  const evidenceById = new Map(dossier.evidence.map((fact) => [fact.id, fact]));
  const evidence = [...new Set(ids)].flatMap((id) => {
    const fact = evidenceById.get(id);
    return fact && allowed.has(id) && !forbidden.has(id) ? [fact] : [];
  }).slice(0, 3);
  const destination = [campaign.cta_url, scope?.product_page_url].find((url) => /^https?:\/\//i.test(url ?? ""));

  return (
    <Card>
      <CardHeader><CardTitle>Recommended buying argument</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        <dl className="grid gap-3 sm:grid-cols-2">
          <div>
            <dt className="font-medium">Who to reach</dt>
            <dd className="text-muted-foreground">{scope ? dossier.audience_name : recommendation.eligible_subsegment || dossier.audience_name}</dd>
          </div>
          <div>
            <dt className="font-medium">Why they might buy</dt>
            <dd className="text-muted-foreground">{scope?.workflow || dossier.orientation || recommendation.reasons[0]}</dd>
          </div>
        </dl>
        {evidence.length > 0 && (
          <ul className="space-y-3 border-t pt-3">
            {evidence.map((fact) => (
              <li key={fact.id}>
                <p className="font-medium">{fact.claim}</p>
                {fact.verbatim && <p className="text-muted-foreground">“{fact.verbatim}”</p>}
                {/^https?:\/\//i.test(fact.source) ? (
                  <a href={fact.source} className="break-all text-violet-300 underline underline-offset-2" target="_blank" rel="noreferrer">Open source</a>
                ) : fact.source && <p className="text-xs text-muted-foreground">{fact.source}</p>}
              </li>
            ))}
          </ul>
        )}
        <div className="border-t pt-3">
          <p className="font-medium">Where the email leads</p>
          {destination ? (
            <a href={destination} className="break-all text-violet-300 underline underline-offset-2" target="_blank" rel="noreferrer">{destination}</a>
          ) : (
            <p className="text-muted-foreground">Review the documented next step in the generated draft.</p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
