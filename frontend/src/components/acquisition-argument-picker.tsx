"use client";

import { type ReactNode, useId, useState } from "react";
import { Play } from "lucide-react";

import { useRunLauncher } from "@/components/run-launcher";
import { Button } from "@/components/ui/button";
import type { ApiSchemas } from "@/lib/api-schema";
import type { Campaign, CampaignGenerationAdvice } from "@/lib/types";
import { sourceUrl } from "@/components/source-link";

type Choice = ApiSchemas["AcquisitionChoice"];
type Proof = ApiSchemas["ArgumentProof"];

function ProofExcerpt({ proof }: { proof: Proof }) {
  const href = sourceUrl(proof.source);
  return (
    <li className="space-y-2 border-l border-violet-400/40 pl-3">
      <blockquote className="break-words leading-relaxed text-foreground/90">“{proof.quote}”</blockquote>
      {proof.conditions.length > 0 && (
        <p className="break-words text-xs text-amber-200">{proof.conditions.join(" · ")}</p>
      )}
      {href ? (
        <a href={href} target="_blank" rel="noreferrer" className="break-words text-xs font-medium text-violet-300 underline underline-offset-4">Open source page</a>
      ) : <p className="break-all text-xs text-muted-foreground">{proof.source}</p>}
    </li>
  );
}

function ArgumentEvidence({ choice }: { choice: Choice }) {
  return (
    <section aria-label="Evidence for the selected argument" className="min-w-0 space-y-4 rounded-xl border bg-muted/20 p-4">
      <div>
        <h3 className="font-semibold">Evidence for this argument</h3>
        <p className="mt-1 text-xs text-muted-foreground">These are the source excerpts MarketingOS will use for the chosen reason to buy.</p>
      </div>
      {!!choice.conditions?.length && (
        <div className="rounded-lg border border-amber-400/25 p-3">
          <p className="font-medium">Conditions that apply</p>
          <ul className="mt-1 list-disc space-y-1 break-words pl-4 text-xs text-muted-foreground">
            {choice.conditions.map((condition, index) => <li key={index}>{condition}</li>)}
          </ul>
        </div>
      )}
      <ul className="space-y-4">
        {choice.proof.slice(0, 2).map((proof) => <ProofExcerpt key={proof.evidence_id} proof={proof} />)}
      </ul>
      {choice.proof.length > 2 && (
        <details className="space-y-3">
          <summary className="cursor-pointer font-medium text-violet-200">Show {choice.proof.length - 2} more supporting excerpts</summary>
          <ul className="space-y-4">
            {choice.proof.slice(2).map((proof) => <ProofExcerpt key={proof.evidence_id} proof={proof} />)}
          </ul>
        </details>
      )}
    </section>
  );
}

/** The same source-backed choice on the guided brand path and the campaign page. */
export function AcquisitionArgumentPicker({ campaign, advice, beforeAction }: {
  campaign: Campaign;
  advice: CampaignGenerationAdvice;
  beforeAction?: ReactNode;
}) {
  const choices = advice.acquisition_choices ?? [];
  const [picked, setPicked] = useState<string | null>(null);
  const selected = picked === null ? choices[0] : choices.find((choice) => choice.id === picked);
  const radioName = useId();
  const launcher = useRunLauncher(campaign.id, "start", selected?.id);
  const destination = sourceUrl(campaign.cta_url);
  if (!choices.length) return null;

  return (
    <div className="space-y-4 text-sm">
      {campaign.audience_segment && (
        <p className="break-words text-muted-foreground"><span className="font-medium text-foreground">Audience</span> · {campaign.audience_segment}</p>
      )}
      <p className="text-muted-foreground">Choose the reason this buyer could act on. Each option has its own supporting evidence.</p>
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <fieldset className="min-w-0 space-y-3" disabled={launcher.busy}>
          <legend className="sr-only">Buying argument</legend>
          {choices.map((choice, index) => (
            <label key={choice.id} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-4 ${selected?.id === choice.id ? "border-violet-400 bg-violet-400/10" : "bg-muted/20"}`}>
              <input type="radio" name={radioName} value={choice.id} checked={selected?.id === choice.id}
                onChange={() => setPicked(choice.id)} className="mt-1 size-4 shrink-0 accent-violet-400" />
              <div className="min-w-0 flex-1 space-y-2">
                <p className="text-xs font-semibold text-violet-200">{index === 0 ? "Recommended" : "Supported alternative"}</p>
                <p className="break-words font-medium">{choice.argument}</p>
                {choice.buyer_reason && choice.buyer_reason !== choice.argument && (
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-foreground">Why it matters to this buyer</p>
                    <p className="break-words text-muted-foreground">{choice.buyer_reason}</p>
                  </div>
                )}
              {!choice.buyer_reason && (
                <p className="text-xs text-muted-foreground">Product evidence supports this use. Buyer interest is still unconfirmed.</p>
              )}
                <p className="text-xs text-muted-foreground">{choice.proof.length} supporting {choice.proof.length === 1 ? "excerpt" : "excerpts"}</p>
              </div>
            </label>
          ))}
          {choices.length === 1 && <p className="text-xs text-muted-foreground">This is the supported choice currently available for your brief.</p>}
        </fieldset>
        {selected ? <ArgumentEvidence key={selected.id} choice={selected} /> : (
          <p role="status" className="rounded-lg border border-amber-400/25 p-3 text-amber-200">
            The choices have changed. Select an argument from the updated options.
          </p>
        )}
      </div>
      {destination && (
        <p className="break-words text-muted-foreground">Where the email leads · <a href={destination} target="_blank"
          rel="noreferrer" className="break-all text-violet-300 underline underline-offset-4">{campaign.cta_url}</a></p>
      )}
      {beforeAction}
      <Button disabled={!selected || launcher.busy} onClick={() => void launcher.run()}>
        <Play aria-hidden="true" />
        {launcher.busy ? "Starting…" : "Write my email"}
      </Button>
      {launcher.dialog}
    </div>
  );
}
