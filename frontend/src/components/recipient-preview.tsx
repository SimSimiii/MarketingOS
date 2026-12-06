"use client";

import { Fragment, useState } from "react";
import { ArrowUpRight, MailOpen } from "lucide-react";
import { SourceReviewDetails } from "@/components/source-review-details";
import type { ApiSchemas } from "@/lib/api-schema";
import { emailDestination, reviewPassages, type EmailParts } from "@/lib/email-parts";

type Review = Pick<ApiSchemas["DraftReviewRead"], "decision" | "sources">;

export function RecipientPreview({ parts, sender, destination, nextStep, review }: {
  parts: EmailParts;
  sender?: string;
  destination?: string;
  nextStep?: string;
  review?: Review;
}) {
  const [selected, setSelected] = useState<number | null>(null);
  const decision = review?.decision;
  const claims = decision?.claims ?? [];
  const claim = selected === null ? undefined : claims[selected];
  const link = emailDestination(parts.body, destination);
  const passages = reviewPassages(parts.body, claims.map(({ text }) => text));

  return (
    <details className="group rounded-xl border border-violet-400/25 bg-violet-400/5">
      <summary className="flex cursor-pointer items-center gap-3 p-4 text-sm">
        <MailOpen className="size-5 shrink-0 text-violet-300" aria-hidden="true" />
        <span className="min-w-0">
          <span className="block font-medium">Preview as recipient</span>
          <span className="mt-1 block max-w-[32ch] truncate text-muted-foreground sm:max-w-[44ch]">
            {[sender, parts.subject, parts.preview].filter(Boolean).join(" · ")}
          </span>
        </span>
      </summary>
      <div className="grid gap-3 border-t border-violet-400/15 p-3 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <div className="min-w-0 rounded-lg bg-background p-4">
          <div className="mx-auto max-w-[22rem] space-y-1 border-b pb-3">
            <p className="truncate text-xs text-muted-foreground">{sender || "Sender set in your email tool"}</p>
            <p className="truncate text-sm font-semibold" title={parts.subject}>{parts.subject}</p>
            {parts.preview && <p className="truncate text-xs text-muted-foreground" title={parts.preview}>{parts.preview}</p>}
          </div>
          <div className="mx-auto max-w-[22rem] whitespace-pre-wrap [overflow-wrap:anywhere] pt-3 text-sm leading-6">
            {passages.map(({ text, claimIndex }, index) => claimIndex === null
              ? <Fragment key={index}>{text}</Fragment>
              : <button
                  type="button"
                  key={index}
                  aria-pressed={selected === claimIndex}
                  aria-label={`Review source for: ${text}`}
                  className="inline cursor-pointer rounded bg-violet-400/10 text-left text-violet-200 underline decoration-violet-400/50 underline-offset-2 aria-pressed:bg-violet-400/30"
                  onClick={() => setSelected(claimIndex)}
                >{text}</button>)}
          </div>
        </div>
        <div className="min-w-0 space-y-3">
          <section aria-label="Destination" className="rounded-lg border p-3 text-sm">
            <h4 className="font-medium">After the click</h4>
            {link ? (
              <>
                <a className="mt-1 inline-flex items-baseline gap-1 break-all text-violet-300 underline" href={link.url} target="_blank" rel="noreferrer">
                  {link.label} <ArrowUpRight className="size-3 shrink-0" aria-hidden="true" />
                </a>
                <p className="mt-1 break-all text-xs text-muted-foreground">{link.url}</p>
                {nextStep && destination === link.url && <p className="mt-2 text-muted-foreground">{nextStep}</p>}
              </>
            ) : <p className="mt-1 text-muted-foreground">No destination link in this draft.</p>}
          </section>
          {decision && claims.length > 0 && (
            <section aria-label="Claim sources" className="rounded-lg border p-3">
              <h4 className="mb-2 text-sm font-medium">Sources for this draft</h4>
              <div aria-live="polite">
                {claim ? <SourceReviewDetails decision={{ ...decision, summary: "", claims: [claim], findings: [] }} sources={review?.sources} />
                  : <p className="text-sm text-muted-foreground">
                      {passages.some(({ claimIndex }) => claimIndex !== null)
                        ? "Select a highlighted passage to see its source review."
                        : "See the full source review for claims outside the email body."}
                    </p>}
              </div>
            </section>
          )}
        </div>
      </div>
    </details>
  );
}
