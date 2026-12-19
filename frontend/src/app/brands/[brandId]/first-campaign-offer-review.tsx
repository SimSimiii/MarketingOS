"use client";

import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { ApiSchemas } from "@/lib/api-schema";

function sourceLink(value: string) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export function FirstCampaignOfferReview({ review, focus, busy, onContinue }: {
  review: ApiSchemas["FirstCampaignOfferReview"];
  focus: string;
  busy: boolean;
  onContinue: (focus: string, page: string) => Promise<void>;
}) {
  const missingOffer = !review.description.trim() && !review.evidence?.length;
  const [editing, setEditing] = useState(missingOffer);
  const [correction, setCorrection] = useState(focus);
  const [page, setPage] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onContinue(correction.trim(), page.trim());
  }

  return (
    <section aria-labelledby="offer-review-title" className="space-y-5">
      <div>
        <h3 id="offer-review-title" className="text-lg font-semibold">Confirm what you sell</h3>
        <p className="mt-1 text-muted-foreground">
          We’ve read your website. Check the summary below; if it matches the offer you want to promote, confirm it to find potential buyers.
        </p>
      </div>
      <p className="rounded-lg border bg-muted/30 p-4 leading-relaxed">
        {review.description || "We couldn’t summarize what you sell from the material we found."}
      </p>
      {Boolean(review.evidence?.length) && (
        <details className="rounded-lg border px-4 py-3">
          <summary className="cursor-pointer font-medium">Excerpts from your sources</summary>
          <ul className="mt-3 space-y-3">
            {review.evidence?.map(({ id, quote, source }) => {
              const href = sourceLink(source);
              return (
                <li key={id} className="space-y-1">
                  <blockquote className="border-l pl-3 text-muted-foreground">{quote}</blockquote>
                  {href ? <a href={href} target="_blank" rel="noreferrer" className="underline underline-offset-4">Open source page</a>
                    : source && <p className="break-all text-xs text-muted-foreground">{source}</p>}
                </li>
              );
            })}
          </ul>
        </details>
      )}
      {!review.has_documented_action && (
        <p className="rounded-lg border border-amber-400/25 bg-amber-400/5 p-3 text-amber-200">
          We haven’t found where a buyer can take the next step. Add a direct page that explains how to buy, book, or get started.
        </p>
      )}
      {focus && !editing && (
        <p className="break-words text-muted-foreground">
          <span className="font-medium text-foreground">Your campaign focus</span><br />{focus}
        </p>
      )}
      {editing ? (
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="offer-review-focus">What should we correct or focus on?</Label>
            <Textarea id="offer-review-focus" maxLength={600} disabled={busy}
              value={correction} onChange={(event) => setCorrection(event.target.value)}
              placeholder="Promote our monthly maintenance plan. First-time setup is sold separately." />
            <p className="text-xs text-muted-foreground">Your note guides the campaign. Offer facts still need a source.</p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="offer-review-page">{missingOffer ? "Page that documents the offer" : "Supporting page (optional)"}</Label>
            <Input id="offer-review-page" type="url" pattern="https?://.+" maxLength={2048}
              required={missingOffer} disabled={busy} placeholder="https://your-site.com/offer"
              value={page} onChange={(event) => setPage(event.target.value)} />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy || (!correction.trim() && !page.trim() && !focus)}>
              {busy ? "Starting…" : "Save and find audiences"}
            </Button>
            {!missingOffer && <Button type="button" variant="outline" disabled={busy} onClick={() => setEditing(false)}>Cancel</Button>}
          </div>
        </form>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button type="button" disabled={busy} onClick={() => void onContinue(focus, "")}>
              {busy ? "Starting…" : "Confirm offer & find audiences"}
          </Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => {
            setCorrection(focus);
            setPage("");
            setEditing(true);
          }}>
            Correct a detail or add a source
          </Button>
        </div>
      )}
    </section>
  );
}
