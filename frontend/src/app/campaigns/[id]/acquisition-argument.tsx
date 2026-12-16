"use client";

import { useId, useState } from "react";

import { StartCampaignButton } from "@/app/campaigns/[id]/start-campaign-button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Campaign, CampaignGenerationAdvice, RelevanceStatus } from "@/lib/types";

export function AcquisitionArgument({
  campaign, advice, relevance, generationInProgress,
}: {
  campaign: Campaign;
  advice: CampaignGenerationAdvice;
  relevance: RelevanceStatus | null;
  generationInProgress: boolean;
}) {
  const choices = advice.acquisition_choices ?? [];
  if (choices.length) {
    return generationInProgress ? null : <ChooseArgument campaign={campaign} advice={advice} />;
  }
  if (!relevance) return null;
  const { dossier } = relevance;
  const recommendation = advice.recommendation;
  if (!dossier || !recommendation || relevance.status !== "current" || advice.dossier_status !== "current") return null;

  const savedScope = dossier.first_email_scope;
  const requestedScope = savedScope?.request === campaign.request ? savedScope : null;
  const scope = requestedScope?.status === "addressed" ? requestedScope : null;
  const allowed = new Set(recommendation.allowed_evidence_ids);
  const forbidden = new Set(recommendation.forbidden_evidence_ids);
  const questions = [...new Set([
    ...(requestedScope?.unmet_user_requirements ?? []),
    ...(requestedScope?.status !== "addressed" && requestedScope?.audience_decision_question
      ? [requestedScope.audience_decision_question] : []),
    ...(scope ? [] : dossier.defining_need_fit?.decision_gaps ?? []),
  ].filter(Boolean))].slice(0, 3);
  const objection = !scope && dossier.segment_objections.find(({ answer, evidence_ids, grounding }) =>
    grounding === "grounded" && answer && evidence_ids.length > 0
    && evidence_ids.every((id) => allowed.has(id) && !forbidden.has(id)));
  const canRecommend = !advice.override_required && advice.can_generate;
  if (!canRecommend && questions.length === 0) return null;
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
      <CardHeader><CardTitle>{canRecommend ? "Audience brief" : "What would support this email?"}</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        {canRecommend && <>
          <dl className="grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="font-medium">Who to reach</dt>
              <dd className="text-muted-foreground">{scope ? dossier.audience_name : recommendation.eligible_subsegment || dossier.audience_name}</dd>
            </div>
            <div>
              <dt className="font-medium">Dossier summary</dt>
              <dd className="text-muted-foreground">{scope?.workflow || dossier.orientation || recommendation.reasons[0]}</dd>
            </div>
          </dl>
          {scope && scope.excluded_promises.length > 0 && (
            <details className="rounded-lg border p-3">
              <summary className="cursor-pointer font-medium">What this email leaves out</summary>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
                {scope.excluded_promises.map((promise) => <li key={promise}>{promise}</li>)}
              </ul>
            </details>
          )}
          {objection && (
            <div className="rounded-lg border p-3">
              <p className="font-medium">What might make them hesitate</p>
              <p className="mt-1">{objection.objection}</p>
              <p className="mt-1 text-muted-foreground">{objection.answer}</p>
            </div>
          )}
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
        </>}
        {questions.length > 0 && (
          <div className="rounded-lg border border-amber-400/25 p-3">
            <p className="font-medium">Still to verify</p>
            <ul className="mt-2 list-disc space-y-1 pl-4 text-muted-foreground">
              {questions.map((question) => <li key={question}>{question}</li>)}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function ChooseArgument({ campaign, advice }: { campaign: Campaign; advice: CampaignGenerationAdvice }) {
  const choices = advice.acquisition_choices ?? [];
  const [picked, setPicked] = useState<string | null>(null);
  const radioName = useId();
  const selected = choices.find((choice) => choice.id === picked) ?? choices[0];
  if (!selected) return null;
  const conditions = selected.conditions ?? [];

  return (
    <Card id="acquisition-argument" className="scroll-mt-24">
      <CardHeader><CardTitle>Choose the buying argument</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        {campaign.audience_segment && <p className="text-muted-foreground">For {campaign.audience_segment}</p>}
        <fieldset className="space-y-3">
          <legend className="sr-only">Buying argument</legend>
          {choices.map((choice, index) => (
            <label key={choice.id} className="flex items-start gap-3 rounded-lg border p-3 has-[:checked]:border-violet-400/60">
              <input type="radio" name={radioName} value={choice.id} checked={selected.id === choice.id}
                onChange={() => setPicked(choice.id)} className="mt-1 accent-violet-500" />
              <span className="min-w-0 space-y-1">
                {index === 0 && <Badge variant="secondary">Recommended</Badge>}
                <span className="block font-medium">{choice.argument}</span>
                {choice.buyer_reason && choice.buyer_reason !== choice.argument && (
                  <span className="block text-muted-foreground">{choice.buyer_reason}</span>
                )}
              </span>
            </label>
          ))}
        </fieldset>
        <details className="rounded-lg border p-3">
          <summary className="cursor-pointer font-medium">Evidence for this argument</summary>
          {conditions.length > 0 && <p className="mt-2">{conditions.join(" · ")}</p>}
          <ul className="mt-3 space-y-3">
            {selected.proof.map((proof) => (
              <li key={proof.evidence_id}>
                <p className="text-muted-foreground">“{proof.quote}”</p>
                {proof.conditions.length > 0 && <p>{proof.conditions.join(" · ")}</p>}
                {/^https?:\/\//i.test(proof.source) ? (
                  <a href={proof.source} target="_blank" rel="noreferrer" className="text-violet-300 underline">Open source</a>
                ) : <p className="text-xs text-muted-foreground">{proof.source}</p>}
              </li>
            ))}
          </ul>
        </details>
        {campaign.cta_url && /^https?:\/\//i.test(campaign.cta_url) && (
          <p>Where the email leads <a href={campaign.cta_url} target="_blank" rel="noreferrer"
            className="break-all text-violet-300 underline">{campaign.cta_url}</a></p>
        )}
        <StartCampaignButton campaignId={campaign.id} advice={advice} acquisitionArgumentId={selected.id} />
      </CardContent>
    </Card>
  );
}
