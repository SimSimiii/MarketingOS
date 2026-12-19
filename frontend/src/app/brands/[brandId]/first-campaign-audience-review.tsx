"use client";

import { type FormEvent, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { ApiSchemas } from "@/lib/api-schema";

type Choice = ApiSchemas["FirstCampaignAudienceChoice"];
type Review = ApiSchemas["FirstCampaignAudienceReview"];
type CustomAudience = ApiSchemas["UserAudienceRequest"];

function ChoiceDetails({ choice }: { choice: Choice }) {
  const label = {
    verified_fit: "Buyer need supported by research",
    exploratory: "Exploratory fit · supported offer",
    needs_research: "Needs audience research",
  }[choice.readiness];
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-violet-200">{label}</p>
      <p className="break-words font-medium text-foreground">{choice.name}</p>
      {choice.situation && <p className="break-words text-muted-foreground">{choice.situation}</p>}
      {choice.need && <p className="break-words"><span className="font-medium">What they need</span> · {choice.need}</p>}
      {!!choice.reasons?.length && (
        <div>
          <p className="font-medium">{choice.readiness === "needs_research" ? "Why it could fit" : "Why consider this audience"}</p>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-muted-foreground">
            {choice.reasons.map((reason, index) => <li key={index} className="break-words">{reason}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

export function FirstCampaignAudienceReview({ review, summary, busy, onSelect }: {
  review: Review;
  summary?: string;
  busy: boolean;
  onSelect: (selection: { selected_audience: string } | { custom_audience: CustomAudience } | { revisit_offer: true } | { explore_audiences: true }) => Promise<void>;
}) {
  const [selected, setSelected] = useState(review.recommended ?? "");
  const [custom, setCustom] = useState(false);
  const [organization, setOrganization] = useState("");
  const [workflow, setWorkflow] = useState("");
  const [need, setNeed] = useState("");
  const [name, setName] = useState("");
  const [signal, setSignal] = useState("");
  const [venue, setVenue] = useState("");
  const choices = review.choices ?? [];
  const hypothesis = review.hypothesis;
  const active = choices.find((choice) => choice.name === selected);
  const valid = Boolean(organization.trim() && workflow.trim() && need.trim());

  function refineHypothesis() {
    if (!hypothesis) return;
    setOrganization(hypothesis.organization ?? "");
    setWorkflow(hypothesis.workflow ?? "");
    setNeed(hypothesis.need ?? "");
    setName(`${hypothesis.name.slice(0, 110)} (refined)`);
    setSignal("");
    setVenue("");
    setCustom(true);
  }

  function submitCustom(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || busy) return;
    void onSelect({ custom_audience: {
      name: name.trim() || organization.trim().slice(0, 120),
      organization: organization.trim(),
      workflow: workflow.trim(),
      need: need.trim(),
      signals: signal.trim() ? [signal.trim()] : [],
      where: venue.trim() ? [venue.trim()] : [],
    } });
  }

  return (
    <section aria-labelledby="audience-review-title" className="space-y-5">
      <div>
        <h3 id="audience-review-title" className="text-lg font-semibold">Who should your email reach?</h3>
        <p className="mt-1 text-muted-foreground">
          {review.recommended
            ? "We’ve compared potential buyers. Select our recommendation or a supported alternative to see the buying argument for that audience."
            : summary || "Choose an audience to research or describe a buyer you want to reach."}
        </p>
      </div>
      {review.recommended && review.reason && (
        <p className="rounded-lg border bg-muted/30 p-3 break-words leading-relaxed">{review.reason}</p>
      )}
      {choices.length > 0 && (
        <fieldset className="space-y-3" disabled={busy || custom}>
          <legend className="sr-only">Choose your audience</legend>
          {choices.map((choice) => (
            <label key={choice.name} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-4 ${selected === choice.name && !custom ? "border-violet-400 bg-violet-400/10" : "bg-muted/20"}`}>
              <input type="radio" name="first-campaign-audience" aria-label={choice.name}
                className="mt-1 size-4 shrink-0 accent-violet-400" value={choice.name}
                checked={selected === choice.name} onChange={() => setSelected(choice.name)} />
              <div className="min-w-0 flex-1">
                {choice.name === review.recommended && <p className="mb-2 text-xs font-semibold text-violet-200">Recommended</p>}
                {choice.added_by === "user" && <p className="mb-2 text-xs text-muted-foreground">Your audience</p>}
                <ChoiceDetails choice={choice} />
              </div>
            </label>
          ))}
        </fieldset>
      )}
      {!custom && !choices.length && hypothesis && (
        <section className="space-y-3 rounded-xl border border-amber-400/25 bg-amber-400/5 p-4">
          <p className="text-xs font-medium text-amber-200">Audience hypothesis · needs more evidence</p>
          <p className="font-semibold">{hypothesis.name}</p>
          {hypothesis.workflow && <p className="break-words text-muted-foreground">{hypothesis.workflow}</p>}
          {hypothesis.need && <p className="break-words">What they may need: {hypothesis.need}</p>}
          {!!hypothesis.limitations?.length && <ul className="list-disc space-y-1 pl-4 text-sm text-muted-foreground">
            {hypothesis.limitations.map((reason) => <li key={reason}>{reason}</li>)}
          </ul>}
          <p className="text-sm text-muted-foreground">Refine this suggestion with what you know, or ask MarketingOS to look for other buyers using the saved offer.</p>
          <Button type="button" variant="outline" disabled={busy} onClick={refineHypothesis}>Refine this suggestion</Button>
        </section>
      )}
      {!custom ? (
        <div className="flex flex-wrap gap-2">
          {active && <Button disabled={busy} onClick={() => void onSelect({ selected_audience: active.name })}>
            {busy ? "Starting…" : active.readiness === "needs_research" ? "Research this audience" : "Confirm audience & choose argument"}
          </Button>}
          {!review.recommended && <Button type="button" variant={active ? "outline" : "default"} disabled={busy}
            onClick={() => void onSelect({ explore_audiences: true })}>{busy ? "Searching…" : "Explore other audiences"}</Button>}
          <Button variant="outline" disabled={busy} onClick={() => setCustom(true)}>
            Add my own audience
          </Button>
          <Button variant="ghost" disabled={busy} onClick={() => void onSelect({ revisit_offer: true })}>
            Back to offer
          </Button>
        </div>
      ) : (
        <form onSubmit={submitCustom} className="space-y-4 rounded-xl border p-4">
          <div>
            <p className="font-semibold">Describe the buyer you have in mind</p>
            <p className="mt-1 text-muted-foreground">Three short answers are enough to guide research. Review or change the suggested answers, then we’ll check this audience before preparing the argument.</p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="custom-audience-organization">Who do you want to reach?</Label>
            <Input required id="custom-audience-organization" maxLength={400} value={organization} disabled={busy}
              onChange={(event) => setOrganization(event.target.value)} placeholder="Owners of independent coffee shops" />
          </div>
          <div className="space-y-2">
            <Label htmlFor="custom-audience-workflow">What are they doing today?</Label>
            <Textarea required id="custom-audience-workflow" maxLength={400} value={workflow} disabled={busy}
              onChange={(event) => setWorkflow(event.target.value)} placeholder="Handling deliveries and managing stock by hand" />
          </div>
          <div className="space-y-2">
            <Label htmlFor="custom-audience-need">What do they want to improve?</Label>
            <Textarea required id="custom-audience-need" maxLength={400} value={need} disabled={busy}
              onChange={(event) => setNeed(event.target.value)} placeholder="Keeping shelves stocked without wasting ingredients" />
          </div>
          <details className="space-y-3">
            <summary className="cursor-pointer font-medium">Add optional detail</summary>
            <div className="space-y-2">
              <Label htmlFor="custom-audience-name">Audience name</Label>
              <Input id="custom-audience-name" maxLength={120} value={name} disabled={busy}
                onChange={(event) => setName(event.target.value)} placeholder={organization.trim().slice(0, 120) || "Audience name"} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="custom-audience-signal">How can we recognize them?</Label>
              <Input id="custom-audience-signal" maxLength={400} value={signal} disabled={busy}
                onChange={(event) => setSignal(event.target.value)} placeholder="They publish a menu on their own website" />
            </div>
            <div className="space-y-2">
              <Label htmlFor="custom-audience-venue">Where might we find them?</Label>
              <Input id="custom-audience-venue" maxLength={400} value={venue} disabled={busy}
                onChange={(event) => setVenue(event.target.value)} placeholder="A local hospitality association directory" />
            </div>
          </details>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={!valid || busy}>{busy ? "Starting…" : "Save and research my audience"}</Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => setCustom(false)}>Cancel</Button>
          </div>
        </form>
      )}
    </section>
  );
}
