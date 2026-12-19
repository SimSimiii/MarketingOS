"""Request and response shapes for the back-office API."""

from __future__ import annotations

from uuid import UUID

from app.models.enums import AdminRole, UserPlan
from app.schemas.beta_feedback import BetaFeedbackRead
from app.schemas.support import SupportRequestRead, SupportStatus
from app.schemas.types import UtcDatetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

MIN_ADMIN_PASSWORD_LENGTH = 12


class SupportInboxItem(SupportRequestRead):
    user_id: UUID
    email: str
    name: str | None


class SupportInboxPage(BaseModel):
    items: list[SupportInboxItem]
    total: int


class SupportStatusUpdate(BaseModel):
    status: SupportStatus


class _PasswordRules:
    @field_validator("password", check_fields=False)
    @classmethod
    def _long_enough(cls, value: str) -> str:
        if len(value) < MIN_ADMIN_PASSWORD_LENGTH:
            raise ValueError(
                f"Password must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters."
            )
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=4096)


class AdminRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str | None
    role: AdminRole
    is_active: bool
    last_login_at: UtcDatetime | None
    created_at: UtcDatetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    admin: AdminRead


class AdminCreateRequest(_PasswordRules, BaseModel):
    email: EmailStr
    password: str
    full_name: str | None = Field(default=None, max_length=120)
    role: AdminRole = AdminRole.SUPPORT


class AdminUpdateRequest(BaseModel):
    full_name: str | None = None
    role: AdminRole | None = None
    is_active: bool | None = None


class AdminPasswordRequest(_PasswordRules, BaseModel):
    password: str


# ── Customers ────────────────────────────────────────────────────────────────


class UserSummary(BaseModel):
    """One row of the users table. Counts included, because a list of accounts
    with no sign of what is in them is a list of email addresses."""

    id: UUID
    email: str
    full_name: str | None
    company_name: str | None
    plan: UserPlan
    status: str
    monthly_run_quota: int
    runs_used: int
    brands: int
    campaigns: int
    runs: int
    created_at: UtcDatetime
    last_login_at: UtcDatetime | None
    beta_expires_at: UtcDatetime | None = None
    beta_accepted_at: UtcDatetime | None = None


class UserListResponse(BaseModel):
    items: list[UserSummary]
    total: int
    limit: int
    offset: int


class UserDetail(UserSummary):
    suspended_reason: str | None
    active_sessions: int
    #: Tokens and estimated spend across every run this account has made.
    #: The number that decides whether a plan is priced right.
    total_input_tokens: int
    total_output_tokens: int
    estimated_cost_usd: float
    last_run_at: UtcDatetime | None
    beta_feedback: BetaFeedbackRead | None = None


class TesterAccountCreate(BaseModel):
    """A platform account made by an operator, for somebody who will test.

    Leave `password` out and one is generated and shown once, in the response -
    the operator hands it over, the tester changes it from their settings.
    """

    email: EmailStr
    full_name: str | None = Field(default=None, max_length=120)
    company_name: str | None = Field(default=None, max_length=120)
    plan: UserPlan = UserPlan.FREE
    #: Runs per period. 0 is unlimited, matching the platform's convention.
    monthly_run_quota: int = Field(default=0, ge=0)
    password: str | None = Field(default=None, min_length=10, max_length=200)


class TesterAccountCreated(BaseModel):
    user: UserDetail
    #: Only when the console generated it. Never stored, never logged, never
    #: returned again.
    generated_password: str | None = None


class BetaInvitationCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    company_name: str | None = Field(default=None, max_length=120)
    job_limit: int = Field(default=8, ge=1, le=10000)
    expires_in_days: int = Field(default=14, ge=1, le=365)

    @field_validator("full_name", mode="before")
    @classmethod
    def named(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class BetaInvitationCreated(BaseModel):
    user: UserDetail
    invitation_path: str
    invitation_url: str | None = None


class BetaAccessExtend(BaseModel):
    expires_in_days: int = Field(ge=1, le=365)


class PlanChangeRequest(BaseModel):
    plan: UserPlan
    #: Runs per period the new plan grants. Left out means "leave the quota
    #: alone", which is what makes moving somebody to a plan without resetting
    #: a manual grant possible.
    monthly_run_quota: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=500)


class QuotaRequest(BaseModel):
    """Set the quota, or hand back some of the period.

    `monthly_run_quota` sets the ceiling; `runs_used` sets the counter, which
    is how support gives a tester their runs back after a failed batch.
    """

    monthly_run_quota: int | None = Field(default=None, ge=0)
    runs_used: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=500)


class SuspendRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    admin_email: str | None
    action: str
    target_type: str | None
    target_id: str | None
    detail: dict | None
    ip_address: str | None
    created_at: UtcDatetime


class OverviewResponse(BaseModel):
    """What the back-office shows first."""

    users_total: int
    users_active: int
    users_suspended: int
    users_by_plan: dict[str, int]
    signups_last_7_days: int
    signups_last_30_days: int
    brands_total: int
    campaigns_total: int
    runs_total: int
    runs_last_7_days: int
    runs_failed_last_7_days: int
    tokens_total: int
    model_spend_usd: float
    #: Monthly recurring revenue implied by today's plan mix and the price map
    #: in ADMIN_PLAN_PRICES. An estimate, and labelled one in the UI: nothing
    #: here has been through a payment processor yet.
    estimated_mrr_usd: float


class TimeseriesPoint(BaseModel):
    day: str
    value: float


class TimeseriesResponse(BaseModel):
    metric: str
    days: int
    series: list[TimeseriesPoint]


class BetaTesterProgress(BaseModel):
    user_id: UUID
    name: str | None
    email: str
    access: str
    invited_at: UtcDatetime
    accepted_at: UtcDatetime | None
    expires_at: UtcDatetime
    last_activity_at: UtcDatetime
    brand_created_at: UtcDatetime | None
    preparation_started_at: UtcDatetime | None
    preparation_finished_at: UtcDatetime | None
    preparation_state: str
    preparation_active_steps: list[str] = Field(default_factory=list)
    first_email_at: UtcDatetime | None
    first_email_state: str
    downloads: int
    copies: int
    first_export_at: UtcDatetime | None
    draft_exports: int = 0
    unknown_exports: int = 0
    first_ready_export_at: UtcDatetime | None = None
    feedback: BetaFeedbackRead | None
    second_campaign_at: UtcDatetime | None
    second_campaign_state: str
    activation_seconds: int | None
    first_email_seconds: int | None
    preparation_to_email_seconds: int | None
    generation_seconds: int | None
    jobs_used: int
    job_limit: int
    recorded_tokens: int
    estimated_model_cost_usd: float | None
    missing_cost_receipts: int


class BetaTrackingRead(BaseModel):
    updated_at: UtcDatetime
    testers: list[BetaTesterProgress]
