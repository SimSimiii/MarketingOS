import type { CampaignExecution, MarketJob } from "./types";

const PREPARATION_STEPS = [
  ["sources", "Read the offer sources"],
  ["product", "Verify the product facts"],
  ["offer_review", "Confirm the offer"],
  ["alternatives", "Check competing offers"],
  ["buyers", "Identify potential buyers"],
  ["fit", "Match the offer to a buyer"],
  ["audience_review", "Choose the audience"],
  ["brief", "Prepare the email brief"],
] as const;

export function firstCampaignProgress(job: Pick<MarketJob, "state" | "preparation_steps" | "review_offer_first">) {
  const steps = job.preparation_steps ?? {};
  return PREPARATION_STEPS.filter(([id]) => job.review_offer_first || (id !== "offer_review" && id !== "audience_review")).map(([id, label]) => {
    const state = steps[id] ?? ("pending" as const);
    return { id, label, state: state === "running" && job.state !== "running" ? ("stopped" as const) : state };
  });
}

export function preparationQuotaMessage(message: string | null | undefined): string | null {
  if (!message || !/\b(?:quota|usage limit|rate limit|session limit|credit limit|monthly job limit)\b/i.test(message)) return null;
  const reset = message.match(/\bresets\s+(\d{1,2}:\d{2}\s*(?:am|pm)?(?:\s*\([\w/-]+\))?)/i)?.[1].trim();
  return `The preparation reached a usage limit. ${reset ? `Try again after ${reset}.` : "Try again when access is available."} Completed research is saved.`;
}

/** Presentation only: keep diagnostics intact, but describe work in customer terms.
 * Used for both saved history and current progress, including older job receipts. */
type EmailFindings = { clean?: boolean; landed?: boolean; understood?: boolean; read_reported?: boolean; unresolved?: unknown[] };
export type DeliveryStatus = NonNullable<CampaignExecution["delivery_status"]>;
export const deliveryLabels: Record<DeliveryStatus, string> = {
  ready: "Ready to export",
  ready_with_suggestions: "Ready with suggestions",
  correction_required: "Correction required",
};

export function isEditorial(issue: unknown) {
  return typeof issue === "string" && /^(Editorial note|Editorial review requested): /.test(issue);
}

export function emailDelivery(email: EmailFindings, readsExpected = true): DeliveryStatus {
  if (email.clean === false || email.unresolved?.some((issue) => !isEditorial(issue))) return "correction_required";
  if (email.unresolved?.some(isEditorial) ||
      ((email.read_reported ?? readsExpected) && (email.landed === false || email.understood === false))) return "ready_with_suggestions";
  return "ready";
}

export function executionReview(status: string, result: Record<string, unknown> | null, error: string | null) {
  const report = (result?.report ?? {}) as {
    delivered?: number; promised?: number; emails?: EmailFindings[];
    contract_violations?: string[]; reads_expected?: boolean;
  };
  const reasons: string[] = [];
  const partial = (report.delivered ?? 0) < (report.promised ?? 0);
  const emailStatuses = report.emails?.map((email) => emailDelivery(email, report.reads_expected)) ?? [];
  const suggestions = emailStatuses.includes("ready_with_suggestions");
  if (status === "completed") {
    if (error) reasons.push("The run retained drafts after an interrupted step.");
    if (partial) reasons.push("Some requested deliverables are missing.");
    if (report.contract_violations?.length) reasons.push("Some deliverables do not match the request.");
    if (report.emails?.some((email) => email.clean === false)) reasons.push("Some drafts retain unresolved automatic checks.");
    else if (emailStatuses.includes("correction_required")) reasons.push("Some drafts retain unresolved strategy or review findings.");
    if (["degraded", "budget_exhausted", "cancelled", "failed"].includes(String(result?.run_status)) && !reasons.length && !suggestions) reasons.push("The run finished with unresolved review requirements.");
  }
  const delivery = status === "completed"
    ? (reasons.length ? "correction_required" : suggestions ? "ready_with_suggestions" : "ready")
    : null;
  return { needsReview: reasons.length > 0, label: delivery ? deliveryLabels[delivery] : undefined, suggestions, reasons };
}

const ACTIVITIES: Record<string, string> = {
  knowledge_compiler: "Preparing brand knowledge",
  strategist: "Planning the campaign",
  email_writer: "Writing the email",
  claim_reviewer: "Checking the email against sources",
  conversion_critic: "Reviewing the argument",
  blind_reader: "Checking reader understanding",
  preference_judge: "Comparing drafts",
  sequence_reviewer: "Reviewing the sequence",
  subject_writer: "Writing subject lines",
  inbox_scanner: "Reviewing subject lines",
  proof_hunter: "Finding supporting evidence",
  rival_scout: "Finding competitors",
  rival_profiler: "Reviewing competitor offers",
  audience_cartographer: "Identifying potential buyers",
  audience_researcher: "Researching the audience",
  material_researcher: "Checking product information",
  prospect_researcher: "Researching potential customers",
  linkedin_writer: "Writing the message",
};

export function activityLabel(role?: string | null): string {
  return ACTIVITIES[role ?? ""] ?? "Campaign preparation";
}

// Match diagnostic formats, not isolated product words such as “tokens” or
// “Claude”: those may legitimately be part of the customer's own offering.
const RECEIPT = /[\d,]+ in \/ [\d,]+ out| · step completed$/i;
const DIAGNOSTIC = /\b(?:input_tokens|output_tokens|cache_read_tokens|prompt_chars|response_chars|ProviderError|ModelRuntimeError|Traceback|codex exec|web_fetch|API[- ]key)\b|\b(?:sent|received) [\d,]+ characters\b|\b(?:gpt-[\w.-]+|claude-[\w.-]+)\b|\b(?:model|provider|CLI|schema|transport) (?:call|error|failed|failure|unavailable|timeout|retry|retries)\b|\b[\d,]+ (?:input|output|cached) tokens\b/i;

export function progressText(message: string | null | undefined, fallback = "Preparing the next step…"): string {
  if (!message) return fallback;
  message = message.replace(/\s*[-–—]\s*\d+(?:[.,]\d+)?% of them are estimated to bite\b/gi,
    " — selected audience hypothesis; response is unmeasured");
  return RECEIPT.test(message) || DIAGNOSTIC.test(message) ? fallback : message;
}

export function problemText(message: string | null | undefined): string {
  if (message && /(?:did not return valid .*JSON|No JSON object found|Output doesn't match|Name exactly one editable field|Field required.*validation|OutputValidationError)/i.test(message)) {
    return "The analysis returned an incomplete result. Your completed work is saved. Resume the unfinished step to try again.";
  }
  if (message && /\b(?:sonnet|opus|haiku|fable5|anthropic|openai|codex|claude|gemini|validationerror|pydantic|stderr|stack trace)\b/i.test(message)) {
    return "This step could not finish. Please retry; if it keeps failing, contact support.";
  }
  return progressText(message, "This step could not finish. Please retry; if it keeps failing, contact support.");
}

export function jobProgress(lines: string[]): string[] {
  return lines.filter((line) => !RECEIPT.test(line)).map((line) =>
    /\b(?:failed|error|exception|timeout|timed out|unavailable|did not answer|retry)\b/i.test(line)
      ? problemText(line)
      : progressText(line),
  );
}

type ActivityEvent = {
  type?: string;
  event_type?: string | null;
  level: string;
  agent_id: string | null;
  message: string;
};

/** Transport chatter is omitted entirely; warnings still explain recovery. */
export function activityMessage(event: ActivityEvent): string | null {
  const type = event.type ?? event.event_type;
  if (type === "model_call_retried") return "This step was interrupted. Retrying automatically…";
  if (type === "agent_failed" || type === "run_error") return problemText(event.message);
  if (type === "model_call_started" || type === "model_call_finished" || event.level === "debug") return null;
  if (type === "agent_started") return `${activityLabel(event.agent_id)}…`;
  if (type === "agent_completed") return `${activityLabel(event.agent_id)} · complete`;
  if (event.level === "error" || event.level === "warning") return problemText(event.message);
  return progressText(event.message, "Campaign progress updated.");
}
