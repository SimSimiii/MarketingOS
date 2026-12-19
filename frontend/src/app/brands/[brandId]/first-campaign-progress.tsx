"use client";

import type { MarketJob } from "@/lib/types";
import { firstCampaignProgress, preparationQuotaMessage, problemText, progressText } from "@/lib/product-progress";

const labels = {
  pending: { text: "Pending", color: "text-muted-foreground" },
  running: { text: "In progress", color: "text-violet-300" },
  ready: { text: "Done", color: "text-emerald-300" },
  reused: { text: "Saved · reused", color: "text-emerald-300" },
  needs_input: { text: "Your review", color: "text-amber-300" },
  stopped: { text: "Interrupted", color: "text-amber-300" },
};

function sourceUrl(source: string) {
  try {
    const url = new URL(source);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function PreparationDiscoveries({ job }: { job: MarketJob }) {
  const found = job.discoveries;
  if (!found || (found.source_count == null && found.evidence_count == null && found.competitor_count == null
      && found.audience_count == null && !found.checked_audience)) return null;
  const excerpt = found.offer_excerpt;
  const href = excerpt ? sourceUrl(excerpt.source) : null;
  return (
    <section aria-label="Saved discoveries" className="space-y-3 rounded-xl border bg-muted/20 p-4">
      <h3 className="font-semibold">What we’ve found so far</h3>
      <dl className="space-y-3">
        {found.source_count != null && (
          <div>
            <dt className="font-medium">{found.source_count} source {found.source_count === 1 ? "document" : "documents"} saved</dt>
            {!!found.source_names?.length && <dd className="mt-1 break-words text-muted-foreground">{found.source_names.join(" · ")}</dd>}
          </div>
        )}
        {found.evidence_count != null && (
          <div className="space-y-2 border-t pt-3">
            <dt className="font-medium">{found.evidence_count} supporting {found.evidence_count === 1 ? "fact" : "facts"} in saved knowledge</dt>
            <dd className="space-y-2 break-words text-muted-foreground">
              {found.offer_description && <p>{found.offer_description}</p>}
              {excerpt && (
                <div className="space-y-1">
                  <blockquote className="border-l pl-3">“{excerpt.quote}”</blockquote>
                  {href ? <a href={href} target="_blank" rel="noreferrer" className="text-xs text-violet-300 underline underline-offset-4">Open source</a>
                    : <p className="break-all text-xs">{excerpt.source}</p>}
                </div>
              )}
            </dd>
          </div>
        )}
        {found.competitor_count != null && (
          <div className="border-t pt-3">
            <dt className="font-medium">{found.competitor_count} competing {found.competitor_count === 1 ? "offer" : "offers"} profiled</dt>
            {!!found.competitors?.length && <dd className="mt-1 break-words text-muted-foreground">{found.competitors.join(" · ")}</dd>}
          </div>
        )}
        {found.audience_count != null && (
          <div className="border-t pt-3">
            <dt className="font-medium">{found.audience_count} potential {found.audience_count === 1 ? "audience" : "audiences"}</dt>
            {!!found.audiences?.length && <dd className="mt-1 break-words text-muted-foreground">{found.audiences.join(" · ")}</dd>}
            <dd className="mt-1 text-xs text-muted-foreground">Buyer fit is checked during audience research.</dd>
          </div>
        )}
        {found.checked_audience && (
          <div className="border-t pt-3">
            <dt className="font-medium">Latest audience assessment</dt>
            <dd className="mt-1 break-words">
              <p>{found.checked_audience}</p>
              <p className="text-xs text-muted-foreground">{found.fit === "verified_fit" ? "Buyer need supported by research"
                : found.fit === "exploratory" ? "Exploratory fit · supported offer" : "More evidence needed"}</p>
              {found.fit_reason && <p className="mt-1 text-muted-foreground">{found.fit_reason}</p>}
            </dd>
          </div>
        )}
      </dl>
    </section>
  );
}

export function FirstCampaignProgress({ job, connectionLost }: {
  job: MarketJob;
  connectionLost: boolean;
}) {
  const steps = firstCampaignProgress(job);
  const completed = steps.filter(({ state }) => state === "ready" || state === "reused").length;
  const active = steps.filter(({ state }) => state === "running").map(({ label }) => label);
  const quota = preparationQuotaMessage(job.error);
  const running = job.state === "running";
  const next = job.preparation_steps?.offer_review === "ready" || job.preparation_steps?.offer_review === "reused"
    ? job.selected_audience ? "Review the buying argument and write your email." : "Choose the recommended audience."
    : job.review_offer_first ? "Confirm the summary of your offer." : "Review the prepared buying argument.";
  return (
    <div className="space-y-4">
      <div role="status" className="space-y-2">
        <p className="font-medium">{quota ? "Preparation paused" : running ? "Preparing your email brief" : job.state === "failed" ? "Preparation interrupted" : job.campaign_id ? "Your brief is ready to review" : "Review what’s still needed"}</p>
        {active.length > 0 && <p className="text-xs text-violet-200">{active.join(" · ")}</p>}
        {job.offer_focus && <p className="break-words text-muted-foreground">Campaign focus: {job.offer_focus}</p>}
        {job.selected_audience && <p className="break-words">Chosen audience: {job.selected_audience}</p>}
        {running && job.audience && job.audience !== job.selected_audience && <p className="break-words">Checking {job.audience}</p>}
        <p className="break-words text-muted-foreground">{quota || (job.error ? problemText(job.error) : progressText(job.summary || job.message))}</p>
        {connectionLost && <p className="text-xs text-amber-200">Connection interrupted. Showing the last saved update and trying again.</p>}
      </div>
      <div className="space-y-2">
        <p className="text-xs font-medium text-muted-foreground">{completed} of {steps.length} preparation steps complete</p>
        <ol aria-label="Preparation steps" className="divide-y rounded-lg border px-3">
          {steps.map(({ id, label, state }) => (
            <li key={id} className="flex items-start justify-between gap-3 py-2">
              <span>{label}</span>
              <span className={`shrink-0 text-xs ${labels[state].color}`}>{labels[state].text}</span>
            </li>
          ))}
        </ol>
      </div>
      <PreparationDiscoveries job={job} />
      {running && <div className="rounded-lg border border-violet-400/25 bg-violet-400/5 p-3">
        <p className="font-medium">Next: {next}</p>
        <p className="mt-1 text-xs text-muted-foreground">This page updates automatically. You can close it and return later; completed work is saved.</p>
      </div>}
    </div>
  );
}
