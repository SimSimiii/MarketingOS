"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { splitEmail } from "@/lib/email-parts";

const PREVIEW_POLICY = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:;">`;

export function ClientReviewView() {
  const [token, setToken] = useState("");
  const [review, setReview] = useState<ApiSchemas["ClientReviewRead"] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [design, setDesign] = useState(false);

  useEffect(() => {
    let active = true;
    function load() {
      const current = window.location.hash.slice(1);
      setToken(current);
      setReview(null);
      setRequesting(false);
      setFeedback("");
      setDesign(false);
      setError("");
      if (!/^[a-f0-9]{32}\.[a-f0-9]{64}$/.test(current)) {
        setError("Open the full review link from the sender.");
        return;
      }
      api.getSharedReview(current).then((value) => {
        if (active && window.location.hash.slice(1) === current) setReview(value);
      }).catch((failure) => {
        if (active && window.location.hash.slice(1) === current) {
          setError(failure instanceof Error ? failure.message : "The review could not be loaded.");
        }
      });
    }
    load();
    window.addEventListener("hashchange", load);
    return () => { active = false; window.removeEventListener("hashchange", load); };
  }, []);

  async function submit(decision: ApiSchemas["ClientReviewSubmit"]["decision"]) {
    setBusy(true);
    setError("");
    try {
      const next = await api.submitSharedReview(token, { decision, feedback: decision === "approved" ? "" : feedback });
      if (window.location.hash.slice(1) === token) setReview(next);
    } catch (failure) {
      if (window.location.hash.slice(1) !== token) return;
      if (failure instanceof ApiError && failure.status === 409) {
        const latest = await api.getSharedReview(token).catch(() => null);
        if (window.location.hash.slice(1) !== token) return;
        setReview(latest);
      } else if (failure instanceof ApiError && [404, 410].includes(failure.status)) {
        setReview(null);
      }
      setError(failure instanceof Error ? failure.message : "The response could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  const email = review?.email;
  const parts = email ? splitEmail(email.content) : null;
  return (
    <div className="mx-auto max-w-6xl px-5 py-10 sm:px-8 sm:py-14">
      <header className="mb-8">
        <p className="mb-2 text-sm font-medium text-muted-foreground">MarketingOS</p>
        <h1 className="font-display text-4xl sm:text-5xl">Review your acquisition email</h1>
      </header>
      {error && <p role="alert" className="mb-4 text-sm text-red-300">{error}</p>}
      {!email || !review ? (!error && <p role="status">Loading email…</p>) : (
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
          <section aria-label="Email preview" className="min-w-0 overflow-hidden rounded-xl border bg-card">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b p-5 sm:p-6">
              <div className="min-w-0">
                <p className="text-sm text-muted-foreground">Subject</p>
                <h2 className="mt-1 break-words text-xl font-semibold">{parts?.subject || email.title}</h2>
                {parts?.preview && <p className="mt-2 text-sm text-muted-foreground">{parts.preview}</p>}
              </div>
              {email.content_html && (
                <Button variant="outline" size="sm" onClick={() => setDesign((open) => !open)}>
                  {design ? "View text" : "View design"}
                </Button>
              )}
            </div>
            {design && email.content_html ? (
              <iframe
                title="Email design preview" sandbox="" referrerPolicy="no-referrer"
                srcDoc={PREVIEW_POLICY + email.content_html} className="h-[38rem] w-full bg-white"
              />
            ) : (
              <div className="whitespace-pre-wrap break-words p-5 text-[0.9375rem] leading-7 sm:p-6">
                {parts?.body ?? email.content}
              </div>
            )}
          </section>
          <aside className="min-w-0 space-y-5">
            <section aria-labelledby="review-context" className="space-y-4 rounded-xl border bg-card p-5">
              <h2 id="review-context" className="text-lg font-semibold">Audience and buying argument</h2>
              <dl className="space-y-3 break-words text-sm leading-6">
                <div><dt className="text-muted-foreground">Audience</dt><dd>{email.audience}</dd></div>
                <div><dt className="text-muted-foreground">Argument</dt><dd>{email.argument}</dd></div>
                {email.buyer_reason && email.buyer_reason !== email.argument && (
                  <div><dt className="text-muted-foreground">Why it matters</dt><dd>{email.buyer_reason}</dd></div>
                )}
              </dl>
              <h3 className="text-sm font-semibold">Supporting evidence</h3>
              <ul className="space-y-4">
                {email.proof.map((evidence, index) => (
                  <li key={index} className="break-words border-l-2 border-primary/50 pl-3 text-sm leading-6">
                    <blockquote>{evidence.quote}</blockquote>
                    {evidence.conditions.length > 0 && (
                      <p className="text-muted-foreground">{evidence.conditions.join(" · ")}</p>
                    )}
                    {evidence.source && (
                      <a href={evidence.source} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
                        View source
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </section>
            <section aria-labelledby="review-decision" className="space-y-4 rounded-xl border bg-card p-5">
              <h2 id="review-decision" className="text-lg font-semibold">Your response</h2>
              {review.decision === "approved" ? (
                <p role="status">You approved this version.</p>
              ) : review.decision === "changes_requested" ? (
                <>
                  <p role="status">Your change request has been saved for the sender.</p>
                  <p className="whitespace-pre-wrap break-words text-sm text-muted-foreground">{review.feedback}</p>
                </>
              ) : requesting ? (
                <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); void submit("changes_requested"); }}>
                  <label htmlFor="client-feedback" className="block text-sm font-medium">What should change?</label>
                  <Textarea id="client-feedback" required maxLength={500} value={feedback}
                    placeholder="For example, shorten the opening and keep the proof."
                    onChange={(event) => setFeedback(event.target.value)} />
                  <div className="flex flex-wrap gap-2">
                    <Button type="submit" disabled={busy || !feedback.trim()}>Send change request</Button>
                    <Button type="button" variant="ghost" onClick={() => setRequesting(false)} disabled={busy}>Cancel</Button>
                  </div>
                </form>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button onClick={() => void submit("approved")} disabled={busy}>Approve email</Button>
                  <Button variant="outline" onClick={() => setRequesting(true)} disabled={busy}>Request a change</Button>
                </div>
              )}
            </section>
          </aside>
        </div>
      )}
    </div>
  );
}
