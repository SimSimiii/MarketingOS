"use client";

import { useId, useMemo, useState } from "react";
import { toast } from "sonner";

import { Search, ChevronDown, Users, SlidersHorizontal } from "lucide-react";
import { BrandDisclosure, BrandSectionHeader } from "../../brand-ui";
import { ExpandableText } from "@/components/expandable-text";
import { Input } from "@/components/ui/input";
import { ProspectSearchDialog } from "./prospect-search-dialog";
import { NewCampaignDialog } from "@/app/campaigns/new-campaign-dialog";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api-client";
import type { ApiSchemas } from "@/lib/api-schema";
import { cn } from "@/lib/utils";
import type {
  AudienceDefinition,
  AudienceEvidenceReference,
  AudienceRead,
  AudienceResearch,
  CampaignRecommendation,
  CapabilityState,
  CompanyQualification,
  Contact,
  ContractClaim,
  MappedSegment,
  MarketJob,
  MapOptions,
  Prospect,
  ProductCapabilityProfile,
  RelevanceBand,
  RelevanceEvidence,
  RelevanceStatus as RelevanceDossierStatus,
  SegmentKind,
  UserAudienceInput,
} from "@/lib/types";
import { refreshPage } from "@/lib/page-data";
import { formatAbsolute, formatDate } from "@/lib/format";

/** What each kind of segment is, in one phrase.
 *
 * The labels carry the whole argument of this page. A user looking at eight
 * segments they already knew has learned nothing; these say, per row, which
 * ones came from somewhere their own website could not have. */
const KIND_LABELS: Record<SegmentKind, string> = {
  core: "core audience described in your material",
  adjacent: "same problem, different industry",
  influencer: "feels the pain, does not sign",
  channel: "would resell you to their own clients",
  triggered: "something just happened to them",
  unintended: "using it for something you did not design",
};

const CONTACT_ICONS: Record<Contact["kind"], string> = {
  email: "✉",
  phone: "☎",
  form: "▤",
  social: "◎",
};

function researchabilityLabel(value: MappedSegment["researchability"]): string {
  return value === "unresearchable" ? "Unresearchable" : `${value} researchability`;
}

function audienceKey(value: string): string {
  return value.toLocaleLowerCase().trim().split(/\s+/).join(" ");
}

function ResearchEvidenceLinks({
  evidence,
  research,
}: {
  evidence: AudienceEvidenceReference[];
  research: AudienceResearch;
}) {
  const sources = new Map(research.sources.map((source) => [source.id, source]));
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1">
      {evidence.map((item, index) => {
        const source = sources.get(item.source_id);
        return source ? (
          <a
            key={`${item.source_id}-${index}`}
            href={source.final_url}
            target="_blank"
            rel="noreferrer noopener"
            title={`${item.quote} — ${source.title}`}
            className="rounded bg-violet-500/15 px-1 text-violet-200 underline-offset-2 hover:underline"
          >
            [{item.source_id}] &ldquo;{item.quote}&rdquo; · {source.title}
          </a>
        ) : null;
      })}
    </span>
  );
}

function ResearchResult({ research }: { research: AudienceResearch }) {
  const mix = [1, 2, 3]
    .map((tier) => `T${tier} ${research.sources.filter((source) => source.tier === tier).length}`)
    .join(" · ");

  return (
    <details className="rounded-xl bg-black/20 ring-1 ring-white/[0.06] p-3 text-xs">
      <summary className="cursor-pointer font-medium text-foreground">
        Research v{research.version} · {research.sources.length} sources · {mix}
      </summary>
      <div className="mt-3 space-y-3 text-muted-foreground">
        <p>
          Researched {formatDate(research.researched_at)} ·{" "}
          {research.dropped_claims} unverifiable item
          {research.dropped_claims === 1 ? "" : "s"} dropped
        </p>

        {!!research.interpretation_warnings?.length && (
          <details className="space-y-1 rounded-lg bg-amber-500/10 p-3 text-amber-300">
            <summary className="cursor-pointer font-medium">Research limitations ({research.interpretation_warnings.length})</summary>
            {research.interpretation_warnings.map((warning) => (
              <p key={warning}>{warning}</p>
            ))}
          </details>
        )}

        {research.situation && (
          <div>
            <p className="font-medium text-foreground/80">Sourced situation</p>
            <p>
              {research.situation.text}
              <ResearchEvidenceLinks evidence={research.situation.evidence} research={research} />
            </p>
          </div>
        )}

        {research.problems.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">Source-backed problems · check dates and corroboration</p>
            <ul className="mt-1 space-y-1">
              {research.problems.map((problem) => (
                <li key={problem.id}>
                  <span className="font-medium text-foreground/70">{problem.id}</span>{" "}
                  {problem.statement} · {problem.corroboration} distinct cited publisher domain
                  {problem.corroboration === 1 ? "" : "s"}
                  <ResearchEvidenceLinks evidence={problem.evidence} research={research} />
                  {problem.cost && <span> · {problem.cost}</span>}
                  {problem.current_method && (
                    <div className="mt-1 space-y-1">
                      <p>
                        <span className="font-medium text-foreground/70">Reported method</span>{" "}
                        <q>{problem.current_method.use.quote}</q>
                        <ResearchEvidenceLinks evidence={[problem.current_method.use]} research={research} />
                      </p>
                      {problem.current_method.advantage && (
                        <p>
                          <span className="font-medium text-foreground/70">What the buyer values</span>{" "}
                          <q>{problem.current_method.advantage.quote}</q>
                          <ResearchEvidenceLinks evidence={[problem.current_method.advantage]} research={research} />
                        </p>
                      )}
                    </div>
                  )}
                  {!!problem.importance_signals?.length && (
                    <ul className="mt-1 list-disc space-y-1 pl-5">
                      {problem.importance_signals.map((signal) => (
                        <li key={signal.kind}>
                          {signal.observation}
                          <ResearchEvidenceLinks evidence={[signal.evidence]} research={research} />
                        </li>
                      ))}
                    </ul>
                  )}
                  {!!problem.review_notes?.length && <p className="mt-1 text-amber-300">{problem.review_notes.join(" ")}</p>}
                </li>
              ))}
            </ul>
          </div>
        )}

        {research.incumbent_behaviour.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">What the sources report</p>
            <ul className="mt-1 space-y-1">
              {research.incumbent_behaviour.map((item, index) => (
                <li key={`${index}-${item.text}`}>
                  — {item.text}
                  <ResearchEvidenceLinks evidence={item.evidence} research={research} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {research.triggers.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">Observed triggers</p>
            <ul className="mt-1 space-y-1">
              {research.triggers.map((item, index) => (
                <li key={`${index}-${item.text}`}>
                  — {item.text}
                  <ResearchEvidenceLinks evidence={item.evidence} research={research} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {research.sophistication && research.sophistication_basis && (
          <div>
            <p className="font-medium text-foreground/80">Observed awareness</p>
            <p className="capitalize">
              {research.sophistication.replaceAll("_", " ")} ·{" "}
              <span className="normal-case">{research.sophistication_basis.text}</span>
              <ResearchEvidenceLinks
                evidence={research.sophistication_basis.evidence}
                research={research}
              />
            </p>
          </div>
        )}

        {research.buyer_phrases.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">Buyer language</p>
            <ul className="mt-1 space-y-1">
              {research.buyer_phrases.map((phrase, index) => (
                <li key={`${index}-${phrase.text}`}>
                  &ldquo;{phrase.text}&rdquo;
                  <ResearchEvidenceLinks evidence={[phrase.evidence]} research={research} />
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  );
}

const BAND_ORDER: RelevanceBand[] = ["LEAD", "SUPPORT", "CONTEXT", "WITHHOLD"];
const STALE_REASON: Record<string, string> = {
  knowledge_changed: "Product Knowledge changed",
  knowledge_context_changed: "Source context changed; review the evidence and rebuild this dossier",
  audience_research_changed: "Audience Research changed",
  market_scan_changed: "Market Scan changed",
  interpretation_changed: "Comparison and relevance rules improved; rebuild this dossier before using its recommendation",
  capability_profile_changed: "Product Capability Profile changed",
  company_qualification_changed: "Company qualifications changed",
};

const QUALIFICATION_VARIANT: Record<
  CompanyQualification["classification"],
  "default" | "secondary" | "destructive" | "outline"
> = {
  QUALIFIED: "default",
  ADJACENT: "secondary",
  EXCLUDED: "destructive",
  UNVERIFIED: "outline",
};

function DefinitionReceipt({ definition }: { definition: AudienceDefinition }) {
  const required = [
    ...definition.required_structural_signals,
    ...definition.required_workflow_signals,
  ];
  return (
    <details className="rounded-xl bg-black/20 ring-1 ring-white/[0.06] p-3 text-xs">
      <summary className="cursor-pointer font-medium text-foreground">
        Qualification definition · schema v{definition.schema_version}
      </summary>
      <div className="mt-3 grid gap-3 text-muted-foreground sm:grid-cols-2">
        <div>
          <p className="font-medium text-foreground/80">Required company signals</p>
          {required.length > 0 ? (
            <ul className="mt-1 space-y-1">
              {required.map((item) => (
                <li key={item.code}>— {item.code}: {item.description}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1">None declared.</p>
          )}
        </div>
        <div>
          <p className="font-medium text-foreground/80">Required capabilities</p>
          <p className="mt-1">
            {definition.required_product_capabilities.join(" · ") || "None declared."}
          </p>
        </div>
        <div>
          <p className="font-medium text-foreground/80">Eligible subsegments</p>
          <p className="mt-1">{definition.eligible_subsegments.join(" · ") || "Not narrowed."}</p>
        </div>
        <div>
          <p className="font-medium text-foreground/80">Hard exclusions</p>
          {definition.hard_disqualifiers.length > 0 ? (
            <ul className="mt-1 space-y-1">
              {definition.hard_disqualifiers.map((item) => (
                <li key={item.code}>— {item.code}: {item.description}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1">None declared.</p>
          )}
        </div>
      </div>
    </details>
  );
}

function CapabilityProfileCard({
  brandId,
  initialProfile,
}: {
  brandId: string;
  initialProfile: ProductCapabilityProfile | null;
}) {
  const [profile, setProfile] = useState(initialProfile);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [states, setStates] = useState<Record<string, CapabilityState>>(
    Object.fromEntries(
      (initialProfile?.capabilities ?? []).map((item) => [item.id, item.state]),
    ),
  );

  async function derive() {
    setSaving(true);
    try {
      const next = await api.deriveCapabilityProfile(brandId);
      setProfile(next);
      setStates(Object.fromEntries(next.capabilities.map((item) => [item.id, item.state])));
      toast.success(`Capability profile v${next.version} is current`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not derive the profile");
    } finally {
      setSaving(false);
    }
  }

  async function save() {
    if (!profile) return;
    setSaving(true);
    try {
      const next = await api.saveCapabilityProfile(brandId, {
        capabilities: profile.capabilities.map((item) => ({
          ...item,
          state: states[item.id] ?? item.state,
        })),
        constraints: profile.constraints,
        claims: profile.claims,
      });
      setProfile(next);
      setStates(Object.fromEntries(next.capabilities.map((item) => [item.id, item.state])));
      setEditing(false);
      toast.success(`Saved capability profile v${next.version}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save the profile");
    } finally {
      setSaving(false);
    }
  }

  if (!profile) {
    return (
      <Card className="border-amber-500/30">
        <CardHeader className="flex flex-row items-center justify-between gap-3">
          <div>
            <CardTitle className="text-base">Product Capability Profile</CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              No evidence-backed profile exists yet. Compile product knowledge first.
            </p>
          </div>
          <Button size="sm" variant="outline" onClick={derive} disabled={saving}>
            {saving ? "Checking…" : "Derive from evidence"}
          </Button>
        </CardHeader>
      </Card>
    );
  }

  const verified = profile.capabilities.filter((item) => item.state === "verified").length;
  return (
    <BrandDisclosure title="Product capabilities" description={`${verified} of ${profile.capabilities.length} verified · Profile v${profile.version} · Expand to review evidence and edit states`}>
    <Card className="bg-transparent ring-0">
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div>
          <CardTitle className="text-base">Product Capability Profile v{profile.version}</CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            {verified} of {profile.capabilities.length} capabilities verified · knowledge v
            {profile.knowledge_version}. Verified states and customer-facing claims require
            ledger evidence.
          </p>
        </div>
        <div className="flex gap-2">
          {editing ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => { setStates(Object.fromEntries(profile.capabilities.map((item) => [item.id, item.state]))); setEditing(false); }} disabled={saving}>
                Cancel
              </Button>
              <Button size="sm" onClick={save} disabled={saving}>
                {saving ? "Saving…" : "Save new version"}
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" variant="ghost" onClick={derive} disabled={saving}>
                Refresh evidence
              </Button>
              <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                Edit states
              </Button>
            </>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4 text-xs">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {profile.capabilities.map((capability) => {
            const state = states[capability.id] ?? capability.state;
            return (
              <div key={capability.id} className="rounded-md border border-border/70 p-2">
                <div className="flex items-start justify-between gap-2">
                  <span className="font-medium">{capability.label}</span>
                  {editing ? (
                    <select
                      aria-label={`${capability.label} state`}
                      value={state}
                      disabled={saving}
                      onChange={(event) =>
                        setStates((current) => ({
                          ...current,
                          [capability.id]: event.target.value as CapabilityState,
                        }))
                      }
                      className="rounded border border-border bg-background px-1 py-0.5 text-[10px]"
                    >
                      <option value="verified">verified</option>
                      <option value="unsupported">unsupported</option>
                      <option value="unknown">unknown</option>
                    </select>
                  ) : (
                    <Badge variant={state === "verified" ? "default" : "outline"}>{state}</Badge>
                  )}
                </div>
                <p className="mt-1 font-mono text-[10px] text-muted-foreground">{capability.id}</p>
                {capability.note && <ExpandableText text={capability.note} limit={160} className="mt-1 text-xs text-muted-foreground" />}
                {capability.evidence.map((item) => (
                  <details key={item.evidence_id} className="mt-2 text-muted-foreground">
                    <summary className="cursor-pointer">[{item.evidence_id}] {item.claim}</summary>
                    <blockquote className="mt-1 border-l-2 border-border pl-2">
                      &ldquo;{item.quote}&rdquo;
                    </blockquote>
                    <p>Source: {item.source_identifier || "product knowledge"}</p>
                  </details>
                ))}
              </div>
            );
          })}
        </div>
        {profile.constraints.length > 0 && (
          <div>
            <p className="font-medium">Scope boundaries</p>
            <ul className="mt-1 space-y-1 text-muted-foreground">
              {profile.constraints.map((item) => (
                <li key={item.id}>— {item.statement}</li>
              ))}
            </ul>
          </div>
        )}
        {profile.claims.length > 0 && (
          <div>
            <p className="font-medium">Claim inventory</p>
            <ul className="mt-1 space-y-1 text-muted-foreground">
              {profile.claims.map((claim, index) => (
                <li key={`${claim.text}-${index}`}>
                  <Badge variant="outline" className="mr-1">{claim.visibility}</Badge>
                  {claim.text} {claim.evidence_ids.length > 0 && `· ${claim.evidence_ids.join(", ")}`}
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
    </BrandDisclosure>
  );
}

/**
 * One quote and where it came from. A missing quote is stated as missing
 * rather than rendered as an empty pair of quotation marks — an empty
 * blockquote reads as evidence that says nothing, which is a different and
 * much worse claim than evidence we never captured.
 */
function EvidenceQuote({
  quote,
  source,
}: {
  quote?: string | null;
  source?: string | null;
}) {
  const text = quote?.trim();
  const origin = source?.trim();
  return (
    <>
      {text ? (
        <blockquote className="mt-1 border-l-2 border-border pl-2 text-muted-foreground">
          &ldquo;{text}&rdquo;
        </blockquote>
      ) : (
        <p className="mt-1 border-l-2 border-dashed border-border/60 pl-2 italic text-muted-foreground/70">
          No quote recorded for this evidence.
        </p>
      )}
      {origin ? (
        /^https?:\/\//.test(origin) ? (
          <a
            href={origin}
            target="_blank"
            rel="noreferrer noopener"
            className="mt-1 block break-all text-violet-300 hover:underline"
          >
            {origin}
          </a>
        ) : (
          <p className="mt-1 text-muted-foreground">Source: {origin}</p>
        )
      ) : (
        <p className="mt-1 italic text-muted-foreground/70">Source not recorded.</p>
      )}
    </>
  );
}

function DossierEvidenceReference({ evidence }: { evidence?: RelevanceEvidence }) {
  if (!evidence) return null;
  return (
    <details className="mt-1 rounded-xl bg-black/20 ring-1 ring-white/[0.06] p-2">
      <summary className="cursor-pointer font-medium text-foreground/90">
        [{evidence.id}] {evidence.claim}
      </summary>
      <div className="mt-2 space-y-1 text-muted-foreground">
        <p className="capitalize">
          {evidence.category} · {evidence.kind} · {evidence.value_band}
        </p>
        <EvidenceQuote quote={evidence.verbatim} source={evidence.source} />
      </div>
    </details>
  );
}

function QualificationReceipt({ qualification }: { qualification: CompanyQualification }) {
  return (
    <div className="rounded-xl bg-black/20 ring-1 ring-white/[0.06] p-3 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Qualification receipt</span>
        <span className="text-muted-foreground">
          structure {qualification.audience_structure_fit} · capability {qualification.product_capability_fit}
          {" · "}evidence {qualification.evidence_completeness} · reachability {qualification.reachability}
        </span>
      </div>
      {qualification.reason_codes.length > 0 && (
        <p className="mt-2 text-muted-foreground">
          Reasons: {qualification.reason_codes.join(" · ")}
        </p>
      )}
      {qualification.hard_disqualifiers_triggered.length > 0 && (
        <p className="mt-2 text-destructive">
          Hard disqualifiers: {qualification.hard_disqualifiers_triggered.join(" · ")}
        </p>
      )}
      {qualification.capability_matches.length > 0 && (
        <div className="mt-2 space-y-2">
          {qualification.capability_matches.map((match, index) => (
            <div key={`${match.capability_id}-${index}`} className="rounded bg-muted/30 p-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">
                  {match.display_name} <span className="font-mono text-[10px] text-muted-foreground">{match.capability_id}</span>
                </p>
                <Badge variant={match.product_capability_state === "unsupported" ? "destructive" : "outline"}>
                  product: {match.product_capability_state}
                </Badge>
              </div>
              <EvidenceQuote quote={match.quote} source={match.source_url} />
              <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                {match.reason_code}
              </p>
            </div>
          ))}
        </div>
      )}
      {qualification.unmapped_requirements.length > 0 && (
        <div className="mt-2 space-y-2">
          {qualification.unmapped_requirements.map((requirement, index) => (
            <div key={`${requirement.raw_requirement}-${index}`} className="rounded bg-amber-500/10 p-2">
              <p className="font-medium">Unmapped requirement: {requirement.raw_requirement}</p>
              <EvidenceQuote quote={requirement.quote} source={requirement.source_url} />
            </div>
          ))}
        </div>
      )}
      {qualification.evidence.length > 0 && (
        <div className="mt-2 space-y-2">
          {qualification.evidence.map((signal, index) => (
            <div key={`${signal.code}-${index}`} className="rounded bg-muted/30 p-2">
              <p className="font-medium">
                {signal.code} = {signal.value} · {signal.grounding}
              </p>
              {signal.quote && (
                <blockquote className="mt-1 border-l-2 border-border pl-2 text-muted-foreground">
                  &ldquo;{signal.quote}&rdquo;
                </blockquote>
              )}
              {signal.source_identifier && (
                /^https?:\/\//.test(signal.source_identifier) ? (
                  <a
                    href={signal.source_identifier}
                    target="_blank"
                    rel="noreferrer noopener"
                    className="mt-1 block break-all text-violet-300 hover:underline"
                  >
                    {signal.source_identifier}
                  </a>
                ) : (
                  <p className="mt-1 text-muted-foreground">Source: {signal.source_identifier}</p>
                )
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function ClaimList({
  title,
  note,
  tone,
  empty,
  claims,
}: {
  title: string;
  note: string;
  tone: string;
  empty: string;
  claims: ContractClaim[];
}) {
  return (
    <div>
      <p className={cn("font-medium", tone)}>
        {title} · {claims.length}
      </p>
      <p className="text-[11px] text-muted-foreground/80">{note}</p>
      <ul className="mt-1 space-y-1">
        {claims.map((claim) => (
          <li key={claim.id} title={claim.reason}>
            — {claim.text}
          </li>
        ))}
        {claims.length === 0 && (
          <li className="italic text-muted-foreground/70">{empty}</li>
        )}
      </ul>
    </div>
  );
}

/**
 * The claim contract, as three mutually exclusive sets plus the inventory they
 * were drawn from. The separation is the point: forbidden is what is not true
 * of us, withheld is what we are choosing not to spend here, and only the
 * campaign-safe set is ever handed to a writer.
 */
function ClaimContractView({
  recommendation,
}: {
  recommendation: CampaignRecommendation;
}) {
  const contract = recommendation.claim_contract;

  if (!contract) {
    // Persisted before the contract existed. Show what this dossier actually
    // has rather than inventing a contract for it, and say so.
    return (
      <div className="space-y-2">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <p className="font-medium text-foreground/80">
              Allowed claims · {recommendation.allowed_claims.length}
            </p>
            <ul className="mt-1 space-y-1">
              {recommendation.allowed_claims.map((claim) => (
                <li key={claim}>— {claim}</li>
              ))}
              {recommendation.allowed_claims.length === 0 && (
                <li className="italic text-muted-foreground/70">None licensed.</li>
              )}
            </ul>
          </div>
          <div>
            <p className="font-medium text-foreground/80">
              Forbidden claims · {recommendation.forbidden_claims.length}
            </p>
            <ul className="mt-1 space-y-1">
              {recommendation.forbidden_claims.map((claim) => (
                <li key={claim}>— {claim}</li>
              ))}
              {recommendation.forbidden_claims.length === 0 && (
                <li className="italic text-muted-foreground/70">None added.</li>
              )}
            </ul>
          </div>
        </div>
        <p className="italic text-muted-foreground/70">
          This dossier was built before the claim contract, so its two lists are not
          guaranteed to be disjoint. Regenerate it to get the stricter separation.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <ClaimList
          title="Campaign-safe claims"
          note="The only claims the writer receives."
          tone="text-foreground/80"
          empty="None licensed for this audience."
          claims={contract.campaign_allowed_claims}
        />
        <ClaimList
          title="Forbidden"
          note="Not true of us. Never sayable."
          tone="text-destructive"
          empty="None added."
          claims={contract.forbidden_claims}
        />
        <ClaimList
          title="Withheld"
          note="Arguable, deliberately unspent here."
          tone="text-amber-500"
          empty="Nothing held back."
          claims={contract.withheld_claims}
        />
      </div>
      {contract.warnings.length > 0 && (
        <details className="rounded-xl border border-amber-400/25 bg-amber-400/[0.05] p-2">
          <summary className="cursor-pointer font-medium text-amber-500">
            Contract warnings · {contract.warnings.length}
          </summary>
          <ul className="mt-2 space-y-1">
            {contract.warnings.map((warning) => (
              <li key={warning}>— {warning}</li>
            ))}
          </ul>
        </details>
      )}
      <details className="rounded-xl bg-black/20 ring-1 ring-white/[0.06] p-2">
        <summary className="cursor-pointer font-medium text-foreground/90">
          Full verified product facts · {contract.verified_product_claims.length}
        </summary>
        <p className="mt-1 text-[11px] text-muted-foreground/80">
          Everything the product knowledge establishes, campaign-safe or not. This is
          the inventory the three sets above were drawn from, not a list of things
          this campaign may say.
        </p>
        <ul className="mt-2 space-y-1">
          {contract.verified_product_claims.map((claim) => (
            <li key={claim.id} title={claim.reason}>
              — {claim.text}
              {claim.evidence_ids.length > 0 && (
                <span className="ml-1 font-mono text-[10px] text-muted-foreground">
                  [{claim.evidence_ids.join(", ")}]
                </span>
              )}
            </li>
          ))}
          {contract.verified_product_claims.length === 0 && (
            <li className="italic text-muted-foreground/70">
              No product claims recorded.
            </li>
          )}
        </ul>
      </details>
    </div>
  );
}

function DossierResult({
  research,
  relevance,
}: {
  research: AudienceResearch;
  relevance: RelevanceDossierStatus;
}) {
  const dossier = relevance.dossier;
  if (!dossier) return null;
  const evidence = new Map(dossier.evidence.map((item) => [item.id, item]));
  const problems = new Map(research.problems.map((problem) => [problem.id, problem]));

  return (
    <details className="rounded-xl border border-violet-400/25 bg-violet-500/[0.07] p-3 text-xs">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 font-medium">
        Relevance dossier v{relevance.generation_version}
        <Badge variant={relevance.status === "stale" ? "destructive" : "secondary"}>
          {relevance.status}
        </Badge>
      </summary>
      <div className="mt-3 space-y-4 text-muted-foreground">
        {relevance.status === "stale" && <p className="rounded-md bg-amber-500/10 p-3 text-amber-200">This is a historical recommendation. Rebuild the dossier to use current sources and comparison rules.</p>}
        {dossier.recommendation && (
          <div
            className={cn(
              "space-y-3 rounded-md border p-3",
              dossier.recommendation.readiness === "NO_GO" ||
                dossier.recommendation.readiness === "DISCOVERY_ONLY"
                ? "border-amber-500/50 bg-amber-500/10"
                : "border-primary/40 bg-primary/10",
            )}
          >
            {/*
              One label. `readiness` is the same verdict under a second name —
              the two were rendered side by side and read as "NOT RECOMMENDEDNO
              GO", which looked like two findings rather than one.
            */}
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                variant={
                  dossier.recommendation.state === "NOT_RECOMMENDED"
                    ? "destructive"
                    : "default"
                }
              >
                {dossier.recommendation.state.replaceAll("_", " ")}
              </Badge>
            </div>
            <ul className="space-y-1">
              {dossier.recommendation.reasons.map((reason) => (
                <li key={reason}>— {reason}</li>
              ))}
            </ul>
            {dossier.recommendation.eligible_subsegment && (
              <p>Eligible subsegment: {dossier.recommendation.eligible_subsegment}</p>
            )}
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {(
                [
                  ["Qualified", dossier.recommendation.qualified_companies],
                  ["Adjacent", dossier.recommendation.adjacent_companies],
                  ["Excluded", dossier.recommendation.excluded_companies],
                  ["Unverified", dossier.recommendation.unverified_companies],
                ] as const
              ).map(([label, companies]) => (
                <div key={label} className="rounded bg-background/50 p-2">
                  <p className="font-medium text-foreground/80">{label} · {companies.length}</p>
                  {companies.map((company) => (
                    <p key={company.prospect_id} className="mt-1">
                      {company.name}
                      {company.hard_disqualifiers_triggered.length > 0 &&
                        ` · ${company.hard_disqualifiers_triggered.join(", ")}`}
                    </p>
                  ))}
                </div>
              ))}
            </div>
            <ClaimContractView recommendation={dossier.recommendation} />
            {dossier.recommendation.unresolved_objections.length > 0 && (
              <p>
                Unresolved objections: {dossier.recommendation.unresolved_objections.join(" · ")}
              </p>
            )}
            <p className="font-medium text-foreground/80">
              Next: {dossier.recommendation.recommended_next_action}
            </p>
            {dossier.recommendation.override_risk && (
              <p className="text-amber-300">Override risk: {dossier.recommendation.override_risk}</p>
            )}
          </div>
        )}
        {dossier.orientation && (
          <p className="text-sm font-medium text-foreground">{dossier.orientation}</p>
        )}

        {dossier.defining_need_fit && (
          <div className="space-y-2 rounded-md border border-border p-3 text-sm">
            <p className="font-medium">Fit for the complete audience need: {dossier.defining_need_fit.status}</p>
            {dossier.defining_need_fit.why && <p>{dossier.defining_need_fit.why}</p>}
            {dossier.defining_need_fit.caveat && <p>{dossier.defining_need_fit.caveat}</p>}
            {dossier.defining_need_fit.unverified_requirements.length > 0 && (
              <ul className="list-disc space-y-1 pl-4 text-amber-300">
                {dossier.defining_need_fit.unverified_requirements.map((requirement) => (
                  <li key={requirement}>Needs verification: {requirement}</li>
                ))}
              </ul>
            )}
            {(dossier.defining_need_fit.decision_gaps ?? []).map((question) => (
              <p key={question} className="text-amber-300">Worth verifying before the campaign — {question}</p>
            ))}
          </div>
        )}

        <div className="space-y-1 font-mono text-[10px]">
          <p>Knowledge v{dossier.knowledge_version} · {dossier.knowledge_id}</p>
          <p>
            Audience research v{dossier.audience_research_version} ·{" "}
            {dossier.audience_research_id}
          </p>
          <p>Market scan v{dossier.market_scan_version} · {dossier.market_scan_id}</p>
          {dossier.capability_profile_id && (
            <p>
              Capability profile v{dossier.capability_profile_version} · {dossier.capability_profile_id}
            </p>
          )}
          {dossier.qualification_fingerprint && (
            <p>Qualification set · {dossier.qualification_fingerprint}</p>
          )}
          <p className="font-sans">
            Built {formatAbsolute(dossier.built_at)}
          </p>
        </div>

        {relevance.stale_reasons.length > 0 && (
          <div className="rounded-md bg-destructive/10 p-2 text-destructive">
            <p className="font-medium">Refresh needed</p>
            <ul className="mt-1 space-y-0.5">
              {relevance.stale_reasons.map((reason) => (
                <li key={reason}>— {STALE_REASON[reason] ?? reason.replaceAll("_", " ")}</li>
              ))}
            </ul>
          </div>
        )}

        {!!dossier.value_propositions?.length && (
          <div>
            <p className="font-medium text-foreground/80">Documented buyer outcomes</p>
            <ul className="mt-1 space-y-2">
              {dossier.value_propositions.map((value) => (
                <li key={value.problem_id || value.buyer_outcome}>
                  <p>{value.buyer_outcome}</p>
                  {value.conditions?.map((condition) => <p key={condition}>{condition}</p>)}
                  {value.evidence_ids?.map((id) => (
                    <DossierEvidenceReference key={id} evidence={evidence.get(id)} />
                  ))}
                </li>
              ))}
            </ul>
          </div>
        )}

        {BAND_ORDER.map((band) => {
          const items = dossier.ranked_relevance.filter((item) => item.band === band);
          if (items.length === 0) return null;
          return (
            <div key={band}>
              <p className="font-medium text-foreground/80">{band}</p>
              <ul className="mt-1 space-y-2">
                {items.map((item) => (
                  <li key={item.evidence_id}>
                    <p>
                      {item.why}
                      {item.territory && (
                        <Badge variant="outline" className="ml-1 capitalize">
                          {item.territory.replaceAll("_", " ")}
                        </Badge>
                      )}
                    </p>
                    {item.problem_ids.length > 0 && (
                      <p className="mt-0.5">
                        Problems: {item.problem_ids.join(", ")}
                      </p>
                    )}
                    <DossierEvidenceReference evidence={evidence.get(item.evidence_id)} />
                  </li>
                ))}
              </ul>
            </div>
          );
        })}

        {dossier.problem_fits.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">Problem fits</p>
            <ul className="mt-1 space-y-2">
              {dossier.problem_fits.map((fit) => (
                <li key={fit.problem_id} className="rounded-md bg-background/40 p-2">
                  <p>
                    <Badge variant="outline">{fit.verdict}</Badge>{" "}
                    <span className="text-foreground/80">
                      {fit.problem_id} · {problems.get(fit.problem_id)?.statement}
                    </span>
                  </p>
                  {fit.why && <p className="mt-1">{fit.why}</p>}
                  {fit.caveat && <p className="mt-1 text-amber-300">Caveat: {fit.caveat}</p>}
                  {fit.materiality_basis && <p className="mt-1">{fit.materiality_basis}</p>}
                  {fit.evidence_ids.map((id) => (
                    <DossierEvidenceReference key={id} evidence={evidence.get(id)} />
                  ))}
                </li>
              ))}
            </ul>
          </div>
        )}

        {dossier.segment_objections.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">Segment-specific objections</p>
            <ul className="mt-1 space-y-2">
              {dossier.segment_objections.map((objection) => (
                <li key={objection.objection}>
                  <p className="text-foreground/80">{objection.objection}</p>
                  <p>
                    {objection.answer
                      ? `Licensed answer: ${objection.answer}`
                      : "No licensed answer in the current product material."}
                  </p>
                  {objection.evidence_ids.map((id) => (
                    <DossierEvidenceReference key={id} evidence={evidence.get(id)} />
                  ))}
                </li>
              ))}
            </ul>
          </div>
        )}

        {dossier.silences.length > 0 && (
          <div>
            <p className="font-medium text-foreground/80">Unsupported audience needs</p>
            <ul className="mt-1 space-y-2">
              {dossier.silences.map((silence) => (
                <li key={silence.problem_id}>
                  <p className="text-foreground/80">
                    {silence.problem_id} · {problems.get(silence.problem_id)?.statement}
                  </p>
                  <p>{silence.reason}</p>
                  {silence.question && <p className="text-amber-300">Ask: {silence.question}</p>}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <p>
            Validation: {dossier.validation_counts.dropped_items} dropped ·{" "}
            {dossier.validation_counts.normalized_items} normalized
          </p>
          {dossier.validation_warnings.length > 0 && (
            <ul className="mt-1 space-y-0.5">
              {dossier.validation_warnings.map((warning) => (
                <li key={warning}>— {warning}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </details>
  );
}

/** The audience form.
 *
 * Four required lines, and they are four rather than one free-text paragraph
 * because they are exactly what the backend's admission check reads as a
 * situation rather than a category. `signals` and `where` sit beside them
 * marked for what they unlock: they are what a research pass actually spends
 * its search on, and an audience without them saves fine and comes back with a
 * receipt saying so. That receipt is the same code path a mapped audience goes
 * through, which is why nothing here re-implements the rule. */
const KIND_OPTIONS: SegmentKind[] = [
  "core",
  "adjacent",
  "influencer",
  "channel",
  "triggered",
  "unintended",
];

const SOPHISTICATION_OPTIONS: { value: string; label: string }[] = [
  { value: "unaware", label: "Does not know they have the problem" },
  { value: "problem_aware", label: "Knows the problem, not the solutions" },
  { value: "solution_aware", label: "Knows solutions like this exist" },
  { value: "product_aware", label: "Knows this product" },
  { value: "most_aware", label: "Ready to decide" },
];

type AudienceDraft = Record<string, string>;

const EMPTY_DRAFT: AudienceDraft = {
  name: "",
  organization: "",
  workflow: "",
  need: "",
  signals: "",
  where: "",
  kind: "core",
  sophistication: "problem_aware",
  who: "",
  why_them: "",
  trigger: "",
  pains: "",
  objection: "",
  angle: "",
  population: "",
  buyer_role: "",
  user_role: "",
  current_alternative: "",
};

/** One line per entry, blanks dropped. Blank entries are typing rather than
 * content, and admission counts signals — a blank one would count. */
function listOf(value: string): string[] {
  return value
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
}

function draftOf(segment: MappedSegment): AudienceDraft {
  return {
    ...EMPTY_DRAFT,
    name: segment.name,
    organization: segment.organization,
    workflow: segment.workflow,
    need: segment.need,
    signals: segment.signals.join("\n"),
    where: segment.where.join("\n"),
    kind: segment.kind,
    sophistication: segment.sophistication,
    who: segment.who,
    why_them: segment.why_them,
    trigger: segment.trigger,
    pains: segment.pains.join("\n"),
    objection: segment.objection,
    angle: segment.angle,
    population: segment.population,
    buyer_role: segment.buyer_role,
    user_role: segment.user_role,
    current_alternative: segment.current_alternative,
  };
}

function requestOf(draft: AudienceDraft): Partial<UserAudienceInput> {
  return {
    ...draft,
    kind: draft.kind as SegmentKind,
    signals: listOf(draft.signals),
    where: listOf(draft.where),
    pains: listOf(draft.pains),
  } as Partial<UserAudienceInput>;
}

const FIELD_CLASS = "w-full rounded-md border bg-background p-2 text-sm";

function AudienceField({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
    </label>
  );
}

function AudienceForm({
  brandId,
  initial,
  suggestion,
  onSaved,
  onCancel,
}: {
  brandId: string;
  initial?: MappedSegment;
  suggestion?: ApiSchemas["AudienceDraftSuggestion"];
  onSaved: (segment: MappedSegment) => void;
  onCancel: () => void;
}) {
  const [draft, setDraft] = useState<AudienceDraft>(
    initial ? draftOf(initial) : suggestion ? {
      ...EMPTY_DRAFT, name: suggestion.name, organization: suggestion.organization,
      workflow: suggestion.workflow, need: suggestion.need, trigger: suggestion.trigger ?? "",
    } : EMPTY_DRAFT,
  );
  const [saving, setSaving] = useState(false);
  const editing = Boolean(initial);
  const ready = ["name", "organization", "workflow", "need"].every((key) =>
    draft[key].trim(),
  );

  function set(key: string) {
    return (
      event: React.ChangeEvent<
        HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement
      >,
    ) => setDraft((current) => ({ ...current, [key]: event.target.value }));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!ready || saving) return;
    setSaving(true);
    try {
      const body = requestOf(draft);
      const saved = editing
        ? await api.updateAudience(brandId, body)
        : await api.addAudience(brandId, body);
      // The receipt, not a cheerful confirmation: the useful thing to know on
      // save is whether this can be researched yet, and if not, exactly what
      // is missing. The words are the backend's own.
      if (saved.researchable) {
        toast.success(`${saved.name} is ready to research.`);
      } else {
        toast(`${saved.name} saved.`, {
          description: saved.researchability_reasons.join(" "),
        });
      }
      onSaved(saved);
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not save that audience",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {suggestion && (
        <p className="text-sm text-muted-foreground">Review the suggested audience and correct anything that changes who you want to reach.</p>
      )}
      <div className="space-y-3">
        <AudienceField
          label="Call them"
          hint="The name research, prospect lists and campaigns will know them by."
        >
          <input
            className={FIELD_CLASS}
            value={draft.name}
            maxLength={120}
            disabled={saving || editing}
            placeholder="Parents dealing with a car seat spill"
            onChange={set("name")}
          />
        </AudienceField>
        {editing && (
          <p className="text-xs text-muted-foreground">
            The name stays as it is. Research versions, prospects and campaigns all
            point at this audience by name, and renaming it would orphan them.
          </p>
        )}
        <AudienceField
          label="Who they are"
          hint={suggestion?.clarify_field === "organization" ? suggestion.clarification : undefined}
        >
          <input
            className={FIELD_CLASS}
            value={draft.organization}
            maxLength={400}
            disabled={saving}
            placeholder="Parents who use a child car seat most days"
            onChange={set("organization")}
          />
        </AudienceField>
        <AudienceField
          label="What they are doing when this matters"
          hint={suggestion?.clarify_field === "workflow" ? suggestion.clarification : undefined}
        >
          <input
            className={FIELD_CLASS}
            value={draft.workflow}
            maxLength={400}
            disabled={saving}
            placeholder="Cleaning a milk spill from a child car seat"
            onChange={set("workflow")}
          />
        </AudienceField>
        <AudienceField label="What they need to change about it"
          hint={suggestion?.clarify_field === "need" ? suggestion.clarification : undefined}>
          <input
            className={FIELD_CLASS}
            value={draft.need}
            maxLength={400}
            disabled={saving}
            placeholder="Remove the smell from the seat they still need"
            onChange={set("need")}
          />
        </AudienceField>
        {suggestion?.trigger && (
          <AudienceField label="What starts them looking">
            <input className={FIELD_CLASS} value={draft.trigger} maxLength={400} disabled={saving} onChange={set("trigger")} />
          </AudienceField>
        )}
      </div>

      <details className="space-y-3 rounded-xl border p-3">
        <summary className="cursor-pointer text-sm font-medium">Research hints (optional)</summary>
        <p className="text-xs text-muted-foreground">MarketingOS can look for sources using the situation above. Add a clue if you know one. A prospect search requires an observable signal and a specific venue.</p>
        <AudienceField
          label="How you recognise one from the outside"
          hint="One per line. Something you could look at without asking them."
        >
          <textarea
            className={FIELD_CLASS}
            rows={2}
            value={draft.signals}
            disabled={saving}
            placeholder="A parent asks how to remove a sour milk smell from the seat"
            onChange={set("signals")}
          />
        </AudienceField>
        <AudienceField
          label="Where to look"
          hint="One named community, review site or directory per line."
        >
          <textarea
            className={FIELD_CLASS}
            rows={2}
            value={draft.where}
            disabled={saving}
            placeholder="A parenting forum with discussions about child car seat cleaning"
            onChange={set("where")}
          />
        </AudienceField>
      </details>

      <details className="rounded-lg border p-3">
        <summary className="cursor-pointer text-sm font-medium">
          More detail (optional)
        </summary>
        <p className="mt-2 text-xs text-muted-foreground">
          None of this is needed to save or to research. It is what makes a campaign
          to this buyer read differently from a campaign to any other, and it can be
          added later.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <AudienceField label="How you arrived at them">
            <select
              className={FIELD_CLASS}
              value={draft.kind}
              disabled={saving}
              onChange={set("kind")}
            >
              {KIND_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  {KIND_LABELS[option]}
                </option>
              ))}
            </select>
          </AudienceField>
          <AudienceField label="How much they already know">
            <select
              className={FIELD_CLASS}
              value={draft.sophistication}
              disabled={saving}
              onChange={set("sophistication")}
            >
              {SOPHISTICATION_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </AudienceField>
          <AudienceField label="One of them, in a sentence">
            <input
              className={FIELD_CLASS}
              value={draft.who}
              maxLength={600}
              disabled={saving}
              onChange={set("who")}
            />
          </AudienceField>
          <AudienceField label="Why this product matters to them">
            <input
              className={FIELD_CLASS}
              value={draft.why_them}
              maxLength={600}
              disabled={saving}
              onChange={set("why_them")}
            />
          </AudienceField>
          {!suggestion?.trigger && <AudienceField label="What starts them looking">
            <input
              className={FIELD_CLASS}
              value={draft.trigger}
              maxLength={400}
              disabled={saving}
              onChange={set("trigger")}
            />
          </AudienceField>}
          <AudienceField label="The line to open on">
            <input
              className={FIELD_CLASS}
              value={draft.angle}
              maxLength={600}
              disabled={saving}
              onChange={set("angle")}
            />
          </AudienceField>
          <AudienceField label="What it costs them today" hint="One per line.">
            <textarea
              className={FIELD_CLASS}
              rows={2}
              value={draft.pains}
              disabled={saving}
              onChange={set("pains")}
            />
          </AudienceField>
          <AudienceField label="Why they would say no">
            <input
              className={FIELD_CLASS}
              value={draft.objection}
              maxLength={600}
              disabled={saving}
              onChange={set("objection")}
            />
          </AudienceField>
          <AudienceField label="Who signs" hint="The decision maker.">
            <input
              className={FIELD_CLASS}
              value={draft.buyer_role}
              maxLength={200}
              disabled={saving}
              onChange={set("buyer_role")}
            />
          </AudienceField>
          <AudienceField label="Who uses it day to day">
            <input
              className={FIELD_CLASS}
              value={draft.user_role}
              maxLength={200}
              disabled={saving}
              onChange={set("user_role")}
            />
          </AudienceField>
          <AudienceField label="What they do instead today">
            <input
              className={FIELD_CLASS}
              value={draft.current_alternative}
              maxLength={400}
              disabled={saving}
              onChange={set("current_alternative")}
            />
          </AudienceField>
          <AudienceField label="How many of them" hint="Vague is fine; invented precision is not.">
            <input
              className={FIELD_CLASS}
              value={draft.population}
              maxLength={200}
              disabled={saving}
              placeholder="roughly 12,000 UK stores"
              onChange={set("population")}
            />
          </AudienceField>
        </div>
      </details>

      <div className="flex items-center gap-2">
        <Button type="submit" size="sm" disabled={!ready || saving}>
          {saving ? "Saving…" : editing ? "Save changes" : suggestion ? "Confirm audience" : "Add audience"}
        </Button>
        <Button type="button" size="sm" variant="ghost" disabled={saving} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** The way in for somebody who already knows who they sell to.
 *
 * Open by default when nothing has been mapped, because that is the state
 * where describing the buyer beats buying a search to be told what the user
 * already knew. */
function AudienceAdder({
  brandId,
  defaultOpen,
  onSaved,
  onDraft,
  draftJob,
  busy,
}: {
  brandId: string;
  defaultOpen: boolean;
  onSaved: (segment: MappedSegment) => void;
  onDraft: (description: string) => Promise<MarketJob>;
  draftJob: MarketJob | null;
  busy: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const [description, setDescription] = useState("");
  const [manual, setManual] = useState(false);
  const [requestedAt, setRequestedAt] = useState<string | null>(null);
  const [error, setError] = useState("");
  const matchingJob = requestedAt && draftJob && Date.parse(draftJob.started_at) >= Date.parse(requestedAt)
    ? draftJob : null;
  const suggestion = matchingJob?.audience_draft ?? undefined;

  function close() {
    setOpen(false);
    setManual(false);
    setDescription("");
    setRequestedAt(null);
    setError("");
  }

  async function suggest(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const started = await onDraft(description.trim());
      setRequestedAt(started.started_at);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not draft this audience.");
    }
  }

  if (!open) return <div className="flex flex-wrap items-center justify-between gap-3 px-1 py-1"><p className="text-xs text-muted-foreground">Know another buyer group? Add it to this map.</p><Button size="sm" variant="outline" onClick={() => setOpen(true)}>Add an audience</Button></div>;

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
        <div>
          <CardTitle className="text-base">Add an audience yourself</CardTitle>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
            Describe the buyer and the situation that brings them to your offer.
          </p>
        </div>
      </CardHeader>
      <CardContent>
        {manual || suggestion ? (
          <AudienceForm
            key={suggestion ? requestedAt : "manual"}
            brandId={brandId}
            suggestion={suggestion}
            onSaved={(saved) => {
              close();
              onSaved(saved);
            }}
            onCancel={() => { setRequestedAt(null); setManual(false); }}
          />
        ) : (
          <form onSubmit={(event) => void suggest(event)} className="space-y-3">
            <AudienceField label="Who do you want to reach?">
              <Textarea rows={2} maxLength={1200} value={description} disabled={busy}
                placeholder="Parents whose child’s car seat still smells after a milk spill and who need it for daily trips."
                onChange={(event) => setDescription(event.target.value)} />
            </AudienceField>
            {matchingJob?.state === "running" && <p role="status" className="text-sm">Drafting your audience…</p>}
            {(error || matchingJob?.state === "failed") && <p role="alert" className="text-sm text-red-300">{error || matchingJob?.error}</p>}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" type="submit" disabled={busy || description.trim().length < 8}>Draft audience</Button>
              <Button size="sm" type="button" variant="outline" disabled={busy} onClick={() => setManual(true)}>Enter details myself</Button>
              <Button size="sm" type="button" variant="ghost" onClick={close}>Cancel</Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}


/** One mapped buyer.
 *
 * `basis` is given as much room as the rate, deliberately. The number on its
 * own is a claim the user can only over-trust or ignore; the number next to
 * the reasoning that produced it is one they can correct in ten seconds — and
 * they are the person in the room who actually knows this market. */
function SegmentCard({
  brandId,
  segment,
  initiallyExpanded,
  selected,
  prospects,
  research,
  relevance,
  onSelect,
  onProspect,
  onResearch,
  onDossier,
  onChanged,
  busy,
}: {
  brandId: string;
  segment: MappedSegment;
  initiallyExpanded: boolean;
  selected: boolean;
  prospects: number;
  research?: AudienceResearch;
  relevance?: RelevanceDossierStatus;
  onSelect: () => void;
  onProspect: () => void;
  onResearch: () => void;
  onDossier: (rebuild: boolean, verifyProductGaps?: boolean) => void;
  onChanged: () => void;
  busy: boolean;
}) {
  const [expanded, setExpanded] = useState(initiallyExpanded);
  const detailsId = useId();
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState(false);
  const mine = segment.added_by === "user";
  const readiness = relevance?.status === "current" ? relevance.dossier?.recommendation?.readiness : null;
  const canPrepare = readiness === "GO" || readiness === "GO_NARROW";
  const canRetryResearch = readiness === "DISCOVERY_ONLY" && research
    && (mine || !research.situation || !research.problems.length);
  const blockedReasons = relevance?.dossier?.recommendation?.reasons ?? [];

  async function remove() {
    setRemoving(true);
    try {
      await api.deleteAudience(brandId, segment.name);
      toast.success(`${segment.name} removed. Its research is still on file.`);
      onChanged();
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Could not remove that audience",
      );
      setRemoving(false);
      setConfirming(false);
    }
  }

  if (editing) {
    return (
      <Card className="ring-1 ring-primary/50">
        <CardHeader>
          <CardTitle className="text-base">Editing {segment.name}</CardTitle>
        </CardHeader>
        <CardContent>
          <AudienceForm
            brandId={brandId}
            initial={segment}
            onSaved={() => {
              setEditing(false);
              onChanged();
            }}
            onCancel={() => setEditing(false)}
          />
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className={cn("min-w-0 transition-shadow hover:ring-violet-400/30", expanded && "xl:col-span-2", selected && "ring-2 ring-violet-400/60")}>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <button type="button" onClick={onSelect} aria-pressed={selected} title="Filter organisations by this audience" className="min-w-0 flex-1 space-y-1 rounded text-left focus-visible:outline-2 focus-visible:outline-ring">
          <CardTitle className="text-base">{segment.name}</CardTitle>
          <p className="text-xs text-muted-foreground">
            {mine ? "Your audience hypothesis" : KIND_LABELS[segment.kind] ?? segment.kind}
            {segment.population ? ` · Population: ${segment.population}` : ""}
          </p>
        </button>
        <div className="flex shrink-0 flex-col items-end gap-1">
          {mine && <Badge variant="outline">You added this</Badge>}
          <Badge
            variant={segment.researchable ? "secondary" : "destructive"}
            className="capitalize"
          >
            {researchabilityLabel(segment.researchability)}
          </Badge>
          <Badge variant={segment.assessment.priority === "incompatible" ? "destructive" : "secondary"}>
            {segment.assessment.priority === "explore_first" ? "Explore first" : segment.assessment.priority === "review_first" ? "Review counterevidence" : segment.assessment.priority === "incompatible" ? "Ruled out" : segment.assessment.evidence_strength === "absent" ? "Assumption · no buyer evidence yet" : "Early signal · needs research"}
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        {(segment.who || segment.organization) && (
          <div><p className="mb-1 text-xs text-muted-foreground">Audience hypothesis — validate against the assessment below</p><ExpandableText text={segment.who || segment.organization} className="text-foreground/90" limit={200} /></div>
        )}
        <dl className="grid grid-cols-2 gap-3 rounded-xl bg-black/20 ring-1 ring-white/[0.06] p-3 text-xs sm:grid-cols-3">
          {[
            { label: "Product fit", value: segment.assessment.compatibility },
            { label: "Problem evidence", value: segment.assessment.evidence_strength },
            { label: "Usage or purchase", value: segment.assessment.usage_or_purchase === "captured" ? "Evidence captured" : "Not established" },
            { label: "Searchability", value: segment.assessment.findability },
            { label: "Reachability", value: segment.assessment.reachability === "venue_identified" ? "Venue identified · access to check" : "Not established" },
          ].map((item) => <div key={item.label} className="min-w-0"><dt className="text-[10px] text-muted-foreground">{item.label}</dt><dd className="mt-1 break-words font-medium capitalize">{item.value.replaceAll("_", " ")}</dd></div>)}
        </dl>
        {segment.assessment.counterevidence_summary?.length > 0 ? <div className="rounded-lg bg-amber-500/10 p-3 text-xs text-amber-200"><p className="font-medium">Counterevidence and its consequence</p><ul className="mt-1 space-y-1">{segment.assessment.counterevidence_summary.map((item, index) => <li key={index}>{item}</li>)}</ul></div> : segment.assessment.counterevidence > 0 && <p className="text-xs text-amber-300">Counterevidence was captured, but its consequence was not assessed in this older map. Review the sources before proceeding.</p>}
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-controls={detailsId}
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {expanded ? "Hide audience details" : "Audience details & evidence"}<ChevronDown className={cn("size-3.5", expanded && "rotate-180")} />
        </Button>
        <div id={detailsId} hidden={!expanded} className="space-y-3 rounded-2xl bg-black/20 p-4 ring-1 ring-white/[0.06]">
          {expanded && <div className="space-y-3">
            {segment.organization && (
              <p className="text-xs">Proposed organization: {segment.organization}</p>
            )}
            {segment.workflow && (
              <p className="text-xs">What they are doing: {segment.workflow}</p>
            )}
            {segment.need && <p className="text-xs">What they need: {segment.need}</p>}
            {segment.user_role && <p className="text-xs">User: {segment.user_role}</p>}
            {segment.buyer_role && <p className="text-xs">Decision maker: {segment.buyer_role}</p>}
            {segment.current_alternative && <p className="text-xs">Current workaround: {segment.current_alternative}</p>}
            {segment.why_them && (
              <p className="text-muted-foreground">Relevance hypothesis: {segment.why_them}</p>
            )}
            {segment.trigger && (
              <p className="text-muted-foreground">Proposed trigger: {segment.trigger}</p>
            )}
            {segment.angle && (
              <p className="rounded-md bg-muted/40 p-2 text-xs">
                Open on: <span className="text-foreground">{segment.angle}</span>
              </p>
            )}
            {segment.objection && (
              <p className="text-xs text-muted-foreground">
                They say no because: {segment.objection}
              </p>
            )}
            {segment.basis && (
              <p className="text-xs text-muted-foreground">
                Commercial hypothesis: {segment.basis}
              </p>
            )}
            {segment.assessment.reasons.length > 0 && (
              <ul className="space-y-1 text-xs text-muted-foreground">
                {segment.assessment.reasons.map((reason, i) => <li key={i}>{reason}</li>)}
              </ul>
            )}
            {segment.assessment.evidence.length > 0 && (
              <details className="rounded-md border p-3 text-xs">
                <summary className="cursor-pointer font-medium">Verified quotations ({segment.assessment.evidence.length})</summary>
                <p className="mt-2 text-muted-foreground">The quotation is verified. Its interpretation and purchase intent remain hypotheses.</p>
                {segment.assessment.evidence.map((evidence, i) => (
                  <div key={i} className="mt-3 space-y-1 border-t pt-2">
                    <p>{evidence.kind}: {evidence.claim}</p>
                    {evidence.kind === "counterevidence" && (
                      <p className="text-muted-foreground">
                        Impact assessment: {evidence.impact}{evidence.impact_reason ? ` — ${evidence.impact_reason}` : " — not assessed"}
                      </p>
                    )}
                    <blockquote className="border-l-2 pl-2 text-muted-foreground">{evidence.quote}</blockquote>
                    <a className="break-all text-violet-300 underline" href={evidence.url} target="_blank" rel="noopener noreferrer">{evidence.url}</a>
                    {evidence.fetched_at && <p className="text-muted-foreground">Fetched {formatDate(evidence.fetched_at)}</p>}
                  </div>
                ))}
              </details>
            )}
            {segment.assessment.unknowns.length > 0 && (
              <div className="rounded-md bg-amber-500/10 p-3 text-xs text-amber-200">
                <p className="font-medium">Still to verify</p>
                <ul className="mt-1 space-y-1">{segment.assessment.unknowns.map((item, i) => <li key={i}>{item}</li>)}</ul>
              </div>
            )}

            <div
              className={cn(
                "rounded-md p-2 text-xs",
                segment.researchable
                  ? "bg-muted/40 text-muted-foreground"
                  : "bg-destructive/10 text-destructive",
              )}
            >
              <p className="font-medium text-foreground">
                {segment.researchable ? "Ready for audience research" : "Add a more specific situation before researching"}
              </p>
              <ul className="mt-1 space-y-0.5">
                {segment.researchability_reasons.map((reason) => (
                  <li key={reason}>— {reason}</li>
                ))}
              </ul>
            </div>

            {segment.signals.length > 0 && (
              <div className="space-y-1">
                <p className="text-xs font-medium text-foreground/70">
                  How you recognise one from the outside
                </p>
                <ul className="space-y-0.5 text-xs text-muted-foreground">
                  {segment.signals.slice(0, 4).map((signal) => (
                    <li key={signal}>— {signal}</li>
                  ))}
                </ul>
              </div>
            )}
            {segment.where.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Findable at: {segment.where.slice(0, 3).join(" · ")}
              </p>
            )}

            <DefinitionReceipt definition={segment.definition} />

            {research && <ResearchResult research={research} />}

            {research && relevance && relevance.missing_prerequisites.length > 0 && (
              <div className="rounded-md bg-amber-500/10 p-2 text-xs text-amber-300">
                <p className="font-medium">Relevance dossier unavailable</p>
                <ul className="mt-1 space-y-0.5">
                  {relevance.missing_prerequisites.map((item) => (
                    <li key={item.code}>— {item.message}</li>
                  ))}
                </ul>
              </div>
            )}

            {research && relevance && (
              <DossierResult research={research} relevance={relevance} />
            )}

          </div>}
        </div>

        {canPrepare && (
          <NewCampaignDialog
            acquisitionOnly
            prefill={{ brandId, audienceSegment: segment.name }}
            trigger={<Button size="sm" disabled={busy}>Prepare an email for this audience</Button>}
          />
        )}
        {canRetryResearch && (
          <div className="space-y-2 rounded-md border border-amber-500/30 p-3 text-xs text-amber-200">
            {blockedReasons[1] && <p>{blockedReasons[1]}</p>}
            <p>If the sources describe a different buyer, situation or market, research this audience again to check the fit.</p>
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
          <Button size="sm" variant="ghost" onClick={onSelect}>View organisations · {prospects}</Button>
          <div className="flex flex-wrap gap-2">
            {mine && !confirming && (
              <Button
                size="sm"
                variant="ghost"
                disabled={removing}
                onClick={() => setConfirming(true)}
              >
                Remove
              </Button>
            )}
            {mine && confirming && (
              <>
                <Button
                  size="sm"
                  variant="destructive"
                  disabled={removing}
                  onClick={remove}
                >
                  {removing ? "Removing…" : "Really remove"}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={removing}
                  onClick={() => setConfirming(false)}
                >
                  Keep
                </Button>
              </>
            )}
            {mine && (
              <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                Edit
              </Button>
            )}
            {research && (
              <Button
                size="sm"
                variant={relevance?.dossier ? "outline" : "default"}
                disabled={
                  busy || !relevance || relevance.missing_prerequisites.length > 0
                }
                onClick={() => onDossier(Boolean(relevance?.dossier))}
              >
                {busy
                  ? "Working…"
                  : relevance?.dossier
                    ? "Rebuild dossier"
                    : "Generate relevance dossier"}
              </Button>
            )}
            {relevance?.status === "current" && Boolean(
              relevance.dossier?.defining_need_fit?.unverified_requirements.length ||
              relevance.dossier?.defining_need_fit?.decision_gaps?.length
            ) && (
              <Button size="sm" variant="outline" disabled={busy}
                title="Verify missing product facts in official sources and rebuild this dossier. May include a product-fit reassessment. Up to four model calls."
                onClick={() => onDossier(true, true)}>
                Verify product gaps
              </Button>
            )}
            <Button
              size="sm"
              disabled={busy || !segment.researchable}
              title={
                segment.researchable
                  ? undefined
                  : segment.researchability_reasons.join(" ")
              }
              onClick={onResearch}
            >
              {busy ? "Working…" : canRetryResearch ? "Research this audience again" : research ? "Refresh research" : "Research audience"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              title="Choose companies, professional people, or places to reach a consumer audience"
              onClick={onProspect}
            >
              {busy ? "Working…" : "Find prospects"}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

/** One named organisation.
 *
 * Every address on this card was found on a page the server fetched and
 * checked back against it — an invented one never gets this far. That is what
 * makes the copy button honest, and it is why `invented_contacts` is shown
 * rather than swallowed: a row that had to discard three is a row whose other
 * claims deserve the same suspicion. */
function ProspectCard({
  brandId,
  prospect,
  onDecided,
}: {
  brandId: string;
  prospect: Prospect;
  onDecided: (updated: Prospect) => void;
}) {
  const [deciding, setDeciding] = useState(false);

  async function decide(status: "kept" | "dismissed") {
    setDeciding(true);
    try {
      onDecided(await api.decideProspect(brandId, prospect.id, status));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save that");
    } finally {
      setDeciding(false);
    }
  }

  return (
    <Card className={cn(prospect.status === "dismissed" && "opacity-50")}>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <CardTitle className="text-base">
            <a
              href={prospect.url}
              target="_blank"
              rel="noreferrer noopener"
              className="hover:underline"
            >
              {prospect.name}
            </a>
          </CardTitle>
          <ExpandableText text={prospect.what_they_do || prospect.segment} className="text-xs text-muted-foreground" />
        </div>
        {prospect.qualification ? (
          <Badge variant={QUALIFICATION_VARIANT[prospect.qualification.classification]}>
            {prospect.qualification.classification}
          </Badge>
        ) : (
          <Badge variant="outline">Qualification needed</Badge>
        )}
      </CardHeader>

      <CardContent className="space-y-3 text-sm">
        {prospect.qualification && (
          <BrandDisclosure title="Qualification & evidence" description={`Product fit: ${prospect.qualification.product_capability_fit} · Expand to review the source checks`}><QualificationReceipt qualification={prospect.qualification} /></BrandDisclosure>
        )}
        {prospect.why_them && <ExpandableText text={prospect.why_them} />}
        {prospect.verbatim && (
          <blockquote className="border-l-2 border-border pl-3 text-xs text-foreground/80 italic">
            &ldquo;{prospect.verbatim}&rdquo;
          </blockquote>
        )}

        {prospect.contacts.length > 0 ? (
          <ul className="space-y-1">
            {prospect.contacts.map((contact) => (
              <li key={`${contact.kind}-${contact.value}`} className="flex flex-wrap items-center gap-2">
                <span className="text-muted-foreground">{CONTACT_ICONS[contact.kind]}</span>
                <span className="font-mono text-xs">{contact.value}</span>
                {contact.label && (
                  <span className="text-xs text-muted-foreground">({contact.label})</span>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-muted-foreground">
            {prospect.verified
              ? "They publish no way to contact them anywhere we could read."
              : prospect.note || "Their site could not be read."}
          </p>
        )}

        {prospect.invented_contacts > 0 && (
          <p className="rounded-md bg-amber-500/10 p-2 text-xs text-amber-300">
            {prospect.invented_contacts} contact detail
            {prospect.invented_contacts === 1 ? " was" : "s were"} reported that could not be
            found anywhere on their site, and discarded. Weigh the rest of this row
            accordingly.
          </p>
        )}
        {prospect.caveat && (
          <ExpandableText text={`Check first: ${prospect.caveat}`} className="text-xs text-amber-300/90" />
        )}

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-muted-foreground">
            {prospect.status === "kept"
              ? "on your list"
              : prospect.status === "dismissed"
                ? "dismissed — it will not be offered again"
                : `read ${prospect.pages_read} page${prospect.pages_read === 1 ? "" : "s"}`}
          </span>
          <div className="flex gap-2">
            <Button
              size="sm"
              variant="ghost"
              disabled={deciding || prospect.status === "dismissed"}
              onClick={() => decide("dismissed")}
            >
              Not for us
            </Button>
            <Button
              size="sm"
              disabled={deciding || prospect.status === "kept"}
              onClick={() => decide("kept")}
            >
              Keep
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

export function AudiencePanel({
  brandId,
  audience,
  focusAudience,
  onMap,
  onProspect,
  onResearch,
  onDossier,
  onDraft,
  draftJob,
  busy,
  runningKind,
}: {
  brandId: string;
  audience: AudienceRead;
  focusAudience: string | null;
  onMap: (options: MapOptions) => void;
  onProspect: (segment: string) => void;
  onResearch: (segment: string) => void;
  onDossier: (segment: string, rebuild: boolean, verifyProductGaps?: boolean) => void;
  onDraft: (description: string) => Promise<MarketJob>;
  draftJob: MarketJob | null;
  busy: boolean;
  runningKind: string | null;
}) {
  const [query, setQuery] = useState("");
  const [view, setView] = useState<"audiences" | "organisations">("audiences");
  const [organisationQuery, setOrganisationQuery] = useState("");
  const [priority, setPriority] = useState("all");
  const [savedAudience, setSavedAudience] = useState<string | null>(null);
  const [rows, setRows] = useState(audience.prospects);
  const [selected, setSelected] = useState<string | null>(null);
  const [prospectAudience, setProspectAudience] = useState<MappedSegment | null>(null);
  const [options, setOptions] = useState<MapOptions>(audience.map?.options ?? {
    geography: "", language: "", exclusions: "", objective: "customers", mode: "refresh",
  });
  const scopeControls = (
    <BrandDisclosure title="Search settings" description="Geography, language, exclusions and research budget">
      <p className="mt-2 text-xs text-muted-foreground">Reads up to ten source pages. Empty filters leave the search open. Changing the scope starts a new map.</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {([['geography', 'Countries or regions', 200], ['language', 'Audience language', 100], ['exclusions', 'Exclude industries or situations', 1000]] as const).map(([key, label, max]) => (
          <label key={key} className="space-y-1">
            <span>{label}</span>
            <input className="w-full rounded-md border bg-background p-2" value={options[key]} maxLength={max} disabled={busy} onChange={(event) => setOptions({ ...options, [key]: event.target.value })} />
          </label>
        ))}
        <label className="space-y-1">
          <span>Looking for</span>
          <select className="w-full rounded-md border bg-background p-2" value={options.objective} disabled={busy} onChange={(event) => setOptions({ ...options, objective: event.target.value as MapOptions['objective'] })}>
            <option value="customers">Direct customers</option><option value="partners">Partners and resellers</option><option value="both">Customers and partners</option>
          </select>
        </label>
      </div>
    </BrandDisclosure>
  );

  const demand = audience.map;
  const segments = demand?.segments.filter((segment) => {
    const matchesText = [segment.name, segment.who, segment.organization, segment.need, segment.kind].join(" ").toLowerCase().includes(query.trim().toLowerCase());
    return matchesText && (priority === "all" || segment.assessment.priority === priority);
  }).sort((left, right) => Number(right.name === savedAudience) - Number(left.name === savedAudience)) ?? [];
  const configuration = <div className="brand-configuration grid items-start gap-3 lg:grid-cols-2">{scopeControls}<CapabilityProfileCard brandId={brandId} initialProfile={audience.capability_profile} /></div>;
  const researchByAudience = useMemo(
    () => new Map(audience.research.map((item) => [item.audience_key, item])),
    [audience.research],
  );
  const relevanceByAudience = useMemo(
    () =>
      new Map(
        audience.relevance.map((item) => [audienceKey(item.audience_name), item]),
      ),
    [audience.relevance],
  );
  const bySegment = useMemo(() => {
    const counts = new Map<string, number>();
    for (const row of rows) {
      if (row.status === "dismissed") continue;
      counts.set(row.segment, (counts.get(row.segment) ?? 0) + 1);
    }
    return counts;
  }, [rows]);

  const scoped = selected ? rows.filter((row) => row.segment === selected) : rows;
  const visible = scoped.filter((row) => `${row.name} ${row.what_they_do} ${row.segment}`.toLowerCase().includes(organisationQuery.trim().toLowerCase()));
  // The CSV exports the kept list for the selected audience. Text search is
  // only a browsing aid; it must not change the count on the export link.
  const kept = scoped.filter((row) => row.status === "kept").length;

  function replace(updated: Prospect) {
    setRows((current) => current.map((row) => (row.id === updated.id ? updated : row)));
  }

  function showSavedAudience(saved: MappedSegment) {
    setSavedAudience(saved.name);
    setQuery("");
    setPriority("all");
    refreshPage();
  }

  if (!demand) {
    return (
      <div className="space-y-4">
        <BrandSectionHeader title="Your audiences" description="Discover who needs your product, or add a buyer group you already know." />
        {configuration}
        <AudienceAdder
          brandId={brandId}
          defaultOpen
          onSaved={showSavedAudience}
          onDraft={onDraft}
          draftJob={draftJob}
          busy={busy}
        />
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
            <div>
              <CardTitle className="text-base">Nobody has mapped this yet</CardTitle>
              <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{audience.note}</p>
            </div>
            <Button size="sm" onClick={() => onMap({ ...options, mode: "refresh" })} disabled={busy}>
              {busy ? "Working…" : "Find the audience"}
            </Button>
          </CardHeader>
          <CardContent className="max-w-2xl space-y-2 text-sm text-muted-foreground">
            <p>
              Find audiences whose needs match your product, including your core buyers and
              adjacent markets where public evidence supports the connection.
            </p>
            <p>
              Each candidate is checked against fetched pages and your product capabilities.
              Weak evidence remains an explicit hypothesis; no response rate is predicted.
            </p>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <BrandSectionHeader title="Your audiences" description={`${demand.segments.length} audiences mapped. Compare fit, review evidence and find prospects or reach channels.`} actions={<>
        <Button size="sm" variant="outline" onClick={() => onMap({ ...options, mode: "refresh" })} disabled={busy}>{busy && runningKind === "audience" ? "Working…" : "Rescan audiences"}</Button>
        <Button size="sm" variant="outline" onClick={() => onMap({ ...options, mode: "reassess" })} disabled={busy} title="Recheck the same audiences against current Knowledge with one model call. Keeps existing market evidence.">Recheck product fit</Button>
        <Button size="sm" onClick={() => onMap({ ...options, mode: "explore" })} disabled={busy}>Explore other audiences</Button>
      </>} />
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Audience workspace view">
        <Button variant={view === "audiences" ? "secondary" : "outline"} aria-pressed={view === "audiences"} onClick={() => setView("audiences")}><Users className="size-4" />Audiences · {demand.segments.length}</Button>
        <Button variant={view === "organisations" ? "secondary" : "outline"} aria-pressed={view === "organisations"} onClick={() => setView("organisations")}>Organisations · {rows.length}</Button>
      </div>
      <div hidden={view !== "audiences"} className="space-y-4">
      {configuration}
      <BrandDisclosure title="Audience analysis" description="Read the research summary, recommendations and coverage gaps.">
        <div className="space-y-4">
          <ExpandableText text={demand.summary} />
          {demand.reading && <ExpandableText text={demand.reading} className="text-muted-foreground" />}
          <p className="text-xs text-muted-foreground">Rescan replaces this list. Explore adds new audiences. {demand.validation_note}</p>
          {demand.searched.length > 0 && <BrandDisclosure title="Research queries"><p className="text-xs leading-relaxed text-muted-foreground">{demand.searched.join(" · ")}</p></BrandDisclosure>}
          {demand.note && <div className="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3"><p className="mb-2 text-xs font-medium text-amber-300">Coverage gaps</p><ExpandableText text={demand.note} className="text-amber-200/80" /></div>}
        </div>
      </BrandDisclosure>

      <AudienceAdder
        brandId={brandId}
        defaultOpen={false}
        onSaved={showSavedAudience}
        onDraft={onDraft}
        draftJob={draftJob}
        busy={busy}
      />

      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-3 surface rounded-2xl p-3">
          <div className="relative min-w-48 flex-1"><Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" /><Input aria-label="Search audiences" placeholder="Search audiences, needs or industries…" value={query} onChange={(event) => setQuery(event.target.value)} className="pl-9" /></div>
          <label className="flex items-center gap-2 text-xs text-muted-foreground"><SlidersHorizontal className="size-4" /><span className="sr-only">Audience priority</span><select value={priority} onChange={(event) => setPriority(event.target.value)} className="min-h-9 rounded-lg border border-input bg-background px-3 text-sm text-foreground"><option value="all">All priorities</option><option value="explore_first">Explore first</option><option value="review_first">Review counterevidence</option><option value="hypothesis">Assumption or early signal</option><option value="incompatible">Ruled out</option></select></label>
          <span role="status" className="text-xs text-muted-foreground">{segments.length} of {demand.segments.length}</span>
        </div>
        {segments.length === 0 && <div className="surface rounded-2xl p-8 text-center"><Users className="mx-auto mb-3 size-6 text-muted-foreground" /><p className="font-medium">No audiences match these filters</p><Button variant="outline" size="sm" className="mt-3" onClick={() => { setQuery(""); setPriority("all"); }}>Clear filters</Button></div>}
      </div>
      {selected && <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-violet-400/30 bg-violet-500/10 p-3 text-sm"><span>Organisations filtered by <strong>{selected}</strong></span><Button size="sm" variant="outline" onClick={() => setSelected(null)}>Clear selection</Button></div>}
      <div className="grid items-start gap-4 xl:grid-cols-2">
        {segments.map((segment) => (
          <SegmentCard
            key={segment.name}
            brandId={brandId}
            segment={segment}
            initiallyExpanded={(savedAudience ?? focusAudience) === segment.name}
            selected={selected === segment.name}
            prospects={bySegment.get(segment.name) ?? 0}
            research={researchByAudience.get(audienceKey(segment.name))}
            relevance={relevanceByAudience.get(audienceKey(segment.name))}
            onSelect={() =>
              { setSelected(segment.name); setOrganisationQuery(""); setView("organisations"); }
            }
            onProspect={() => setProspectAudience(segment)}
            onResearch={() => onResearch(segment.name)}
            onDossier={(rebuild, verifyProductGaps) => onDossier(segment.name, rebuild, verifyProductGaps)}
            onChanged={() => refreshPage()}
            busy={busy}
          />
        ))}
      </div>

      </div>
      <div hidden={view !== "organisations"} className="space-y-4">
      <div className="relative"><Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" /><Input aria-label="Search organisations" placeholder="Search organisations…" value={organisationQuery} onChange={(event) => setOrganisationQuery(event.target.value)} className="pl-9" /></div>
      {rows.length > 0 && (
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle className="text-base">
                {selected ? `Organisations for ${selected}` : "Every organisation found"}
              </CardTitle>
              <p className="mt-1 text-xs text-muted-foreground">
                Every address below was read off a page on that company&rsquo;s own site and
                checked against it. Nothing here was guessed from a domain name.
              </p>
            </div>
            <div className="flex items-center gap-2">
              {selected && (
                <Button size="sm" variant="ghost" onClick={() => setSelected(null)}>
                  Show all
                </Button>
              )}
              {/* An href rather than a fetch: the export is a file, and the
                  browser already knows how to save one. */}
              <a
                href={kept > 0 ? api.prospectsCsvUrl(brandId, selected ?? undefined) : undefined}
                aria-disabled={kept === 0}
                tabIndex={kept === 0 ? -1 : undefined}
                className={cn(
                  "rounded-md border border-border px-3 py-1.5 text-xs",
                  kept === 0 && "pointer-events-none opacity-40",
                )}
                title={
                  kept === 0
                    ? "Keep at least one organisation first — the file only carries the rows you reviewed"
                    : "Download all kept rows for this audience, including rows hidden by text search"
                }
              >
                Export kept list{kept > 0 ? ` · ${kept}` : ""}
              </a>
            </div>
          </CardHeader>
        </Card>
      )}

      {visible.length === 0 && <div className="surface rounded-2xl p-8 text-center"><p className="font-medium">{rows.length === 0 ? "No organisations found yet" : "No matching organisations"}</p><p className="mt-2 text-sm text-muted-foreground">{rows.length === 0 ? "Choose an audience, open Find prospects, then choose the company qualification workflow to find verified published contacts." : "Try another search or clear your audience selection."}</p><Button className="mt-4" variant="outline" size="sm" onClick={() => { setView("audiences"); setSelected(null); setOrganisationQuery(""); }}>Back to audiences</Button></div>}
      <div className="space-y-3">
        {visible.map((prospect) => (
          <ProspectCard
            key={prospect.id}
            brandId={brandId}
            prospect={prospect}
            onDecided={replace}
          />
        ))}
      </div>
      </div>
      {prospectAudience && <ProspectSearchDialog key={prospectAudience.name} brandId={brandId} segment={prospectAudience} scope={options} busy={busy} onClose={() => setProspectAudience(null)} onQualifyCompanies={() => onProspect(prospectAudience.name)} />}
    </div>
  );
}
