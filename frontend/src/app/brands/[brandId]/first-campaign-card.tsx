"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { refreshPage } from "@/lib/page-data";
import { firstCampaignProgress, problemText, progressText } from "@/lib/product-progress";
import { startVisiblePolling } from "@/lib/visible-polling";
import type { MarketJob } from "@/lib/types";

const defaultObjective = "Introduce our product to a prospective customer with one documented next step toward buying.";

const stepLabels = {
  pending: { text: "Pending", color: "text-muted-foreground" },
  running: { text: "In progress", color: "text-violet-300" },
  ready: { text: "Done", color: "text-emerald-300" },
  reused: { text: "Reused", color: "text-emerald-300" },
  needs_input: { text: "Needs review", color: "text-amber-300" },
  stopped: { text: "Interrupted", color: "text-amber-300" },
};

export function FirstCampaignCard({ brandId, initialJob, productUrl, hasCampaigns, defaults }: {
  brandId: string;
  initialJob: MarketJob | null;
  productUrl?: string;
  hasCampaigns?: boolean;
  defaults?: ApiSchemas["CampaignPreferences"] | null;
}) {
  const [job, setJob] = useState(initialJob);
  const [directions, setDirections] = useState<string | null>(initialJob?.campaign_id || !initialJob?.objective
    ? null : initialJob.objective === defaultObjective ? "" : initialJob.objective);
  const [sender, setSender] = useState<string | null>(null);
  const [another, setAnother] = useState(false);
  const [offerPage, setOfferPage] = useState("");
  const [starting, setStarting] = useState(false);
  const [connectionLost, setConnectionLost] = useState(false);
  const running = job?.state === "running";
  const objective = directions ?? defaults?.directions ?? "";
  const senderName = sender ?? defaults?.sender_name ?? "";
  const isFollowUp = Boolean(productUrl && (hasCampaigns || job?.campaign_id));
  const steps = job?.preparation_steps ? firstCampaignProgress(job) : null;
  const activeSteps = steps?.filter(({ state }) => state === "running").map(({ label }) => label);
  const audienceLink = `/brands/${brandId}/market?tab=audience${job?.audience ? `&audience=${encodeURIComponent(job.audience)}` : ""}`;
  const quotaLimited = /(?:rate limit|session limit)/i.test(job?.error ?? "");
  const quotaReset = job?.error.match(/\bresets\s+(\d{1,2}:\d{2}\s*(?:am|pm)?(?:\s*\([\w/-]+\))?)/i)?.[1].trim();
  const statusText = quotaLimited
    ? `The model subscription reached its limit. ${quotaReset ? `Try again after ${quotaReset}.` : "Try again after the quota resets."} Saved preparation can be reused.`
    : job?.error ? problemText(job.error) : progressText(job?.summary || job?.message);

  useEffect(() => {
    if (!running) return;
    let cancelled = false;
    const stopPolling = startVisiblePolling(async () => {
      try {
        const next = await api.getMarketJob(brandId);
        if (cancelled) return;
        setConnectionLost(false);
        if (next?.kind !== "first_campaign") {
          setJob((current) => current && {
            ...current,
            state: "failed",
            error: "Live status is no longer available. Resume preparation to pick up saved work.",
          });
          return;
        }
        setJob(next);
        if (next.state !== "running") {
          refreshPage();
          return;
        }
      } catch {
        if (cancelled) return;
        setConnectionLost(true);
      }
    }, 5000);
    return () => {
      cancelled = true;
      stopPolling();
    };
  }, [brandId, running]);

  async function prepare(event: React.FormEvent) {
    event.preventDefault();
    const brief = objective.trim() || defaultObjective;
    if (starting || running) return;
    setStarting(true);
    try {
      setJob(await api.prepareFirstCampaign(brandId, {
        objective: brief.length < 10 ? `${defaultObjective} ${brief}` : brief,
        offer_page_url: productUrl ? null : offerPage.trim() || null,
        sender_name: senderName.trim(),
      }));
      setAnother(false);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not start preparation.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <Card>
      <CardHeader><CardTitle>{isFollowUp ? "Prepare another email" : productUrl ? "Prepare a product campaign" : "Prepare a first campaign"}</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        {job && (
          <div role="status" className="space-y-2">
            <p className="font-medium">{job.campaign_id ? "Your brief is ready to review" : running ? "Preparing your email brief" : job.state === "failed" ? "Preparation stopped" : "No brief ready for this objective"}</p>
            {Boolean(activeSteps?.length) && <p className="sr-only">In progress: {activeSteps?.join(". ")}</p>}
            {job.audience && <p>{running && (job.audience_attempt ?? 0) > 1 ? "Checking another audience: " : ""}{job.audience}</p>}
            <p className="text-muted-foreground">{statusText}</p>
            {connectionLost && <p className="text-muted-foreground">Reconnecting. The checklist shows the last update.</p>}
          </div>
        )}
        {steps && (
          <ol aria-label="Preparation steps" className="divide-y rounded-lg border px-3">
            {steps.map(({ id, label, state }) => (
              <li key={id} className="flex items-start justify-between gap-3 py-2">
                <span>{label}</span>
                <span className={`shrink-0 text-xs ${stepLabels[state].color}`}>{stepLabels[state].text}</span>
              </li>
            ))}
          </ol>
        )}
        {running && (
          <p className="text-muted-foreground">Preparation continues in the background. Return to this brand’s Overview to see progress or review the brief when it’s ready.</p>
        )}
        {job?.campaign_id && (
          <div className="flex flex-wrap gap-2">
            <Link href={`/campaigns/${job.campaign_id}`} className={buttonVariants({ size: "sm" })}>Review and generate email</Link>
            <Link href={audienceLink} className={buttonVariants({ size: "sm", variant: "outline" })}>Check the sources</Link>
            {productUrl && !another && (
              <Button variant="outline" size="sm" onClick={() => {
                setDirections(null);
                setSender(null);
                setAnother(true);
              }}>Start a new brief</Button>
            )}
          </div>
        )}
        {!running && (!job?.campaign_id || another) && (
          <form onSubmit={prepare} className="space-y-3">
            <p className="text-muted-foreground">
              {productUrl ? (isFollowUp ? "Describe what changes for this email. We can reuse this product’s saved sources and current research."
                : job ? "Try a narrower brief or review a different audience. Saved analyses can be reused."
                : "We read the selected product page, compare competing offers and prepare a brief for one acquisition email.")
                : job ? "Continue with your saved work. If the evidence is missing a product detail, add the page that documents it. You can also narrow your brief or review another audience."
                : "We read your sources, compare a few audiences and check the evidence for the strongest one. You can review the recommendation before generating one email."}
            </p>
            {!productUrl && <div className="space-y-1.5">
              <Label htmlFor="first-campaign-offer">Direct offer page (optional)</Label>
              <Input id="first-campaign-offer" type="url" pattern="https?://.+" maxLength={2083}
                value={offerPage} onChange={(event) => setOfferPage(event.target.value)}
                placeholder="https://your-site.com/products/your-offer" />
              <p className="text-xs text-muted-foreground">Add the product, pricing or signup page that supports this email.</p>
            </div>}
            <Label htmlFor="first-campaign-objective">{isFollowUp ? "What changes for this email? (optional)" : "Additional directions (optional)"}</Label>
            <Textarea
              id="first-campaign-objective"
              value={objective}
              onChange={(event) => setDirections(event.target.value)}
              placeholder={defaultObjective}
              maxLength={2000}
            />
            <div className="space-y-1.5">
              <Label htmlFor="first-campaign-sender">Sender name (optional)</Label>
              <Input id="first-campaign-sender" value={senderName} maxLength={256}
                onChange={(event) => setSender(event.target.value)} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={starting}>
                {starting ? "Starting…" : isFollowUp ? "Prepare another email" : job ? (offerPage.trim() ? "Add page and continue" : "Resume preparation") : "Prepare campaign"}
              </Button>
              {job && (
                <Link href={audienceLink} className={buttonVariants({ variant: "outline" })}>
                  Review audiences
                </Link>
              )}
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
