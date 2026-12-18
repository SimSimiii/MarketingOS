"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { CheckCircle2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError, readAccessToken } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import type { GeneratedAsset } from "@/lib/types";

type Prompt = ApiSchemas["BetaFeedbackPrompt"];
type Usability = ApiSchemas["BetaFeedbackSubmit"]["usability"];
type PaidInterest = ApiSchemas["BetaFeedbackSubmit"]["paid_interest"];

const usabilityOptions: { value: Usability; label: string }[] = [
  { value: "ready_to_use", label: "Ready to use" },
  { value: "needs_changes", label: "I'd use it after some changes" },
  { value: "would_not_use", label: "I wouldn't use it" },
];
const interestOptions: { value: PaidInterest; label: string }[] = [
  { value: "yes", label: "Yes" },
  { value: "maybe", label: "Maybe, depending on price" },
  { value: "no", label: "No" },
  { value: "too_early", label: "Too early to tell" },
];

function ChoiceGroup<T extends string>({ question, options, value, onChange, disabled }: {
  question: string;
  options: { value: T; label: string }[];
  value: T | null;
  onChange: (value: T) => void;
  disabled: boolean;
}) {
  const name = useId();
  return (
    <fieldset disabled={disabled} className="space-y-2">
      <legend className="mb-1 text-sm font-medium">{question}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label key={option.value} className="flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm has-checked:border-violet-400 has-checked:bg-violet-400/10">
            <input type="radio" name={name} value={option.value} checked={value === option.value}
              onChange={() => onChange(option.value)} className="size-4 shrink-0 accent-violet-400" />
            {option.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function FirstEmailFeedback({ executionId, asset }: { executionId: string; asset: GeneratedAsset }) {
  const contentKey = JSON.stringify([asset.id, asset.title, asset.content, asset.content_html]);
  const [snapshot, setSnapshot] = useState<{ key: string; prompt: Prompt | null } | null>(null);
  const [reload, setReload] = useState(0);
  const [usability, setUsability] = useState<Usability | null>(null);
  const [interest, setInterest] = useState<PaidInterest | null>(null);
  const [improvement, setImprovement] = useState("");
  const [collapsed, setCollapsed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const titleId = useId();
  const improvementId = useId();
  const prompt = snapshot?.key === contentKey && snapshot.prompt?.asset_id === asset.id ? snapshot.prompt : null;

  useEffect(() => {
    if (!readAccessToken()) return;
    let active = true;
    api.invalidate();
    api.getBetaFeedback(executionId).then((value) => {
      if (active) setSnapshot({ key: contentKey, prompt: value });
    }).catch(() => {
      // Feedback is optional and a failed lookup must not hide the email.
      if (active) setSnapshot({ key: contentKey, prompt: null });
    });
    return () => { active = false; };
  }, [executionId, contentKey, reload]);

  if (!prompt) return null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!prompt || !usability || !interest || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await api.submitBetaFeedback(executionId, {
        asset_id: asset.id, email_version: prompt.email_version, usability,
        paid_interest: interest, improvement: improvement.trim(),
      });
      setSnapshot({ key: contentKey, prompt: { ...prompt, response } });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not save your feedback. Please try again.");
      if (failure instanceof ApiError && failure.status === 409) setReload((value) => value + 1);
    } finally { setBusy(false); }
  }

  if (prompt.response) return (
    <div role="status" className="flex items-center gap-2 rounded-xl border border-emerald-400/20 bg-emerald-400/5 p-4 text-sm">
      <CheckCircle2 className="size-5 shrink-0 text-emerald-300" aria-hidden="true" />
      <p>Thank you. Your first-email feedback has been saved.</p>
    </div>
  );

  if (collapsed) return <Button type="button" variant="outline" onClick={() => setCollapsed(false)}>Give first-email feedback</Button>;

  return (
    <section aria-labelledby={titleId} className="space-y-4 rounded-2xl border border-violet-400/25 bg-violet-400/5 p-5 sm:p-6">
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 id={titleId} className="text-base font-semibold">How was your first email?</h3>
          <p className="mt-1 text-sm text-muted-foreground">Your feedback helps us improve MarketingOS during the private beta.</p>
        </div>
        <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => setCollapsed(true)}>Not now</Button>
      </header>
      <form className="space-y-5" onSubmit={submit}>
        <ChoiceGroup question="How usable is this email for your campaign?" options={usabilityOptions} value={usability} onChange={setUsability} disabled={busy} />
        <div className="space-y-2">
          <label htmlFor={improvementId} className="text-sm font-medium">What is the one thing we should improve? <span className="font-normal text-muted-foreground">(optional)</span></label>
          <Textarea id={improvementId} maxLength={600} value={improvement} onChange={(event) => setImprovement(event.target.value)}
            disabled={busy} placeholder="For example, the audience, selling argument or wording." />
        </div>
        <ChoiceGroup question="Based on this experience, would you consider a paid version of MarketingOS?" options={interestOptions} value={interest} onChange={setInterest} disabled={busy} />
        {error && <p role="alert" className="text-sm text-amber-200">{error}</p>}
        <Button type="submit" disabled={busy || !usability || !interest}>{busy ? "Saving…" : "Send feedback"}</Button>
      </form>
    </section>
  );
}
