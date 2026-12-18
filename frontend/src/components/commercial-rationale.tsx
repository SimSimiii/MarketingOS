import type { ApiSchemas } from "@/lib/api-schema";
import type { GeneratedAsset } from "@/lib/types";
import { emailDestination, type EmailParts } from "@/lib/email-parts";
import { SourceLink } from "@/components/source-link";

type Proof = ApiSchemas["ArgumentProof"];
type Sources = ApiSchemas["CampaignCommercialSources"];

type Brief = {
  target_audience?: string;
  acquisition_argument?: ApiSchemas["AcquisitionChoice"] | null;
  single_idea?: string;
  selection_reason?: string;
  felt_need?: string;
  problem_ids?: string[];
  evidence_ids?: string[];
  subject_strategy?: string;
  next_step_url?: string;
  next_step_decision?: string;
  next_step_value?: string;
  next_step_limit?: string;
  next_step_evidence_ids?: string[];
  call_to_action?: string;
  destination_kind?: string;
  reply_rationale?: { reason_to_answer: string; effort: string } | null;
  value_case?: {
    buyer_situation?: string;
    presentation?: {
      candidates: { form: string; opening: string; buyer_gain: string; evidence_ids: string[] }[];
      selected_form: string;
      selection_reason: string;
    } | null;
  };
};

type Intelligence = {
  selected_audience?: string;
  selected_need?: string;
  recommendation_reasons?: string[];
  problems?: { id: string; statement: string; grounding: string; evidence: { source_id: string; quote: string }[] }[];
};

function Excerpts({ proofs, label, defaultOpen }: { proofs: Proof[]; label: string; defaultOpen?: boolean }) {
  if (!proofs.length) return null;
  return (
    <details open={defaultOpen} className="rounded-lg border border-white/10 bg-black/10 p-3">
      <summary className="cursor-pointer text-xs font-medium text-violet-200">{label} ({proofs.length})</summary>
      <ul className="mt-3 space-y-3">
        {proofs.map((proof, index) => (
          <li key={`${proof.evidence_id}:${index}`} className="space-y-1 border-l border-violet-400/30 pl-3">
            <blockquote className="break-words text-sm text-foreground/90">“{proof.quote}”</blockquote>
            {!!proof.conditions?.length && <p className="break-words text-xs text-amber-200">{proof.conditions.join(" · ")}</p>}
            <SourceLink source={proof.source} />
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Explanations from the recorded plan. Source approval for the text itself
 * lives separately on the current asset, including after an accepted edit. */
export function CommercialRationale({ asset, parts, intelligence, sources }: {
  asset: GeneratedAsset;
  parts: EmailParts;
  intelligence?: unknown;
  sources?: Sources;
}) {
  const brief = asset.asset_metadata?.selected_brief as Brief | undefined;
  if (!brief) return null;
  const research = intelligence as Intelligence | null | undefined;
  const choice = brief.acquisition_argument;
  const audience = research?.selected_audience || brief.target_audience;
  const problemIds = choice?.problem_id ? [choice.problem_id] : brief.problem_ids ?? [];
  const problems = (sources?.audience_problems ?? research?.problems ?? []).filter((item) => item.id && problemIds.includes(item.id));
  const audienceProofs = problems.flatMap((problem) => (problem.evidence ?? []).map((ref) => ({
    evidence_id: ref.source_id, quote: ref.quote, source: sources?.audience?.[ref.source_id] || "", conditions: [],
  })));
  const review = asset.asset_metadata?.semantic_review as {
    approved?: boolean; decision?: ApiSchemas["GroundingDecision"]; sources?: Record<string, string>;
  } | undefined;
  const reviewedExcerpts = (review?.approved === true ? review.decision?.claims ?? [] : []).filter((claim) => claim.status === "supported")
    .flatMap((claim) => claim.citations.map((citation) => ({
      evidence_id: citation.source_id, quote: citation.quote, source: review?.sources?.[citation.source_id] || "", conditions: [],
    })));
  const proofById = new Map<string, Proof>();
  for (const proof of [...reviewedExcerpts, ...Object.values(sources?.product ?? {}), ...(choice?.proof ?? [])]) {
    if (proof.quote) proofById.set(proof.evidence_id, proof);
  }
  const proofFor = (ids?: string[]) => [...new Set(ids ?? [])].flatMap((id) => proofById.get(id) ?? []);
  const comparison = brief.value_case?.presentation;
  const presentation = comparison?.candidates.find((item) => item.form === comparison.selected_form);
  const destination = emailDestination(parts.body, brief.next_step_url);
  const action = destination?.label || (typeof asset.asset_metadata?.call_to_action === "string" && asset.asset_metadata.call_to_action) || "";
  const ctaReason = brief.next_step_value || brief.reply_rationale?.reason_to_answer || brief.next_step_decision;

  return (
    <aside aria-label="Commercial rationale" className="min-w-0 space-y-4 rounded-xl border border-white/10 bg-muted/20 p-4 text-sm sm:p-5">
      <div>
        <h3 className="text-base font-semibold">Why this email</h3>
        <p className="mt-1 text-xs text-muted-foreground">The commercial decisions recorded for this campaign.</p>
        {asset.asset_metadata?.edited === true && <p className="mt-2 text-xs text-amber-200">The plan is from the original generation. The source review below the email applies to your selected edit.</p>}
      </div>
      {audience && <section className="space-y-2 border-t pt-3">
        <h4 className="text-xs font-medium text-violet-300">Audience</h4>
        <p className="break-words font-semibold">{audience}</p>
        {problems.length ? problems.map((problem) => <p key={problem.id} className="break-words text-muted-foreground">{problem.grounding === "grounded" ? "Research observed: " : "Buyer hypothesis: "}{problem.statement}</p>)
          : <p className="break-words text-muted-foreground">{research?.selected_need || choice?.buyer_reason || brief.felt_need || research?.recommendation_reasons?.[0] || "Audience rationale was not recorded for this run."}</p>}
        <Excerpts proofs={audienceProofs} label="Audience research excerpts" />
      </section>}
      {(choice?.argument || brief.single_idea) && <section className="space-y-2 border-t pt-3">
        <h4 className="text-xs font-medium text-violet-300">Buying argument</h4>
        <p className="break-words font-medium">{choice?.argument || brief.single_idea}</p>
        {(choice?.buyer_reason || brief.selection_reason) && <p className="break-words text-muted-foreground">{choice?.buyer_reason || brief.selection_reason}</p>}
        {!!choice?.conditions?.length && <p className="break-words text-xs text-amber-200">{choice.conditions.join(" · ")}</p>}
        <Excerpts proofs={choice?.proof ?? proofFor(brief.evidence_ids)} label="Proof behind the argument" defaultOpen />
      </section>}
      <section className="space-y-2 border-t pt-3">
        <h4 className="text-xs font-medium text-violet-300">Opening approach</h4>
        {presentation && <p className="break-words font-medium">{presentation.opening}</p>}
        <p className="break-words text-muted-foreground">{comparison?.selection_reason || "A specific opening rationale was not recorded for this run."}</p>
        {!comparison?.selection_reason && (brief.value_case?.buyer_situation || brief.felt_need) && (
          <p className="break-words text-muted-foreground">Buyer situation in the plan: {brief.value_case?.buyer_situation || brief.felt_need}</p>
        )}
        {!presentation && brief.subject_strategy && <p className="break-words text-muted-foreground">Subject approach: {brief.subject_strategy}</p>}
        {presentation?.buyer_gain && <p className="break-words text-muted-foreground">{presentation.buyer_gain}</p>}
        <Excerpts proofs={proofFor(presentation?.evidence_ids)} label="Opening evidence" />
      </section>
      <section className="space-y-2 border-t pt-3">
        <h4 className="text-xs font-medium text-violet-300">Call to action</h4>
        {action && <p className="break-words font-medium">{action}</p>}
        <p className="break-words text-muted-foreground">{ctaReason || "A specific action rationale was not recorded for this run."}</p>
        {brief.next_step_decision && brief.next_step_decision !== ctaReason && <p className="break-words text-muted-foreground">{brief.next_step_decision}</p>}
        {destination && <SourceLink source={destination.url} label="Open actual destination" />}
        {brief.next_step_limit && <p className="break-words text-xs text-muted-foreground">{brief.next_step_limit}</p>}
        <Excerpts proofs={proofFor(brief.next_step_evidence_ids)} label="Action evidence" />
      </section>
    </aside>
  );
}
