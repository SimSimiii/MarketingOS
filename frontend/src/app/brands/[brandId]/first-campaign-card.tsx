"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Button, buttonVariants } from "@/components/ui/button";
import { AcquisitionSteps } from "@/components/acquisition-steps";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { DEFAULT_FIRST_CAMPAIGN_OBJECTIVE } from "@/lib/first-campaign";
import { refreshPage } from "@/lib/page-data";
import { startVisiblePolling } from "@/lib/visible-polling";
import type { MarketJob } from "@/lib/types";

import { FirstCampaignArgumentStep } from "./first-campaign-argument-step";
import { FirstCampaignAudienceReview } from "./first-campaign-audience-review";
import { FirstCampaignOfferReview } from "./first-campaign-offer-review";
import { FirstCampaignProgress } from "./first-campaign-progress";

export function FirstCampaignCard({ brandId, initialJob, productUrl, hasCampaigns, defaults }: {
  brandId: string;
  initialJob: MarketJob | null;
  productUrl?: string;
  hasCampaigns?: boolean;
  defaults?: ApiSchemas["CampaignPreferences"] | null;
}) {
  const [job, setJob] = useState(initialJob);
  const [directions, setDirections] = useState<string | null>(initialJob?.campaign_id || !initialJob?.objective
    ? null : initialJob.objective === DEFAULT_FIRST_CAMPAIGN_OBJECTIVE ? "" : initialJob.objective);
  const [sender, setSender] = useState<string | null>(initialJob?.sender_name ?? null);
  const [another, setAnother] = useState(false);
  const [offerPage, setOfferPage] = useState("");
  const [resumePage, setResumePage] = useState<string | null>(null);
  const [editBrief, setEditBrief] = useState(false);
  const [starting, setStarting] = useState(false);
  const [connectionLost, setConnectionLost] = useState(false);
  const running = job?.state === "running";
  const offerReview = !running ? job?.offer_review : null;
  const audienceReview = !running ? job?.audience_review : null;
  const preparedCampaign = !running && !offerReview && !audienceReview && job?.review_offer_first ? job.campaign_id : null;
  const objective = directions ?? defaults?.directions ?? "";
  const senderName = sender ?? defaults?.sender_name ?? "";
  const isFollowUp = Boolean(productUrl && (hasCampaigns || job?.campaign_id));
  const canResume = Boolean(job && !running && !offerReview && !audienceReview && !job.campaign_id && job.objective);
  const audienceLink = `/brands/${brandId}/market?tab=audience${job?.audience ? `&audience=${encodeURIComponent(job.audience)}` : ""}`;

  useEffect(() => {
    if (!running) return;
    let cancelled = false;
    const stopPolling = startVisiblePolling(async () => {
      try {
        const next = await api.getMarketJob(brandId, "first_campaign");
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
    const brief = objective.trim() || DEFAULT_FIRST_CAMPAIGN_OBJECTIVE;
    if (starting || running) return;
    setStarting(true);
    try {
      setJob(await api.prepareFirstCampaign(brandId, {
        objective: brief.length < 10 ? `${DEFAULT_FIRST_CAMPAIGN_OBJECTIVE} ${brief}` : brief,
        offer_page_url: productUrl ? null : offerPage.trim() || null,
        sender_name: senderName.trim(),
        review_offer_first: job?.review_offer_first ?? (!hasCampaigns && !productUrl),
      }));
      setAnother(false);
      setEditBrief(false);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not start preparation.");
    } finally {
      setStarting(false);
    }
  }

  async function resumePreparation(event: React.FormEvent) {
    event.preventDefault();
    if (!job || starting || running) return;
    setStarting(true);
    try {
      const next = await api.prepareFirstCampaign(brandId, {
        objective: job.objective || DEFAULT_FIRST_CAMPAIGN_OBJECTIVE,
        resume_preparation: true,
        ...(resumePage !== null && !productUrl ? { offer_page_url: resumePage.trim() || null } : {}),
      });
      setJob(next);
      setResumePage(null);
      setEditBrief(false);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not resume preparation.");
    } finally {
      setStarting(false);
    }
  }

  async function continueOffer(focus: string, page: string) {
    if (!offerReview || !job || starting) return;
    setStarting(true);
    try {
      setJob(await api.prepareFirstCampaign(brandId, {
        objective: job.objective || DEFAULT_FIRST_CAMPAIGN_OBJECTIVE,
        confirmed_offer: offerReview.fingerprint,
        offer_focus: focus,
        offer_page_url: page || null,
      }));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not continue to audience research.");
      const current = await api.getMarketJob(brandId, "first_campaign").catch(() => null);
      if (current?.kind === "first_campaign") setJob(current);
    } finally {
      setStarting(false);
    }
  }

  async function continueAudience(selection: { selected_audience: string } | { custom_audience: ApiSchemas["UserAudienceRequest"] } | { revisit_offer: true } | { explore_audiences: true }) {
    if (!audienceReview || !job || starting) return;
    setStarting(true);
    try {
      setJob(await api.prepareFirstCampaign(brandId, {
        objective: job.objective || DEFAULT_FIRST_CAMPAIGN_OBJECTIVE,
        confirmed_audience_review: audienceReview.fingerprint,
        ...selection,
      }));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not continue with this audience.");
      const current = await api.getMarketJob(brandId, "first_campaign").catch(() => null);
      if (current?.kind === "first_campaign") setJob(current);
    } finally {
      setStarting(false);
    }
  }

  return (
    <Card id="acquisition-journey" className="scroll-mt-24 border-violet-400/30">
      <CardHeader><CardTitle>{isFollowUp ? "Prepare another email" : productUrl ? "Prepare a product campaign" : "Prepare a first campaign"}</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        {!preparedCampaign && (job?.review_offer_first || !hasCampaigns) && (
          <AcquisitionSteps current={audienceReview || (!offerReview && job?.preparation_steps?.offer_review && job.preparation_steps.offer_review !== "needs_input") ? "Audience" : "Offer"} />
        )}
        {offerReview && (
          <>
          {job?.selected_audience && <p className="text-muted-foreground">Saved audience choice: {job.selected_audience}. Confirm the updated offer to continue.</p>}
          <FirstCampaignOfferReview
            key={offerReview.fingerprint}
            review={offerReview}
            focus={job?.offer_focus ?? ""}
            busy={starting}
            onContinue={continueOffer}
          />
          </>
        )}
        {audienceReview && (
          <FirstCampaignAudienceReview key={audienceReview.fingerprint} review={audienceReview}
            summary={job?.summary} busy={starting} onSelect={continueAudience} />
        )}
        {preparedCampaign && (
          <FirstCampaignArgumentStep key={preparedCampaign} campaignId={preparedCampaign} brandId={brandId}
            expectedAudience={job?.selected_audience || job?.audience || ""} />
        )}
        {job && !offerReview && !audienceReview && !preparedCampaign && (
          <FirstCampaignProgress job={job} connectionLost={connectionLost} />
        )}
        {job?.campaign_id && !preparedCampaign && (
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
        {canResume && job && !editBrief && (
          <form onSubmit={resumePreparation} className="space-y-3 rounded-xl border border-violet-400/30 bg-violet-400/5 p-4">
            <p className="font-semibold">Continue your saved work</p>
            <p className="text-muted-foreground">Resume the unfinished step with your existing brief, offer and audience. You only need to add a page if important product evidence is missing.</p>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={starting}>{starting ? "Resuming…" : "Resume preparation"}</Button>
              <Button type="button" variant="outline" disabled={starting} onClick={() => setEditBrief(true)}>Change brief</Button>
            </div>
            {!productUrl && (
              <div className="space-y-2">
                <Label htmlFor="resume-offer-page">Supporting page (optional)</Label>
                <Input id="resume-offer-page" type="url" pattern="https?://.+" maxLength={2083}
                  value={resumePage ?? job.offer_page_url ?? ""}
                  disabled={starting} onChange={(event) => setResumePage(event.target.value)}
                  placeholder="https://your-site.com/products/your-offer" />
              </div>
            )}
          </form>
        )}
        {!running && !offerReview && !audienceReview && (!job?.campaign_id || another) && (!canResume || editBrief) && (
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
              placeholder={DEFAULT_FIRST_CAMPAIGN_OBJECTIVE}
              maxLength={2000}
            />
            <div className="space-y-1.5">
              <Label htmlFor="first-campaign-sender">Sender name (optional)</Label>
              <Input id="first-campaign-sender" value={senderName} maxLength={256}
                onChange={(event) => setSender(event.target.value)} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={starting}>
                {starting ? "Starting…" : isFollowUp ? "Prepare another email" : editBrief ? "Prepare updated brief" : job ? "Continue preparation" : "Prepare campaign"}
              </Button>
              {editBrief && <Button type="button" variant="outline" onClick={() => setEditBrief(false)}>Cancel</Button>}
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
