from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_serializer,
    model_validator,
)

from app.api.public_output import public_output
from app.core.config import get_settings
from app.market.audience_research import AudienceProblem
from app.market.qualification import CompanyQualification
from app.market.relevance import CampaignReadiness, CampaignRecommendation
from app.marketing.acquisition import AcquisitionChoice, ArgumentProof
from app.marketing.contract import DeliverableKind, parse_contract
from app.marketing.grounding import absolute_destination
from app.marketing.intent import CampaignIntent, infer_intent
from app.marketing.policy import PolicyPreset, StrategyMode
from app.marketing.render_html import EmailTier, resolve_tier
from app.marketing.steering import CampaignSteering
from app.models.campaign_execution import DeliveryStatus
from app.models.enums import AssetType, CampaignStatus, ExecutionStatus
from app.schemas.linkedin import LinkedInChannel
from app.schemas.types import UtcDatetime


def validate_acquisition_brief(intent: CampaignIntent | None, request: str, cta_url: str | None) -> None:
    if intent is None or not intent.guided_acquisition:
        return
    contract = parse_contract(request)
    if contract.kind is not DeliverableKind.SINGLE_EMAIL or contract.count != 1:
        raise ValueError("Guided acquisition produces one email.")
    if cta_url and (len(cta_url) > 2048 or absolute_destination(cta_url, "") != cta_url):
        raise ValueError("Enter a complete HTTP or HTTPS link for the email.")


class CampaignCreateRequest(BaseModel):
    """What the user fills in: their ask, in their own words, plus context."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    request: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
        min_length=10,
        max_length=100_000,
        description="What you want, in your own words - e.g. 'write me 3 emails "
        "that convince people to buy my product'",
    )
    product_description: str = ""
    product_url: str | None = None
    target_market: str | None = None
    goals: str | None = None
    intent: CampaignIntent | None = None
    #: Who the emails are from - a person and their job. Optional, and the
    #: cheapest conversion in the form: without it every email is signed by a
    #: team, which reads as a broadcast because it is one.
    sender_name: str | None = None
    sender_role: str | None = None
    #: The business this campaign is for. Attaching it means the knowledge
    #: compiled for an earlier campaign is reused instead of recompiled.
    brand_id: UUID | None = None
    #: The name of a segment from this brand's audience map, if the user
    #: picked one. Optional, and the single field on this form that changes
    #: who the emails are written to: with it set the run plans against the
    #: buyer the market suggested rather than the one the company's own site
    #: describes. A name rather than an id - see app.models.campaign.
    audience_segment: str | None = None
    #: Optional named company from the qualified prospect list. Without it
    #: the campaign remains audience-level.
    prospect_id: UUID | None = None
    #: Where the call to action points, if the user knows. Falls back to the
    #: brand's website; without either, the CTA renders as a marked slot.
    cta_url: str | None = None
    #: How designed the finished email should look - see
    #: app.marketing.render_html. `plain` is typography only and is the right
    #: answer for cold outreach; `branded` adds the logo, the brand colour, a
    #: real button and a footer, and is the right answer for the mail a reader
    #: expects to come from a company. None takes the system default (plain).
    #:
    #: Stored inside `policy` rather than as its own column because that is
    #: where the orchestrator already reads it from, and because it is a
    #: property of how this campaign is run rather than of what it says.
    email_tier: EmailTier | None = None
    #: One of "fast" / "balanced" (default) / "maximum" - see app.marketing.policy.
    policy_preset: PolicyPreset | None = None
    strategy_mode: StrategyMode | None = None
    #: Per-role model overrides, e.g. {"email_writer": "opus"} or {"*": "haiku"}.
    model_overrides: dict[str, str] | None = None
    #: Re-read and recompile the brand's knowledge even if nothing has
    #: changed since the last compile. None defers to the pipeline's own
    #: default (reuse) - see ExecutionPolicy.force_recompile.
    force_recompile: bool | None = None
    #: Set to deliver one LinkedIn message instead of email. Everything above
    #: still applies - the brand, the audience, the sender, the preset - and
    #: the run plans with the same Strategist before writing. None is email.
    channel: LinkedInChannel | None = None
    #: Optional content choices - see app.marketing.steering. Never required:
    #: a campaign created without it runs exactly as it always did.
    steering: CampaignSteering | None = None

    @model_validator(mode="after")
    def _validate_acquisition(self) -> "CampaignCreateRequest":
        validate_acquisition_brief(self.intent, self.request, self.cta_url)
        if self.intent and self.intent.guided_acquisition and self.channel is not None:
            raise ValueError("Guided acquisition is an email campaign.")
        return self


class CampaignBriefUpdate(BaseModel):
    """Replace a draft brief while keeping brand, channel and execution policy."""

    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    request: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=100_000)]
    product_description: str = Field(default="", max_length=100_000)
    product_url: str | None = Field(default=None, max_length=2048)
    target_market: str | None = Field(default=None, max_length=20_000)
    goals: str | None = Field(default=None, max_length=20_000)
    intent: CampaignIntent | None = None
    sender_name: str | None = Field(default=None, max_length=256)
    sender_role: str | None = Field(default=None, max_length=256)
    cta_url: str | None = Field(default=None, max_length=2048)

    @model_validator(mode="after")
    def _validate_acquisition(self) -> "CampaignBriefUpdate":
        validate_acquisition_brief(self.intent, self.request, self.cta_url)
        return self


class CampaignRead(BaseModel):
    # validate_assignment so the last-run fields, which the list route fills
    # in after construction, still get the UtcDatetime treatment - a plain
    # attribute assignment skips validators otherwise.
    model_config = ConfigDict(from_attributes=True, validate_assignment=True)

    id: UUID
    name: str
    request: str
    product_description: str
    product_url: str | None
    target_market: str | None
    goals: str | None
    intent: CampaignIntent | None = None
    sender_name: str | None = None
    sender_role: str | None = None
    brand_id: UUID | None = None
    audience_segment: str | None = None
    prospect_id: UUID | None = None
    cta_url: str | None = None
    #: The LinkedIn channel this campaign delivers for, or None for email.
    channel: LinkedInChannel | None = None
    steering: CampaignSteering | None = None
    status: CampaignStatus
    archived_at: UtcDatetime | None
    policy: dict | None
    model_overrides: dict[str, str] | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    #: Status of this campaign's most recent run, so the list can show
    #: progress without a request per row. None = never run.
    last_run_status: ExecutionStatus | None = None
    last_run_at: UtcDatetime | None = None
    #: A finished process may retain usable drafts but need editorial review.
    last_run_needs_review: bool = False
    last_run_delivered_emails: int = 0

    @field_serializer("model_overrides")
    def hide_model_overrides(self, value: dict[str, str] | None) -> dict[str, str] | None:
        return None if get_settings().credit_billing_enabled else value

    @field_serializer("policy")
    def hide_policy_details(self, value: dict | None) -> dict | None:
        return public_output(value)

    @computed_field
    @property
    def email_tier(self) -> EmailTier:
        """What the emails will render as: the stored choice, or the default
        `resolve_tier` picks when there is none. Sent so the console shows the
        look a reader will get rather than re-deriving the rule itself."""
        return resolve_tier(
            (self.policy or {}).get("email_tier"),
            has_brand=self.brand_id is not None,
            relationship=(self.intent or infer_intent(self.request)).reader_relationship,
        )


class CampaignPolicyUpdate(BaseModel):
    preset: PolicyPreset | None = None
    #: How designed the finished emails look. Here as well as on creation
    #: because it is the one presentation decision a user changes their mind
    #: about after seeing a run - and re-running is cheap where re-creating
    #: the campaign is not. None leaves what is stored alone.
    email_tier: EmailTier | None = None
    #: Partial ExecutionPolicy field overrides layered on top of `preset`.
    overrides: dict | None = None
    #: Per-agent model choice, `{role_id: model}` - the "custom models" panel.
    #: Orthogonal to `preset`, which decides the *shape* of a run (how many
    #: drafts, which judges, what budget) and not only which models run it. An
    #: override replaces whatever the preset resolved for that agent; `{}`
    #: clears every pin and hands the choice back to the preset.
    #:
    #: `None` means "leave what is stored alone", so a caller changing only the
    #: preset does not silently wipe a picker the user filled in.
    model_overrides: dict[str, str] | None = None


class CampaignStartRequest(BaseModel):
    generate_anyway: bool = False
    acquisition_argument_id: str | None = Field(default=None, min_length=1, max_length=64)


class CampaignGenerationAdvice(BaseModel):
    campaign_id: UUID
    readiness: CampaignReadiness
    recommendation: CampaignRecommendation | None = None
    dossier_status: str = "missing"
    selected_company_name: str = ""
    selected_company_qualification: CompanyQualification | None = None
    reasons: list[str] = Field(default_factory=list)
    override_required: bool = False
    can_generate: bool = True
    user_message: str = ""
    acquisition_choices: list[AcquisitionChoice] = Field(default_factory=list)


class GeneratedAssetRead(BaseModel):
    """A deliverable, ready to copy and paste."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    asset_type: AssetType
    title: str
    content: str
    #: The same deliverable rendered as HTML. Null for anything that is not an
    #: email, and for emails written before rendering existed.
    content_html: str | None = None
    position: int
    asset_metadata: dict | None
    created_at: UtcDatetime

    @field_serializer("asset_metadata")
    def serialize_asset_metadata(self, metadata: dict | None) -> dict | None:
        # Older exports flagged all linkless own-offer actions as missing URLs.
        if metadata and metadata.get("acquisition_link_missing") is True:
            brief = metadata.get("selected_brief")
            if isinstance(brief, dict) and brief.get("destination_kind") in {"reply", "offline"}:
                return {**metadata, "acquisition_link_missing": False}
        return metadata


class EmailRevisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    #: The proposal being adjusted further, or None to adjust the original.
    base_revision_id: UUID | None = None


class EmailRevisionRead(BaseModel):
    """One proposal and the checks run on its own text."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    asset_id: UUID
    base_revision_id: UUID | None = None
    instruction: str
    state: str
    email: dict | None = None
    content: str
    content_html: str | None = None
    checks: dict | None = None
    attempts: int
    error: str
    created_at: UtcDatetime
    completed_at: UtcDatetime | None = None
    decided_at: UtcDatetime | None = None


class EmailRevisionHistory(BaseModel):
    asset: GeneratedAssetRead
    original_title: str
    original_content: str
    selected_revision_id: UUID | None = None
    revisions: list[EmailRevisionRead]
    max_revisions: int
    #: False in credit billing mode; the page then explains rather than offers.
    available: bool
    reason: str = ""


class AgentExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_id: str
    agent_name: str
    sequence_order: int
    status: ExecutionStatus
    input_data: dict | None
    output_data: dict | None
    error_message: str | None
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    model: str | None
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float = 0.0
    duration_ms: float
    attempt: int

    @field_serializer("model")
    def hide_model(self, value: str | None) -> str | None:
        return None if get_settings().credit_billing_enabled else value

    @field_serializer("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    def hide_tokens(self, value: int) -> int:
        return 0 if get_settings().credit_billing_enabled else value

    @field_serializer("cost_usd")
    def hide_cost(self, value: float) -> float:
        return 0.0 if get_settings().credit_billing_enabled else value

    @field_serializer("input_data", "output_data")
    def hide_payload_details(self, value: dict | None) -> dict | None:
        return public_output(value)


class RunForecast(BaseModel):
    """What running this campaign will cost, before anything is spent.

    The call count is arithmetic: no model call in this system decides what
    happens next, so the shape of a run follows from the policy and from the
    number of emails parsed out of the request. The money is not arithmetic
    and is not guessed - it is what the user's own past runs on this preset
    actually cost, and it is absent until there are some.
    """

    preset: str
    emails: int
    #: What is being counted, singular: "email" or "LinkedIn message". The
    #: forecast used to be able to assume, and a channel is exactly the sort
    #: of thing that quietly makes a number mean something else.
    deliverable: str = "email"
    #: False when the user did not name a number, so `emails` is the working
    #: assumption rather than a promise and the estimate moves with it.
    count_is_explicit: bool

    #: Model calls: the run where every email lands first time, and the run
    #: that buys every rewrite and rework it is allowed.
    low: int
    high: int
    #: The share of the above that is reading this business's material.
    compile_low: int
    compile_high: int
    #: True when nothing the user attached has changed since the last compile,
    #: so this run reads none of it again. The largest saving in the system
    #: and the one nobody knows about.
    knowledge_reused: bool

    #: Finished runs on this preset that actually delivered, and what one
    #: delivered email cost on the middle one of them.
    #:
    #: Per email rather than per run, because past runs were different lengths.
    #: The median rather than the range, for the same reason the reader panel
    #: reports one: a run that died two calls in and a run that bought every
    #: rewrite it was allowed are both real and neither is what to plan
    #: around. Zero runs means no figure is offered, not a figure of zero.
    observed_runs: int = 0
    observed_cost_per_email: float = 0.0

    @field_serializer("observed_runs")
    def hide_internal_history(self, value: int) -> int:
        # A redacted cost of zero must not be displayed as a free run.
        return 0 if get_settings().credit_billing_enabled else value

    @field_serializer("observed_cost_per_email")
    def hide_internal_cost(self, value: float) -> float:
        return 0.0 if get_settings().credit_billing_enabled else value


class CampaignExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    campaign_id: UUID
    status: ExecutionStatus
    needs_review: bool = False
    delivery_status: DeliveryStatus | None = None
    quota_resume_message: str | None = None
    quota_resume_role: str | None = None
    resume_message: str | None = None
    resume_role: str | None = None
    outcome_status: str = "pending"
    review_reasons: list[str] = Field(default_factory=list)
    error_message: str | None
    started_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    created_at: UtcDatetime
    total_input_tokens: int
    total_output_tokens: int
    #: The cached share of the input above. Defaulted rather than required so
    #: runs recorded before the column existed still deserialize.
    total_cache_read_tokens: int = 0
    estimated_cost_usd: float
    recommendation_snapshot: dict | None = None
    generated_despite_recommendation: bool = False

    @field_serializer("total_input_tokens", "total_output_tokens", "total_cache_read_tokens")
    def hide_tokens(self, value: int) -> int:
        return 0 if get_settings().credit_billing_enabled else value

    @field_serializer("estimated_cost_usd")
    def hide_internal_cost(self, value: float) -> float:
        return 0.0 if get_settings().credit_billing_enabled else value


class RunningExecutionRead(CampaignExecutionRead):
    """A run in flight, named. The live dashboard lists these, so it carries
    the campaign's name and request rather than making the client resolve
    every campaign id itself."""

    campaign_name: str
    campaign_request: str


class CampaignExecutionDetail(CampaignExecutionRead):
    agent_executions: list[AgentExecutionRead] = []
    assets: list[GeneratedAssetRead] = []


class CampaignCommercialSources(BaseModel):
    product: dict[str, ArgumentProof] = Field(default_factory=dict)
    audience: dict[str, str] = Field(default_factory=dict)
    audience_problems: list[AudienceProblem] = Field(default_factory=list)


class CampaignResultRead(CampaignExecutionDetail):
    result: dict | None = None
    commercial_sources: CampaignCommercialSources = Field(default_factory=CampaignCommercialSources)
    saved_finalization_available: bool = False

    @field_serializer("result")
    def hide_result_details(self, value: dict | None) -> dict | None:
        return public_output(value)
