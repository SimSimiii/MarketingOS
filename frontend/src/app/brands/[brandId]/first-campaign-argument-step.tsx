"use client";

import Link from "next/link";
import { useEffect, useMemo } from "react";

import { AcquisitionArgumentPicker } from "@/components/acquisition-argument-picker";
import { RunForecast } from "@/components/run-forecast";
import { ResumeGenerationButton } from "@/components/run-launcher";
import { AcquisitionSteps } from "@/components/acquisition-steps";
import { Button, buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api-client";
import { PageData, refreshPage, usePageData } from "@/lib/page-data";
import { useExecutionStream } from "@/hooks/use-execution-stream";
import { activityLabel } from "@/lib/product-progress";
import { reduceRun } from "@/lib/run-timeline";

function LiveFirstCampaignProgress({ executionId }: { executionId: string }) {
  const { events, phase, snapshotStatus } = useExecutionStream(executionId, true);
  const run = useMemo(() => reduceRun(events), [events]);
  const status = run.finalStatus ?? snapshotStatus;
  const finished = status != null && status !== "running" && status !== "pending";
  const current = run.steps.filter((step) => step.state === "running").at(-1);
  const completed = run.steps.filter((step) => step.state === "completed").length;

  useEffect(() => {
    if (finished) refreshPage();
  }, [finished]);

  return (
    <div role="status" className="space-y-2 rounded-xl border bg-muted/20 p-4 text-sm">
      <p className="flex items-center gap-2 font-medium">
        {!finished && <span className="live-dot" aria-hidden="true" />}
        {finished ? "Opening your saved result…" : current ? activityLabel(current.agentId) : "Loading saved campaign progress…"}
      </p>
      {!!completed && <p className="text-muted-foreground">{completed} completed {completed === 1 ? "step" : "steps"}</p>}
      {run.knowledge && <p>{run.knowledge.evidenceCount} evidence entries available for writing.</p>}
      {run.reader && <p>Writing for {run.reader.segment || run.reader.description}.</p>}
      {phase === "error" && <p className="text-amber-300">Couldn’t refresh progress. Showing the last saved update.</p>}
      <p className="text-muted-foreground">You can leave this page and return to see the saved progress.</p>
    </div>
  );
}

/** The prepared campaign already owns the exact audience, brief and source
 * dossier. Use its normal preflight and start endpoint from the guided screen. */
export function FirstCampaignArgumentStep({ campaignId, brandId, expectedAudience }: {
  campaignId: string;
  brandId: string;
  expectedAudience: string;
}) {
  const state = usePageData(async () => {
    const [campaign, advice, executions] = await Promise.all([
      api.getCampaign(campaignId),
      api.getCampaignGenerationAdvice(campaignId).catch(() => null),
      api.listCampaignExecutions(campaignId),
    ]);
    return { campaign, advice, executions };
  }, [campaignId]);
  const campaignUrl = `/campaigns/${campaignId}`;

  return (
    <PageData state={state}>
      {({ campaign, advice, executions }) => {
        const live = executions.find(({ status }) => status === "running" || status === "pending");
        const paused = !live && (executions[0]?.resume_message || executions[0]?.quota_resume_message) ? executions[0] : null;
        const latest = executions.find(({ status }) => status === "completed");
        const interrupted = !live && !paused && executions[0]?.status === "failed" ? executions[0] : null;
        const existing = live || paused || interrupted || latest;
        const needsReview = !live && !paused && latest?.delivery_status === "correction_required";
        const settingsLink = <Link href={campaignUrl} className="text-sm text-violet-300 underline underline-offset-4">View campaign details</Link>;

        if (existing) {
          return (
            <section className="space-y-3">
              <AcquisitionSteps current="Email & export" complete={Boolean(latest && !needsReview && !live && !paused)} />
              <p className="font-medium">{live ? "Your email is being written" : paused ? paused.quota_resume_message ? "Generation paused by quota" : "Generation paused" : interrupted ? "Generation was interrupted" : needsReview ? "Your draft needs review" : "Your email has been generated"}</p>
              {live && <LiveFirstCampaignProgress key={live.id} executionId={live.id} />}
              {paused && <p className="text-muted-foreground">{paused.resume_message || paused.quota_resume_message}</p>}
              {interrupted && <p className="text-muted-foreground">Your campaign brief and evidence are saved. Open the run to review the interruption and continue.</p>}
              {needsReview && <p className="text-muted-foreground">Next: open the saved draft to finish its checks or download it as a draft.</p>}
              {!live && !paused && !interrupted && !needsReview && <p className="text-muted-foreground">Next: open your email, review it and export the text or HTML for your email tool.</p>}
              <div className="flex flex-wrap items-center gap-3">
                {paused && <ResumeGenerationButton campaignId={campaignId} executionId={paused.id} />}
                <Link href={`${campaignUrl}/executions/${existing.id}`} className={buttonVariants({ variant: paused ? "outline" : "default" })}>
                  {live ? "View writing progress" : paused || interrupted ? "Open saved work" : needsReview ? "Review saved email" : "Open & export my email"}
                </Link>
                {settingsLink}
              </div>
            </section>
          );
        }

        const sameAudience = campaign.brand_id === brandId
          && (!expectedAudience || campaign.audience_segment === expectedAudience);
        const supported = sameAudience && advice?.dossier_status === "current"
          && !advice.override_required && advice.can_generate && Boolean(advice.acquisition_choices?.length);

        if (!supported || !advice) {
          return (
            <section className="space-y-3">
              <AcquisitionSteps current="Argument" />
              <h3 className="text-lg font-semibold">Review the buying argument</h3>
              <p role="status" className="break-words text-muted-foreground">
                {!sameAudience ? "The campaign audience or business has changed. Check the campaign details."
                  : !advice ? "We couldn’t load the recommendation. You can refresh it."
                  : advice.dossier_status !== "current" ? "The audience dossier needs updating before we can recommend a current argument."
                  : "There is no selectable argument with current supporting evidence for this brief yet."}
              </p>
              {advice && sameAudience && (
                <div className="space-y-2 rounded-lg border p-3 break-words">
                  {advice.user_message && <p>{advice.user_message}</p>}
                  {!!advice.reasons.length && (
                    <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                      {advice.reasons.slice(0, 3).map((reason, index) => <li key={index}>{reason}</li>)}
                    </ul>
                  )}
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={refreshPage}>Refresh recommendation</Button>
                {sameAudience && <Link href={`/brands/${brandId}/market?tab=audience&audience=${encodeURIComponent(campaign.audience_segment || "")}`}
                  className={buttonVariants({ variant: "outline" })}>Review audience evidence</Link>}
                {sameAudience && <Link href={`/brands/${brandId}/knowledge`}
                  className={buttonVariants({ variant: "outline" })}>Add product sources</Link>}
              </div>
              {settingsLink}
            </section>
          );
        }

        return (
          <section aria-labelledby="first-campaign-argument-title" className="space-y-4">
            <AcquisitionSteps current="Argument" />
            <div>
              <h3 id="first-campaign-argument-title" className="text-lg font-semibold">Why should they buy?</h3>
              <p className="mt-1 text-muted-foreground">Your audience is saved. Choose the supported reason to buy, review its evidence, then click Write my email to generate and check one email.</p>
            </div>
            <AcquisitionArgumentPicker campaign={campaign} advice={advice}
              beforeAction={<RunForecast campaignId={campaignId} />} />
            {settingsLink}
          </section>
        );
      }}
    </PageData>
  );
}
