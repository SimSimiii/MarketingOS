export type ExecutionStatus = "pending" | "running" | "completed" | "failed" | "cancelled";
export interface CreditBalance {
  balance: number;
  unit: string;
  billing_active: boolean;
  movements: { amount: number; balance_after: number; kind: string; created_at: string }[];
}
export type CampaignStatus = "active" | "archived";
export type PolicyPreset = "fast" | "balanced" | "maximum";
export type CampaignIntent = import("./api-schema").ApiSchemas["CampaignIntent"];
/** How designed a finished email looks.
 *
 * "plain" is typography only and is the right answer for cold outreach — a
 * branded template reads as a mailshot and converts worse there. "branded"
 * adds the logo, the accent colour, a real button and a footer, which is the
 * honest signal for mail a reader expects to come from a company. */
export type EmailTier = "plain" | "branded";
export type SourceType =
  | "website"
  | "markdown"
  | "plain_text"
  | "pdf"
  | "docx"
  | "json"
  | "image"
  | "video"
  | "audio";
export type AssetType = "email" | "linkedin_message" | "social_post" | "ad" | "blog" | "landing_page";
export type LogLevel = "debug" | "info" | "warning" | "error";

export interface Campaign {
  id: string;
  name: string;
  /** What the user asked for, in their own words. */
  request: string;
  product_description: string;
  product_url: string | null;
  target_market: string | null;
  goals: string | null;
  intent?: CampaignIntent | null;
  /** Who the emails are from. Without it the writer signs off as the company,
   * which reads as a broadcast because it is one. */
  sender_name: string | null;
  sender_role: string | null;
  /** The business this campaign belongs to. Set => knowledge is compiled once
   * for the brand and reused by every campaign attached to it. */
  brand_id: string | null;
  /** The audience segment from the brand's map this campaign is written to,
   * or null for "whoever the company's own site describes". The one field on
   * the form that changes who the emails are for. */
  audience_segment: string | null;
  /** Optional organisation inside the mapped audience. Qualification remains
   * audience-level when this is null. */
  prospect_id: string | null;
  /** Where the call to action points. Falls back to the brand's website; with
   * neither, the CTA renders as a marked slot rather than a dead button. */
  cta_url: string | null;
  status: CampaignStatus;
  archived_at: string | null;
  /** {"preset": "fast" | "balanced" | "maximum", ...field overrides} or null. */
  policy: Record<string, unknown> | null;
  /** What the emails will render as: the stored choice, or the server's
   * default when there is none (render_html.resolve_tier). Read this rather
   * than policy.email_tier, which is only the choice. */
  email_tier: EmailTier;
  /** What this campaign delivers when it is not email. Null for every email
   * campaign, which is most of them. */
  channel: LinkedInChannel | null;
  /** Optional content choices made before a run; null when nobody steered. */
  steering?: CampaignSteering | null;
  model_overrides: Record<string, string> | null;
  created_at: string;
  updated_at: string;
  /** Status of the most recent run; null when the campaign never ran. */
  last_run_status: ExecutionStatus | null;
  last_run_at: string | null;
  /** Finished processing with an incomplete or degraded deliverable. */
  last_run_needs_review?: boolean;
  last_run_delivered_emails?: number;
}

export interface CampaignCreateRequest {
  strategy_mode?: "auto" | "planned" | "direct" | null;
  name: string;
  request: string;
  product_description?: string;
  product_url?: string | null;
  target_market?: string | null;
  goals?: string | null;
  intent?: CampaignIntent | null;
  sender_name?: string | null;
  sender_role?: string | null;
  brand_id?: string | null;
  audience_segment?: string | null;
  prospect_id?: string | null;
  cta_url?: string | null;
  /** Omitted/null lets the server choose: branded for a brand writing to
   * its own readers, plain for cold outreach or a campaign with no brand. */
  email_tier?: EmailTier | null;
  policy_preset?: PolicyPreset | null;
  model_overrides?: Record<string, string> | null;
  /** Re-read and recompile the brand's knowledge even if nothing has changed
   * since the last compile. Omitted/null defers to the pipeline's default
   * (reuse what's already compiled). */
  force_recompile?: boolean | null;
  /** Set to deliver one LinkedIn message instead of emails. Everything else
   * on this form still applies: the run plans with the same Strategist
   * against the same audience before a word is written. */
  channel?: import("./api-schema").ApiSchemas["LinkedInChannel"] | null;
  steering?: CampaignSteering | null;
}

/** A business whose knowledge is compiled once and reused by every campaign
 * attached to it, instead of being recompiled (and re-billed) per campaign. */
export interface Brand {
  id: string;
  name: string;
  website_url: string | null;
  /** How this brand's emails look once rendered. All optional - a brand with
   * none of it set still renders, with its name as a wordmark. Crawling the
   * brand's own site fills the logo and colour it declares when these are
   * empty. */
  logo_url: string | null;
  primary_color: string | null;
  footer_lines: string[] | null;
  /** Where the branded footer's "Unsubscribe" points. The line renders only
   * when this is set — a dead unsubscribe link is what turns an unsubscribe
   * into a spam report. */
  unsubscribe_url: string | null;
  created_at: string;
  updated_at: string;
  product_offer?: ProductOffer | null;
}

export type ProductOffer = import("./api-schema").ApiSchemas["ProductOfferRead"];

/** One brand as the brand list shows it: the state of its own workspace.
 *
 * Counts rather than payloads, so a list of businesses costs one request
 * instead of three per card. Everything here is scoped to the brand - there is
 * no source, competitor or alert that belongs to all of them. */
export interface BrandOverview extends Brand {
  sources: number;
  campaigns: number;
  /** Latest compiled knowledge version, or null when nothing was compiled yet
   * - which happens on the first campaign run, not on registration. */
  knowledge_version: number | null;
  compiled_at: string | null;
  /** Competitors the user has not muted. */
  rivals: number;
  scanned_at: string | null;
  pending_proof: number;
  unseen_alerts: number;
}

export interface BrandCreateRequest {
  name: string;
  website_url?: string | null;
}

export interface BrandStyleUpdate {
  logo_url?: string | null;
  primary_color?: string | null;
  footer_lines?: string[] | null;
  unsubscribe_url?: string | null;
}

/** What the brand's own home page declares about its look. A suggestion for
 * the appearance form - the request that finds it saves nothing. */
export interface BrandIdentity {
  logo_url: string | null;
  primary_color: string | null;
  /** Why something the site declared was not used: an SVG logo, a theme
   * colour too pale for a white email. */
  notes: string[];
}

export type Grounding = "grounded" | "inferred" | "user_stated" | "vendor_claim";
export type EvidenceStrength = "strong" | "moderate" | "weak";

export interface EvidenceContext {
  subject: string;
  source_kind: string;
  claim_scope: string;
  conditions: string;
  temporal_scope: string;
  limitations: string;
  verification: string;
}

export interface KnowledgeProvenance {
  source: string;
  quote: string;
  document_id: string | null;
  evidence_id: string;
  source_kind: "unknown" | "vendor_copy" | "customer_voice" | "case_study";
}

/** One thing established about the business, with where it came from. */
export interface KnowledgeFact {
  statement: string;
  grounding: Grounding;
  provenance: KnowledgeProvenance | null;
}

/** One thing the copy is allowed to assert, and the text that proves it. */
export interface EvidenceEntry {
  id: string;
  kind: string;
  claim: string;
  verbatim: string;
  source: string;
  strength: EvidenceStrength;
  user_attested: boolean;
  context?: EvidenceContext | null;
}

export interface AudienceSegment {
  name: string;
  situation: string;
  job_to_be_done: string;
  trigger: string;
  sophistication: string;
  pains: KnowledgeFact[];
}

export interface AudienceObjection {
  objection: string;
  severity: string;
  answer: string;
  grounding: Grounding;
  evidence_ids: string[];
  provenance: KnowledgeProvenance[];
}

export interface KnowledgeGap {
  id: string;
  missing: string;
  impact: string;
  question: string;
  severity: string;
  answer: string;
}

/** The full compiled bundle for one brand - what every campaign for it is
 * actually written from. Mirrors app.knowledge.artifacts.KnowledgeArtifacts. */
export interface KnowledgeArtifactsDetail {
  business: {
    company_name: string;
    what_it_does: string;
    category: string;
    business_model: string;
    facts: KnowledgeFact[];
    vocabulary: string[];
  };
  offer: {
    plans: { name: string; price: string; includes: string[] }[];
    free_entry: string;
    guarantees: string[];
    calls_to_action: { label: string; intent: string; url: string | null }[];
    purchase_motion: string;
  };
  evidence: { entries: EvidenceEntry[] };
  voice: {
    learned: boolean;
    tone: string;
    rhythm: string;
    person: string;
    greetings: string[];
    sign_offs: string[];
    exemplars: string[];
    prefer_words: string[];
    avoid_words: string[];
  };
  audience: { segments: AudienceSegment[]; objections: AudienceObjection[] };
  gaps: { gaps: KnowledgeGap[] };
}

/** What the system currently knows about a brand, and how confident it is. */
export interface BrandKnowledge {
  version: number;
  compiled_at: string;
  evidence_count: number;
  segments: string[];
  gaps: string[];
  voice_learned: boolean;
  artifacts: KnowledgeArtifactsDetail;
  acquisition_angles?: import("./api-schema").ApiSchemas["SteeringOption"][];
}

/** Which shelf of the knowledge base a fact sits on - the department of the
 * business it belongs to, and so the buyer question it answers. Mirrors
 * app.knowledge.taxonomy.FactCategory. */
export type FactCategory =
  | "proof"
  | "commercial"
  | "product"
  | "technical"
  | "trust"
  | "market"
  | "operations"
  | "company"
  | "brand";

/** What a fact is for in a campaign. Coarser than the score on purpose: the
 * difference between 71 and 68 is noise, the difference between "lead an email
 * with this" and "supporting line" is a decision. */
export type ValueBand = "headline" | "supporting" | "background";

/** Which compiled artifact a fact was lifted out of. Only `evidence` entries
 * carry an id a copywriter may cite; everything else is context. */
export type EntryOrigin = "evidence" | "profile" | "offer" | "audience" | "voice";

/** One thing known about the business, on a shelf, with a price on it. */
export interface KnowledgeEntry {
  id: string;
  category: FactCategory;
  statement: string;
  /** The text from the user's own material that supports this. Empty for
   * inferred entries - which is what `grounding` is next to it for. */
  verbatim: string;
  source: string;
  document_id: string | null;
  context?: EvidenceContext | null;
  origin: EntryOrigin;
  kind: string;
  grounding: Grounding;
  strength: string;
  /** 0-100. See app.knowledge.taxonomy.assess_value. */
  value: number;
  band: ValueBand;
  /** Why it scored that, in plain sentences - a ranking nobody can
   * interrogate is a ranking nobody believes. */
  why: string[];
  /** Whether a writer may cite this id in copy. True only for evidence. */
  citable: boolean;
  tags: string[];
}

export interface KnowledgeShelf {
  category: FactCategory;
  label: string;
  blurb: string;
  buyer_question: string;
  sells_by: string;
  /** What it costs this business that the shelf is empty. The most useful
   * line on the page when it is. */
  when_empty: string;
  count: number;
  headline_count: number;
  entries: KnowledgeEntry[];
}

/** Everything compiled about one business, classified onto shelves. */
export interface KnowledgeBase {
  brand_id: string | null;
  campaign_id: string | null;
  version: number;
  compiled_at: string | null;
  total: number;
  citable_total: number;
  headline_total: number;
  shelves: KnowledgeShelf[];
  open_questions: string[];
}

export interface CampaignPolicyUpdate {
  preset?: PolicyPreset | null;
  overrides?: Record<string, unknown> | null;
  /** How designed the finished emails look. Accepted here as well as on
   * creation because it is the one presentation decision a user changes their
   * mind about after seeing a run, and re-running is cheap where re-creating
   * the campaign is not. Omit to leave the stored tier alone. */
  email_tier?: EmailTier | null;
  /** Per-agent model pins, `{role_id: model}`. Omit to leave the stored pins
   * alone; send `{}` to clear them and hand every agent back to the preset. */
  model_overrides?: Record<string, string> | null;
}

export interface CampaignBriefUpdate {
  intent?: CampaignIntent | null;
  name: string;
  request: string;
  product_description: string;
  product_url: string | null;
  target_market: string | null;
  goals: string | null;
  sender_name: string | null;
  sender_role: string | null;
  cta_url: string | null;
}

export type ModelVendor = "anthropic" | "openai";
export type ModelTier = "fast" | "balanced" | "deep";
export type RolePhase = "knowledge" | "campaign" | "market";

/** One model the picker can offer. Served by the backend rather than listed
 * here: a copy in TypeScript is a copy that disagrees with the router. */
export interface ModelOption {
  id: string;
  vendor: ModelVendor;
  label: string;
  blurb: string;
  /** The tier this model is the automatic choice for, if any. */
  default_for: ModelTier | null;
  /** Capability names (`web_search`, `web_fetch`). */
  tools: string[];
  /** A plan or install this model needs, when it needs one. */
  requires: string | null;
}

/** One agent a model can be pinned to. */
export interface AgentOption {
  id: string;
  label: string;
  blurb: string;
  phase: RolePhase;
  /** What this agent resolves to when nothing is pinned. */
  tier: ModelTier;
  /** Non-empty means the agent reads the open web, which narrows the models
   * that can run it. */
  tools: string[];
}

export interface ModelCatalog {
  models: ModelOption[];
  agents: AgentOption[];
  tier_defaults: Record<ModelTier, string>;
  /** The role id meaning "every agent" - the blanket override. */
  wildcard: string;
}

export interface AgentExecution {
  id: string;
  agent_id: string;
  agent_name: string;
  sequence_order: number;
  status: ExecutionStatus;
  input_data: Record<string, unknown> | null;
  output_data: Record<string, unknown> | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  /** Input written to and read from the prompt cache. With the Claude Code CLI
   * this is most of a step's input - `input_tokens` alone is the uncached
   * remainder and reads as single digits beside a 30,000-character prompt. */
  cache_creation_input_tokens: number;
  cache_read_input_tokens: number;
  /** What this step cost, provider-reported where the provider said. */
  cost_usd: number;
  duration_ms: number;
  attempt: number;
}

type Schemas = import("./api-schema").ApiSchemas;
/** What to include, exclude or ask for before a run - all of it optional. */
export type CampaignSteering = Schemas["CampaignSteering"];
export type SteeringItem = Schemas["SteeringItem"];
export type SteeringInstruction = Schemas["SteeringInstruction"];
export type SteeringOption = Schemas["SteeringOption"];
export type SteeringConflict = Schemas["SteeringConflict"];
export type SteeringCheck = Schemas["SteeringCheck"];
/** One proposed edit of a finished email, with the checks run on its own text. */
export type EmailRevision = Schemas["EmailRevisionRead"];
export type EmailRevisionHistory = Schemas["EmailRevisionHistory"];

/** A finished deliverable, ready to copy and paste. */
export interface GeneratedAsset {
  id: string;
  asset_type: AssetType;
  title: string;
  content: string;
  /** The same deliverable rendered as HTML, or null for assets that are not
   * emails and for emails written before rendering existed. */
  content_html: string | null;
  position: number;
  asset_metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface CampaignExecution {
  delivery_status?: "ready" | "ready_with_suggestions" | "correction_required" | null;
  quota_resume_message?: string | null;
  quota_resume_role?: string | null;
  resume_message?: string | null;
  resume_role?: string | null;
  id: string;
  campaign_id: string;
  status: ExecutionStatus;
  needs_review?: boolean;
  outcome_status?: string;
  review_reasons?: string[];
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  /** Every input token the run consumed, cached input included - what quota
   * actually paid for. Runs recorded before true accounting landed carry only
   * the uncached fraction and will read implausibly low. */
  total_input_tokens: number;
  total_output_tokens: number;
  total_cache_read_tokens: number;
  estimated_cost_usd: number;
  /** Immutable preflight receipt recorded when the run was launched. */
  recommendation_snapshot: Record<string, unknown> | null;
  /** True only when the operator used the explicit Generate anyway path. */
  generated_despite_recommendation: boolean;
}

export interface CampaignExecutionDetail extends CampaignExecution {
  agent_executions: AgentExecution[];
  assets: GeneratedAsset[];
}

export interface CampaignResult extends CampaignExecutionDetail {
  commercial_sources?: Schemas["CampaignCommercialSources"];
  saved_finalization_available?: boolean;
  result: Record<string, unknown> | null;
}

/** As returned by list endpoints - metadata only, no extracted text. An
 * ingested PDF or site can be hundreds of KB, so the API deliberately omits
 * `content` from lists (see KnowledgeDocumentSummary on the backend). */
export interface KnowledgeDocument {
  id: string;
  campaign_id: string | null;
  brand_id: string | null;
  title: string;
  source_type: SourceType;
  source_url: string | null;
  word_count: number;
  created_at: string;
}

/** A single document fetched by id, including the extracted text. */
export interface KnowledgeDocumentDetail extends KnowledgeDocument {
  content: string;
}

export interface KnowledgeSourceCreate {
  campaign_id?: string | null;
  brand_id?: string | null;
  title?: string | null;
  url?: string | null;
  content?: string | null;
  crawl?: boolean;
  max_pages?: number;
}

/** What a run will cost, before it is bought. The call count is arithmetic -
 * nothing in the pipeline spends a model call deciding what happens next - and
 * the money is what this user's own past runs on this preset actually came to,
 * never a price list. */
export interface RunForecast {
  preset: string;
  emails: number;
  /** Singular name of what is being counted: "email" or "LinkedIn message". */
  deliverable: string;
  /** False when the user named no number, so `emails` is the working
   * assumption rather than a promise. */
  count_is_explicit: boolean;
  /** The run where every email lands first time. */
  low: number;
  /** The run that buys every rewrite and rework it is allowed. */
  high: number;
  compile_low: number;
  compile_high: number;
  /** True when nothing attached has changed since the last compile, so this
   * run reads none of it again. */
  knowledge_reused: boolean;
  /** Finished runs on this preset that actually delivered. Zero means no
   * figure is offered, not a figure of zero - a run that died on its first
   * call is not counted. */
  observed_runs: number;
  /** What one delivered email cost on the middle run. Per email because past
   * runs were different lengths; the median because a run that died two calls
   * in and one that bought every rewrite are both real and neither is what to
   * plan around. */
  observed_cost_per_email: number;
}

export interface UserSettings {
  id: string;
  company_name: string | null;
  brand_voice: string | null;
  default_ai_provider: string;
  default_model: string;
  updated_at: string;
}

export interface UserSettingsUpdate {
  company_name?: string | null;
  brand_voice?: string | null;
  default_ai_provider?: string | null;
  default_model?: string | null;
}

export interface ExecutionLog {
  id: string;
  campaign_execution_id: string | null;
  agent_execution_id: string | null;
  /** Which role emitted this line ("email_writer", "blind_reader", ...). */
  agent_id: string | null;
  /** The role turn it belongs to. */
  step: number | null;
  event_type: string | null;
  level: LogLevel;
  message: string;
  created_at: string;
}

/** A run currently in flight, named - what the live dashboard lists. */
export interface RunningExecution extends CampaignExecution {
  campaign_name: string;
  campaign_request: string;
}

/** Fields every live event carries, whatever its type. */
interface LiveEventBase {
  execution_id: string;
  /** Whose lane this belongs to; null for run-level events. */
  agent_id: string | null;
  /** Which role turn, so the UI can group a role's lines with its step. */
  step: number | null;
  level: LogLevel;
  /** Human sentence - always safe to render on its own. */
  message: string;
  /** ISO timestamp of the moment it happened. */
  at: string;
}

/** One event on the live execution stream (GET /executions/{id}/stream).
 *
 * The same payloads come back from GET /executions/{id}/timeline, which is
 * how a page that reloaded mid-run rebuilds what it missed. */
export type LiveExecutionEvent = LiveEventBase &
  (
    | { type: "execution_started"; request: string }
    /** Where the run is, between and inside phases. Carries no step of its own
     * when it is about the run rather than about one role's turn. */
    | { type: "phase"; phase: string }
    | {
        type: "knowledge_ready";
        reused: boolean;
        version: number;
        evidence_count: number;
        segments: string[];
        gaps: string[];
        voice_learned: boolean;
        /** What the compile could not use - candidate facts whose quote was
         * not really in the source, readings that never came back, material
         * past the reading budget. A thin ledger has two very different
         * causes and only one of them is the business's fault. */
        notes?: string[];
      }
    | {
        type: "brief_ready";
        reader: string;
        /** The audience segment the brief chose, and therefore the person
         * every draft in this run is read cold by. */
        reader_segment: string;
        promise: string;
        arc: string;
        emails: {
          position: number;
          job: string;
          single_idea: string;
          objection: string;
          evidence_ids: string[];
          /** The argument the email makes, in four beats: what the reader is
           * living with, what they do about it today, why that keeps falling
           * short, and what this product does instead. `single_idea` is the
           * claim; these are what make the claim mean anything. */
          felt_need?: string;
          selection_reason?: string;
          problem_ids?: string[];
          action_id?: string;
          next_step_url?: string;
          argument_issue?: string;
          status_quo?: string;
          why_it_fails?: string;
          mechanism?: string;
          call_to_action?: string;
          next_step_decision?: string;
          next_step_value?: string;
          next_step_evidence_ids?: string[];
          next_step_limit?: string;
          /** What this email deliberately leaves out, though it could say it. */
          must_not_say?: string[];
          /** Applicable setup and scope context, distinct from prohibited claims. */
          claim_conditions?: string[];
        }[];
      }
    /** One role's turn: a writer draft, a cold read, a critique. */
    | { type: "agent_started"; agent_name: string; label: string }
    | {
        type: "gates";
        position: number;
        attempt: number;
        passed: boolean;
        issues?: { gate: string; detail: string; severity: string }[];
      }
    /** One draft exactly as the writer emitted it, including the bake-off
     * candidates that lost. The body is what makes "rewrite 2" reviewable. */
    | {
        type: "draft";
        position: number;
        attempt: number;
        subject: string;
        preview_text: string;
        greeting: string;
        body: string;
        call_to_action: string;
        sign_off: string;
        postscript: string;
        word_count: number;
      }
    | {
        type: "critique";
        position: number;
        attempt: number;
        verdict: "ship" | "revise";
        failure_mode?: "none" | "copy" | "argument" | "missing_material";
        strategy_gap?: string;
        brief_drift: string;
        /** Ledger ids this email was assigned and did not use. */
        unspent_evidence: string[];
        critique_summary: string;
        edits: {
          line: string;
          problem: string;
          fix: string;
          severity: "blocking" | "major" | "minor";
        }[];
      }
    | {
        type: "email_ready";
        position: number;
        subject: string;
        pull: number;
        attempts: number;
        clean: boolean;
      }
    | {
        type: "sequence_review";
        passed: boolean;
        rework: Record<string, string[]>;
        summary: string;
      }
    | {
        type: "campaign_report";
        delivered: number;
        promised: number;
        average_pull: number;
        contract_violations: string[];
        limiting_gaps: string[];
        /** Positions a cold reader would still not have clicked. */
        below_floor: number[];
        what_would_help_most: string;
      }
    | { type: "model_call_started"; model: string; prompt_chars: number }
    /** A call that never landed, being sent again. WARNING rather than DEBUG
     * on purpose: everything else on this bridge is progress a healthy run
     * also produces, and this is the one line that says the run is in
     * trouble. A failed call consumed nothing, so the resend is cheap - what
     * it costs is the seconds a deadline is still counting. */
    | { type: "model_call_retried"; model: string; attempt: number; error: string }
    | {
        type: "model_call_finished";
        model: string;
        /** Billable input: uncached plus cache-write plus cache-read. */
        input_tokens: number;
        output_tokens: number;
        cache_read_input_tokens?: number;
        cost_usd?: number;
        duration_ms: number;
        response_chars: number;
      }
    | {
        type: "agent_completed";
        agent_name: string;
        agent_execution_id: string;
        model: string | null;
        /** Billable input for the whole step, cached input included. */
        input_tokens: number;
        output_tokens: number;
        cache_read_input_tokens?: number;
        cost_usd?: number;
        duration_ms: number;
        attempt: number;
        /** What this turn produced, in a phrase - "Pull 8/10 - would click today". */
        summary: string;
        assets_produced: { title: string; position: number }[];
      }
    | {
        type: "agent_failed";
        agent_name: string;
        agent_execution_id: string;
        error: string;
        attempt: number;
      }
    /** A cold reader's verdict on one draft. `conversion_score` is the panel's
     * pull (0-10) - how much the email made them want the thing.
     *
     * The flat fields are the first reader's answers; `readers` is everyone
     * who read it, which is the variance a panel is bought for. */
    | {
        type: "review";
        approved: boolean;
        conversion_score: number;
        /** Whether a majority of the panel could say what the email was
         * selling. False is not a low score - it means the readers never
         * decoded the email, which makes `conversion_score` an estimate of a
         * question they were not able to answer. Render it instead of the
         * number, not beside it. */
        understood?: boolean;
        summary: string;
        issues: string[];
        position: number;
        attempt: number;
        biggest_doubt: string;
        stopped_at: string;
        readers?: {
          persona: string;
          /** False when this reader never came back - no verdict, not a zero. */
          reported: boolean;
          opened: boolean;
          pull: number;
          would_act: boolean;
          what_it_sells: string;
          /** Whether `what_it_sells` is what this reader knew or what they
           * guessed. A fluent sentence reads the same either way. */
          understood?: boolean;
          biggest_doubt: string;
          stopped_at: string;
          fixes: string[];
        }[];
      }
    /** A draft the writer had to send again inside its own turn, and what it
     * broke. The reasons used to go back to the model and nowhere else, so
     * nobody could tell whether the writer was fighting one rule or twenty. */
    | { type: "repair"; position: number; repair: number; reason: string }
    /** A role that failed with no open step to attach the failure to. Carries
     * nothing but its message, which is the error. */
    | { type: "run_error" }
    | { type: "execution_finished"; status: ExecutionStatus }
    /** Anything the backend adds later still renders as its message. */
    | { type: "log" }
  );

/** Replay of a run plus the position to resume its live stream from. */
export interface ExecutionTimeline {
  execution_id: string;
  events: LiveExecutionEvent[];
  last_event_id: number;
  is_running: boolean;
  status?: ExecutionStatus | null;
}

// --------------------------------------------------------------------- market

/** The dimension a claim competes on. A closed list on the backend - see
 * app.market.claims.ClaimAxis - because positioning is arithmetic over these
 * and an open taxonomy is one nothing can compare across. */
export type ClaimAxis =
  | "speed"
  | "price"
  | "breadth"
  | "quality"
  | "effort"
  | "control"
  | "security"
  | "proof"
  | "support"
  | "other";

/** Who holds an axis. The whole strategic payload of a scan. */
export type Territory = "open" | "contested" | "table_stakes" | "exposed";

export type RivalKind = "alternative" | "incumbent" | "status_quo";
export type ProofStatus = "pending" | "approved" | "rejected";
export type RadarSeverity = "acts_on_copy" | "notable" | "routine";

/** One competitor on the brand's list. Editable by the user, and the edits
 * survive every rescan. */
export interface Rival {
  id: string;
  name: string;
  url: string;
  kind: RivalKind;
  why: string;
  /** "user" or "scout" - "you told us this" and "we found this" are different
   * claims and the page says which. */
  added_by: string;
  muted: boolean;
  created_at: string;
}

export interface RivalCreateRequest {
  name: string;
  url?: string;
  kind?: RivalKind;
  why?: string;
}

export interface Claim {
  context?: EvidenceContext;
  text: string;
  verbatim: string;
  source: string;
  axis: ClaimAxis;
  /** Whether there is a figure, a limit or a name in it a reader could check.
   * The difference between "25 models across 9 providers" and "the broadest
   * coverage available". */
  specific: boolean;
}

/** One competitor as read from their own pages. */
export interface RivalProfile {
  name: string;
  url: string;
  kind: RivalKind;
  why: string;
  discovery_reason?: string;
  rationale_status?: string;
  rationale_sources?: string[];
  our_evidence_ids?: string[];
  reused?: boolean;
  one_liner: string;
  promise: string;
  pricing: string;
  free_entry: string;
  icp: string;
  /** False when their site could not be read - everything else is empty by
   * construction and the page must say so rather than show a blank profile. */
  verified: boolean;
  pages_read: number;
  /** Claims the extractor produced that were not really on the page, and were
   * discarded. A profile that lost several is one to distrust. */
  unverified_claims: number;
  note: string;
  checked_at: string;
  claims: Claim[];
  proof_shown: Claim[];
}

export interface AxisReading {
  axis: ClaimAxis;
  territory: Territory;
  proposition?: string;
  comparison_status?: "equivalent" | "documented_difference" | "potential_difference" | "unknown";
  comparisons?: Record<string, "equivalent" | "documented_difference" | "potential_difference">;
  comparison_notes?: string[];
  /** Only our captured proposition carries a figure; this does not establish superiority. */
  only_specific: boolean;
  ours: Claim[];
  theirs: Record<string, Claim[]>;
}

export interface Positioning {
  summary: string;
  rivals_profiled: number;
  rivals_with_proof: number;
  we_have_proof: boolean;
  /** Some competitors display third-party proof and none is captured for us. */
  proof_deficit: boolean;
  crowd_words: string[];
  readings: AxisReading[];
  /** The section the strategist is actually planned against, rendered. Shown
   * verbatim: the point is that the user can read what the machine was told. */
  brief_for_strategy: string;
}

export interface MarketRead {
  brand_id: string;
  scanned_at: string | null;
  positioning: Positioning | null;
  profiles: RivalProfile[];
  rivals: Rival[];
  pending_proof: number;
  unseen_alerts: number;
  /** How much of the demand side exists. Counts rather than payloads, so the
   * brand shell can badge a tab without fetching the map. */
  audience_segments: number;
  prospects: number;
  /** Why the page is empty, when it is. */
  note: string;
}

/** Something the web says about this brand, waiting for a human to confirm it. */
export interface ProofCandidate {
  id: string;
  kind: string;
  claim: string;
  /** The exact sentence on the page. Approving it licenses these words in a
   * finished email, which is why a person decides and not a score. */
  verbatim: string;
  url: string;
  attributed_to: string;
  venue: string;
  confidence: number;
  verification_status: string;
  context: EvidenceContext | null;
  /** Why this might not be what it looks like. What makes the decision take
   * ten seconds instead of ten minutes. */
  caveat: string;
  status: ProofStatus;
  /** The ledger id it became when approved (P1, P2, ...). */
  evidence_id: string;
  found_at: string;
  decided_at: string | null;
}

export interface RadarEvent {
  id: string;
  headline: string;
  detail: string;
  severity: RadarSeverity;
  rival: string;
  axis: string;
  what_to_do: string;
  created_at: string;
  seen_at: string | null;
}


/** How a mapped buyer was arrived at.
 *
 * Everything except `core` is a buyer the company's own material would never
 * have produced, which is the entire reason to map demand: a list the user
 * recognises in full cost them a search to restate their own homepage. */
export type SegmentKind =
  | "core"
  | "adjacent"
  | "influencer"
  | "channel"
  | "triggered"
  | "unintended";

export type ContactKind = "email" | "phone" | "form" | "social";
export type ProspectStatus = "new" | "kept" | "dismissed";
export type Researchability = "high" | "medium" | "low" | "unresearchable";

export type QualificationClass = "QUALIFIED" | "ADJACENT" | "EXCLUDED" | "UNVERIFIED";
export type QualificationDimension = "strong" | "partial" | "mismatch" | "unknown";
export type EvidenceCompleteness = "complete" | "partial" | "missing";
export type Reachability = "reachable" | "unreachable" | "unknown";
export type SignalGrounding = "direct" | "inference" | "missing";

export interface AudienceRequirement {
  code: string;
  description: string;
}

export interface AudienceExclusion extends AudienceRequirement {
  outcome: QualificationClass;
}

export interface AudienceDefinition {
  schema_version: number;
  required_structural_signals: AudienceRequirement[];
  required_workflow_signals: AudienceRequirement[];
  required_product_capabilities: string[];
  optional_signals: AudienceRequirement[];
  hard_disqualifiers: AudienceExclusion[];
  eligible_subsegments: string[];
  excluded_subsegments: string[];
  max_team_size: number | null;
}

export interface CompanySignal {
  code: string;
  value: string;
  grounding: SignalGrounding;
  quote: string;
  source_identifier: string;
}

export interface CompanyCapabilityRequirement {
  capability_id: string;
  evidence_state: SignalGrounding;
  quote: string;
  source_url: string;
  reasoning: string;
}

export interface UnmappedCompanyRequirement {
  raw_requirement: string;
  evidence_state: SignalGrounding;
  quote: string;
  source_url: string;
  mapped_capability_id: null;
  reasoning: string;
}

export interface CapabilityRequirementMatch {
  capability_id: string;
  display_name: string;
  company_evidence_state: SignalGrounding;
  quote: string;
  source_url: string;
  reasoning: string;
  product_capability_state: CapabilityState;
  reason_code: string;
}

export interface CompanyQualificationIdentity {
  capability_profile_version: number;
  capability_catalog_fingerprint: string;
  requirement_extractor_version: number;
  requirement_normalizer_version: number;
  qualifier_version: number;
}

export interface CompanyQualification {
  classification: QualificationClass;
  audience_structure_fit: QualificationDimension;
  product_capability_fit: QualificationDimension;
  evidence_completeness: EvidenceCompleteness;
  reachability: Reachability;
  reason_codes: string[];
  hard_disqualifiers_triggered: string[];
  evidence: CompanySignal[];
  requirements: CompanyCapabilityRequirement[];
  unmapped_requirements: UnmappedCompanyRequirement[];
  capability_matches: CapabilityRequirementMatch[];
  identity: CompanyQualificationIdentity;
}

/** One kind of buyer, described well enough to write to and to go and find.
 *
 * Distinct from `AudienceSegment` above, which is what the knowledge compiler
 * distilled from the company's own material. This one was read off the open
 * market, which is why it carries a rate, the reasoning behind it, and the
 * signals that make it findable - none of which a company's own site contains. */
export interface MappedSegment {
  name: string;
  organization: string;
  workflow: string;
  need: string;
  buyer_role: string;
  user_role: string;
  current_alternative: string;
  assessment: {
    compatibility: "supported" | "unknown" | "incompatible";
    evidence_strength: "supported" | "limited" | "absent";
    /** Whether any source names a place these buyers can actually be found.
     * Its own axis: an audience nobody can reach is a different problem from
     * one nobody wants, and `priority` alone said the same word about both. */
    findability: "verified" | "unknown";
    usage_or_purchase: "captured" | "unknown";
    reachability: "venue_identified" | "unknown";
    counterevidence_summary: string[];
    /** Unique source URLs arguing against this audience; material or unassessed
     * objections route to review rather than exclude the audience. */
    counterevidence: number;
    priority: "explore_first" | "review_first" | "hypothesis" | "incompatible";
    reasons: string[];
    unknowns: string[];
    evidence: {
      claim: string;
      quote: string;
      url: string;
      kind: "need" | "alternative" | "access" | "counterevidence" | "example" | "usage" | "purchase";
      impact: "unknown" | "minor" | "material";
      impact_reason: string;
      fetched_at: string | null;
    }[];
  };
  kind: SegmentKind;
  /** Who put this buyer on the map. "we found this on the open web" and "you
   * told us this" are different claims, and only the second is editable. */
  added_by: "cartographer" | "user";
  /** One person in a situation, not a category. */
  who: string;
  why_them: string;
  trigger: string;
  pains: string[];
  objection: string;
  /** The one line to open an email to them on. A segment nobody can write a
   * first sentence for is research, not an audience. */
  angle: string;
  /** Where an email to them is allowed to start. Same vocabulary the
   * compiled audience model uses, because a chosen segment becomes one. */
  sophistication: string;
  /** Legacy payload field; never display as a rate or use to rank audiences. */
  fit: number;
  basis: string;
  population: string;
  /** Observable markers that identify one from the outside. What makes the
   * segment findable by name - and a segment with none cannot be prospected,
   * advertised to, or targeted by any other means either. */
  signals: string[];
  /** Named places they are findable in bulk. */
  where: string[];
  /** True for every kind except `core`. */
  unobvious: boolean;
  /** Whether another external research pass has enough concrete handles to run. */
  researchable: boolean;
  /** Evidence findability, not propensity to buy. */
  researchability: Researchability;
  /** The deterministic receipt behind the admission result. */
  researchability_reasons: string[];
  definition: AudienceDefinition;
}

/** One audience the user is describing themselves.
 *
 * The four required lines are what the backend's deterministic admission check
 * reads as a situation rather than a category. `signals` and `where` are what
 * a research pass would actually spend its search on: optional here, and the
 * receipt on the saved segment says in plain words that they are missing. */
export interface UserAudienceInput {
  name: string;
  organization: string;
  workflow: string;
  need: string;
  signals: string[];
  where: string[];
  kind: SegmentKind;
  sophistication: string;
  who: string;
  why_them: string;
  trigger: string;
  pains: string[];
  objection: string;
  angle: string;
  population: string;
  buyer_role: string;
  user_role: string;
  current_alternative: string;
}

export interface MapOptions {
  model?: string | null;
  geography: string;
  language: string;
  exclusions: string;
  offer_focus?: string;
  objective: "customers" | "partners" | "both";
  mode: "refresh" | "explore" | "reassess";
}

export interface KnowledgeCompilationRequest {
  model?: string | null;
}

export interface MarketScanRequest {
  discover?: boolean;
  model?: string | null;
}

export interface DemandMap {
  summary: string;
  options: MapOptions;
  validation_note: string;
  /** One paragraph on where the demand in this market really is. */
  reading: string;
  note: string;
  searched: string[];
  mapped_at: string;
  /** Validated priority first, then researchability; stable ties. */
  segments: MappedSegment[];
}

/** One published way to reach an organisation.
 *
 * Everything that reaches this client was found, character for character, on
 * a page the server fetched. Unverified values are dropped server-side rather
 * than shipped marked, because a list where some rows are real and some are
 * invented is one whose rows get told apart by sending mail to them. */
export interface Contact {
  kind: ContactKind;
  value: string;
  label: string;
  source: string;
  verified: boolean;
}

/** One named organisation that could buy this, read from its own pages. */
export interface Prospect {
  id: string;
  segment: string;
  name: string;
  url: string;
  what_they_do: string;
  why_them: string;
  /** The sentence on their page that supports `why_them`. Empty when the
   * extractor's reason was not actually there. */
  verbatim: string;
  fit: number | null;
  caveat: string;
  /** False when their site could not be read; everything above is then a lead
   * nobody confirmed, and the card has to say so. */
  verified: boolean;
  pages_read: number;
  /** Contact details the extractor reported that were nowhere on their site.
   * A row that had to discard several is one whose other claims deserve the
   * same suspicion. */
  invented_contacts: number;
  note: string;
  status: ProspectStatus;
  found_at: string;
  decided_at: string | null;
  contacts: Contact[];
  qualification: CompanyQualification | null;
}

export type AudienceSourceTier = 1 | 2 | 3;
export type BuyerPhraseKind =
  | "names_the_problem"
  | "names_a_tool"
  | "complaint"
  | "avoided";

export interface AudienceResearchSource {
  id: string;
  requested_url: string;
  final_url: string;
  title: string;
  tier: AudienceSourceTier;
  venue: string;
  fetched_at: string;
  published_date: string | null;
  publication_date_basis?: string;
  content_hash: string;
}

export interface AudienceEvidenceReference {
  source_id: string;
  quote: string;
}

export interface AudienceSourcedObservation {
  text: string;
  grounding: Grounding;
  evidence: AudienceEvidenceReference[];
  inference_basis: string;
}

export interface AudienceResearchProblem {
  id: string;
  statement: string;
  grounding: Grounding;
  evidence: AudienceEvidenceReference[];
  corroboration: number;
  source_count?: number;
  review_notes?: string[];
  cost: string;
  cost_evidence: AudienceEvidenceReference | null;
  importance_signals?: import("./api-schema").ApiSchemas["ProblemImportanceSignal"][];
  current_method?: import("./api-schema").ApiSchemas["ReportedMethod"] | null;
}

export interface AudienceBuyerPhrase {
  text: string;
  kind: BuyerPhraseKind;
  evidence: AudienceEvidenceReference;
}

export interface AudienceResearch {
  audience_fingerprint: string;
  id: string;
  brand_id: string;
  audience_key: string;
  audience_name: string;
  candidate_kind: string;
  version: number;
  source_map_id: string | null;
  source_map_version: number | null;
  created_at: string;
  situation: AudienceSourcedObservation | null;
  incumbent_behaviour: AudienceSourcedObservation[];
  sophistication: string | null;
  sophistication_basis: AudienceSourcedObservation | null;
  problems: AudienceResearchProblem[];
  buyer_phrases: AudienceBuyerPhrase[];
  triggers: AudienceSourcedObservation[];
  desired_outcomes: AudienceSourcedObservation[];
  signals: AudienceSourcedObservation[];
  where: AudienceSourcedObservation[];
  sources: AudienceResearchSource[];
  dropped_claims: number;
  interpretation_warnings: string[];
  researched_at: string;
  definition: AudienceDefinition;
}

export type RelevanceBand = "LEAD" | "SUPPORT" | "CONTEXT" | "WITHHOLD";
export type ProblemFitVerdict =
  | "SOLVED"
  | "ADDRESSED"
  | "PARTIAL"
  | "UNSUPPORTED"
  | "IMMATERIAL"
  | "OFF_LIMITS";
export type RelevanceState = "current" | "stale" | "missing";
export type RecommendationState =
  | "RECOMMENDED"
  | "RECOMMENDED_NARROW"
  | "DISCOVERY_ONLY"
  | "NOT_RECOMMENDED";
export type CampaignReadiness = "GO" | "GO_NARROW" | "DISCOVERY_ONLY" | "NO_GO";

export interface RelevanceEvidence {
  id: string;
  kind: string;
  claim: string;
  verbatim: string;
  source: string;
  strength: string;
  category: FactCategory;
  value_band: ValueBand;
}

export interface RankedRelevance {
  evidence_id: string;
  band: RelevanceBand;
  why: string;
  problem_ids: string[];
  territory: Territory | null;
}

export interface RelevanceProblemFit {
  problem_id: string;
  verdict: ProblemFitVerdict;
  evidence_ids: string[];
  capability_ids: string[];
  blocked_by: string[];
  caveat: string;
  why: string;
  materiality_basis: string;
}

export interface RelevanceObjection {
  objection: string;
  severity: string;
  answer: string;
  grounding: Grounding;
  evidence_ids: string[];
}

export interface RelevanceSilence {
  problem_id: string;
  reason: string;
  question: string;
}

export interface RecommendedCompany {
  prospect_id: string;
  name: string;
  url: string;
  classification: QualificationClass;
  reason_codes: string[];
  hard_disqualifiers_triggered: string[];
}

export interface ContractClaim {
  id: string;
  text: string;
  evidence_ids: string[];
  reason: string;
}

/**
 * The mutually exclusive claim sets one campaign is bound by. Allowed,
 * forbidden and withheld are pairwise disjoint by construction;
 * `verified_product_claims` is the broad inventory and overlaps all three.
 */
export interface ClaimContract {
  contract_version: number;
  verified_product_claims: ContractClaim[];
  campaign_allowed_claims: ContractClaim[];
  forbidden_claims: ContractClaim[];
  withheld_claims: ContractClaim[];
  warnings: string[];
}

export interface CampaignRecommendation {
  state: RecommendationState;
  readiness: CampaignReadiness;
  reasons: string[];
  eligible_subsegment: string;
  qualified_companies: RecommendedCompany[];
  adjacent_companies: RecommendedCompany[];
  excluded_companies: RecommendedCompany[];
  unverified_companies: RecommendedCompany[];
  allowed_claims: string[];
  allowed_evidence_ids: string[];
  forbidden_claims: string[];
  forbidden_capability_ids: string[];
  forbidden_evidence_ids: string[];
  unresolved_objections: string[];
  recommended_next_action: string;
  override_risk: string;
  /** `null` for a dossier persisted before the contract existed. */
  claim_contract: ClaimContract | null;
}

export interface RelevanceDossier {
  schema_version: number;
  interpretation_version?: number;
  audience_research_id: string;
  audience_name: string;
  audience_research_version: number;
  knowledge_id: string;
  knowledge_version: number;
  market_scan_id: string;
  market_scan_version: number;
  capability_profile_id: string | null;
  capability_profile_version: number | null;
  qualification_fingerprint: string;
  built_at: string;
  orientation: string;
  first_email_scope?: {
    request: string;
    status: "addressed" | "partial" | "unknown";
    workflow: string;
    evidence_ids: string[];
    setup_conditions: string[];
    excluded_promises: string[];
    unmet_user_requirements: string[];
    audience_decision_question?: string | null;
    product_page_url?: string | null;
  } | null;
  defining_need_fit?: {
    status: "addressed" | "partial" | "unknown";
    supported_alternative: string;
    setup_conditions: string[];
    evidence_ids: string[];
    capability_ids: string[];
    unverified_requirements: string[];
    decision_gaps?: string[];
    supported_core_workflow?: string;
    unverified_requirement_basis?: Record<string, string>;
    caveat: string;
    why: string;
  } | null;
  ranked_relevance: RankedRelevance[];
  problem_fits: RelevanceProblemFit[];
  value_propositions?: import("./api-schema").ApiSchemas["ValueProposition"][];
  segment_objections: RelevanceObjection[];
  silences: RelevanceSilence[];
  evidence: RelevanceEvidence[];
  validation_counts: { dropped_items: number; normalized_items: number };
  validation_warnings: string[];
  /** Questions researched for these inputs; this does not certify an answer. */
  verified_product_questions?: string[];
  recommendation: CampaignRecommendation | null;
}

export type CapabilityState = "verified" | "unsupported" | "unknown";
export type ClaimVisibility = "customer" | "internal";

export interface CapabilityEvidence {
  evidence_id: string;
  claim: string;
  quote: string;
  source_identifier: string;
}

export interface ProductCapability {
  id: string;
  label: string;
  description: string;
  state: CapabilityState;
  evidence: CapabilityEvidence[];
  aliases: string[];
  customer_copy_visibility: ClaimVisibility;
  note: string;
  /** Evidence attached to this capability that does not mention it. */
  unlicensed_evidence_ids: string[];
  origin?: string;
}

export interface ProductClaim {
  text: string;
  visibility: ClaimVisibility;
  evidence_ids: string[];
  reason: string;
}

export interface ScopeBoundary {
  id: string;
  statement: string;
  capability_ids: string[];
  source_identifier: string;
  supporting_quote: string;
}

export interface ProductCapabilityProfile {
  id: string;
  brand_id: string;
  schema_version: number;
  version: number;
  knowledge_id: string;
  knowledge_version: number;
  ledger_fingerprint: string;
  derivation_version?: number;
  capabilities: ProductCapability[];
  constraints: ScopeBoundary[];
  claims: ProductClaim[];
  created_at: string;
}

export interface CampaignGenerationAdvice {
  campaign_id: string;
  readiness: CampaignReadiness;
  recommendation: CampaignRecommendation | null;
  dossier_status: RelevanceState;
  selected_company_name: string;
  selected_company_qualification: CompanyQualification | null;
  reasons: string[];
  override_required: boolean;
  can_generate: boolean;
  user_message: string;
  acquisition_choices?: import("./api-schema").ApiSchemas["AcquisitionChoice"][];
}

export interface RelevanceStatus {
  audience_name: string;
  status: RelevanceState;
  stale_reasons: string[];
  missing_prerequisites: { code: string; message: string }[];
  dossier_id: string | null;
  generation_version: number | null;
  created_at: string | null;
  dossier: RelevanceDossier | null;
}

export interface AudienceRead {
  brand_id: string;
  map: DemandMap | null;
  prospects: Prospect[];
  research: AudienceResearch[];
  relevance: RelevanceStatus[];
  capability_profile: ProductCapabilityProfile | null;
  note: string;
}

export interface ProspectSearchRequest {
  segment: string;
  limit?: number;
  /** Read each organisation's own pages for a published way in. Off returns
   * names only, at one call instead of one per company. */
  with_contacts?: boolean;
}

export interface AudienceResearchRequest {
  segment: string;
}

/** Where a running (or last finished) scan or proof hunt got to. Polled -
 * a scan is a handful of calls, not a run with a timeline. */
export interface MarketJob {
  /** "scan" | "proof" | "audience" | "prospects". */
  kind: string;
  state: "running" | "done" | "failed";
  /** The stage the job is at, in the user's language. */
  message: string;
  /** Every line so far — progress lines and one row per finished model call,
   * so a page that opens late is not blank and the trace explains the spend. */
  log: string[];
  started_at: string;
  finished_at: string | null;
  error: string;
  summary: string;
  found: number;
  /** Present on the /market/jobs board so a row can name and link its brand
   * without a lookup per row; null on the per-brand endpoint. */
  brand_id: string | null;
  brand_name: string;
  /** What this job has spent. Cached input is counted into input_tokens — it
   * is what the quota paid for. */
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cost_usd: number;
  campaign_id?: string | null;
  audience?: string;
  objective?: string;
  sender_name?: string;
  preparation_steps?: import("./api-schema").ApiSchemas["JobStatusRead"]["preparation_steps"];
  audience_attempt?: number;
  audience_draft?: import("./api-schema").ApiSchemas["AudienceDraftSuggestion"] | null;
  review_offer_first?: boolean;
  offer_review?: import("./api-schema").ApiSchemas["FirstCampaignOfferReview"] | null;
  offer_focus?: string;
  audience_review?: import("./api-schema").ApiSchemas["FirstCampaignAudienceReview"] | null;
  selected_audience?: string;
  offer_page_url?: string | null;
  discoveries?: import("./api-schema").ApiSchemas["FirstCampaignDiscoveries"] | null;
}
export interface CompilationStatus {
  state: "idle" | "running" | "completed" | "failed";
  message: string;
}

export interface CompilationJob extends CompilationStatus {
  brand_id: string;
  brand_name: string;
  started_at: string;
  finished_at: string | null;
  log: string[];
  calls: number;
  input_tokens: number;
  output_tokens: number;
}

/* ── Accounts ─────────────────────────────────────────────────────────────
 *
 * Mirrors app/schemas/auth.py by hand, the same way the rest of this file
 * mirrors the other Pydantic schemas. A change there is a change here.
 */

export type UserRole = "owner" | "member";
export type UserStatus = "active" | "pending" | "suspended";
export type UserPlan = "free" | "pro" | "business";

export interface Account {
  id: string;
  email: string;
  full_name: string | null;
  company_name: string | null;
  role: UserRole;
  status: UserStatus;
  plan: UserPlan;
  /** 0 means unlimited - see app.models.user.User. */
  monthly_run_quota: number;
  runs_used: number;
  created_at: string;
  last_login_at: string | null;
  beta_expires_at?: string | null;
  beta_accepted_at?: string | null;
}

/** What the sign-in page needs before anybody has a token: whether this
 *  deployment has accounts at all, and whether it takes new ones. */
export interface AuthConfig {
  auth_required: boolean;
  allow_public_signup: boolean;
}

export interface AuthSession {
  id: string;
  user_agent: string | null;
  ip_address: string | null;
  created_at: string;
  last_used_at: string | null;
  expires_at: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest extends LoginRequest {
  full_name?: string;
  company_name?: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  password: string;
}

export interface LinkedInCandidate {
  name: string; url: string; headline: string; reason: string; source_url: string; excerpt: string;
  kind?: "company" | "professional" | "venue";
}
/** Who is worth looking for, proposed from the brand's own knowledge and its
 * audience map before any search is paid for. Every field is editable: this
 * comes back to the form as a proposal, not as a decision. */
export interface LinkedInCriteria {
  roles: string[]; industries: string[]; company_sizes: string[]; geographies: string[];
  languages?: string[];
  /** What a profile or its company page actually says - the bar a candidate is
   * held to. */
  profile_signals: string[];
  /** Evidence that lives off LinkedIn and would strengthen a lead. Optional by
   * construction: its absence never drops a candidate. */
  corroboration: string[];
  exclusions: string[]; rationale: string; basis: string;
  /** Written by proposals saved before profile_signals/corroboration existed. */
  signals?: string[];
}
export interface LinkedInCriteriaRequest {
  segment_name: string; hint: string; target: "people" | "companies";
}
export interface LinkedInSearchRequest {
  /** Optional: a search runs on the criteria, on a typed query, or on both. */
  query: string; criteria: LinkedInCriteria | null;
  target: "people" | "companies" | "venues"; limit: number;
  source?: "linkedin" | "web";
  segment_name?: string;
}
export interface LinkedInMessageRequest {
  recipient_name: string; recipient_url: string; confirmed_context: string;
  objective: string; language: string; kind: "connection" | "message";
}
/** What a campaign delivers when it is not email - see the backend's
 * LinkedInChannel. Set on creation and never changed afterwards. */
export interface LinkedInChannel {
  recipient_name: string; recipient_url: string; confirmed_context: string;
  language: string; kind: "connection" | "message";
}
export interface MarketAudienceJobRequest {
  segment: string;
  model?: string | null;
}
export interface MarketRelevanceJobRequest extends MarketAudienceJobRequest {
  verify_product_gaps?: boolean;
}

export interface LinkedInRun {
  id: string; brand_id: string; kind: "search" | "message" | "criteria";
  state: "running" | "completed" | "failed";
  request: Partial<LinkedInSearchRequest & LinkedInMessageRequest>
    & Partial<Pick<LinkedInCriteriaRequest, "hint">>;
  result: Partial<LinkedInCriteria> & {
    candidates?: LinkedInCandidate[]; note?: string; body?: string;
    characters?: number; limit?: number; criteria?: LinkedInCriteria | null;
  };
  error: string; calls: number; input_tokens: number; output_tokens: number;
  created_at: string; completed_at: string | null;
}
