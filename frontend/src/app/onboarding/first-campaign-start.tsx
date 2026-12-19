"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useRef, useState } from "react";

import { AuthWordmark } from "@/components/auth-form";
import { AcquisitionSteps } from "@/components/acquisition-steps";
import { BetaAccessNotice } from "@/components/beta-access-notice";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api-client";
import { DEFAULT_FIRST_CAMPAIGN_OBJECTIVE } from "@/lib/first-campaign";
import { refreshPage } from "@/lib/page-data";

function websiteAddress(value: string): URL | null {
  const text = value.trim();
  if (!text || text.length > 2048) return null;
  try {
    const url = new URL(/^[a-z][a-z\d+.-]*:\/\//i.test(text) ? text : `https://${text}`);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    if (!url.hostname.includes(".")) return null;
    url.hash = "";
    return url;
  } catch {
    return null;
  }
}

export function FirstCampaignStart() {
  const router = useRouter();
  const submitting = useRef(false);
  const [website, setWebsite] = useState("");
  const [name, setName] = useState("");
  const [status, setStatus] = useState<"idle" | "saving" | "starting" | "redirecting">("idle");
  const [brandId, setBrandId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const address = websiteAddress(website);
  const suggestedName = address?.hostname.replace(/^www\./, "") ?? "";
  const busy = status !== "idle";

  function openBrand(id: string) {
    setStatus("redirecting");
    refreshPage();
    router.replace(`/brands/${id}/`);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    if (!address) {
      setError("Enter a public website address, for example yourbusiness.com.");
      return;
    }

    submitting.current = true;
    setError("");
    setStatus("saving");
    let savedId = brandId;
    try {
      if (!savedId) {
        const brands = await api.listBrands();
        const existing = brands.find((brand) => brand.website_url
          && websiteAddress(brand.website_url)?.href === address.href);
        if (existing) {
          openBrand(existing.id);
          return;
        }
        const brand = await api.createBrand({ name: name.trim() || suggestedName, website_url: address.href });
        savedId = brand.id;
        setBrandId(savedId);
      } else {
        const job = await api.getMarketJob(savedId, "first_campaign");
        if (job?.state === "running" || (job?.kind === "first_campaign" && job.campaign_id)) {
          openBrand(savedId);
          return;
        }
      }

      setStatus("starting");
      await api.prepareFirstCampaign(savedId, {
        objective: DEFAULT_FIRST_CAMPAIGN_OBJECTIVE,
        review_offer_first: true,
      });
      openBrand(savedId);
    } catch (issue) {
      setStatus("idle");
      setError(issue instanceof Error ? issue.message : "Something went wrong. Please try again.");
    } finally {
      submitting.current = false;
    }
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-[42rem] flex-col justify-center px-5 py-10 sm:px-8">
      <header className="mb-6 flex items-center justify-between gap-3">
        <Link href="/" aria-label="MarketingOS home"><AuthWordmark /></Link>
        <Link href="/brands?new=1" className="text-sm text-muted-foreground underline-offset-4 hover:underline">
          Set up manually
        </Link>
      </header>
      <BetaAccessNotice className="mb-4" />
      <section className="studio-hero rounded-3xl border px-5 py-7 sm:px-10 sm:py-10">
        <h1 className="font-display text-4xl leading-tight sm:text-5xl">Create your first campaign</h1>
        <p className="mt-3 max-w-md text-sm leading-relaxed text-muted-foreground sm:text-base">
          Enter your website to prepare one acquisition email. You’ll confirm the offer, choose a buyer and a reason to buy, then export the email for your sending tool.
        </p>
        <div className="mt-5"><AcquisitionSteps current="Offer" /></div>
        <form onSubmit={submit} className="mt-7 space-y-4">
          <div className="space-y-2">
            <Label htmlFor="onboarding-site">Your website</Label>
            <Input id="onboarding-site" name="website" type="text" inputMode="url" autoComplete="url"
              maxLength={2048} placeholder="yourbusiness.com" required disabled={busy || Boolean(brandId)}
              value={website} onChange={(event) => {
                setWebsite(event.target.value);
                setError("");
              }} />
          </div>
          <div className="space-y-2">
            <Label htmlFor="onboarding-name">Business name (optional)</Label>
            <Input id="onboarding-name" name="name" autoComplete="organization" maxLength={160}
              placeholder={suggestedName || "Your business name"} disabled={busy || Boolean(brandId)}
              value={name} onChange={(event) => setName(event.target.value)} />
          </div>
          {error && <p role="alert" className="text-sm text-amber-200">{error}</p>}
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" disabled={busy}>
              {busy ? "Starting…" : brandId ? "Retry offer analysis" : "Analyze my offer"}
            </Button>
            {brandId && status === "idle" && (
              <Link href={`/brands/${brandId}/`} className="text-sm underline underline-offset-4">
                Open saved brand
              </Link>
            )}
          </div>
          {busy ? (
            <p role="status" className="text-sm text-muted-foreground">
              {status === "saving" ? "Saving your business…" : status === "starting" ? "Starting your research…" : "Opening your brand overview…"}
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">
              Next: MarketingOS reads your website and shows what it understands about your offer. You can correct it before audience research starts.
            </p>
          )}
        </form>
      </section>
      <Link href="/help/" className="mt-4 text-center text-sm text-violet-300 underline underline-offset-4">Need help? Report a problem</Link>
    </div>
  );
}
