import { API_URL } from "@/lib/config";
import { problemText } from "@/lib/product-progress";
import type {
  LinkedInCriteriaRequest,
  LinkedInRun,
  LinkedInSearchRequest,
  LinkedInMessageRequest,
  Account,
  AuthConfig,
  AuthSession,
  ChangePasswordRequest,
  CompilationStatus,
  CompilationJob,
  CreditBalance,
  AudienceRead,
  AudienceResearch,
  MarketAudienceJobRequest,
  MarketRelevanceJobRequest,
  RelevanceStatus,
  Brand,
  BrandCreateRequest,
  BrandIdentity,
  BrandStyleUpdate,
  BrandKnowledge,
  BrandOverview,
  Campaign,
  CampaignBriefUpdate,
  CampaignCreateRequest,
  CampaignExecution,
  CampaignGenerationAdvice,
  CampaignPolicyUpdate,
  CampaignResult,
  CampaignSteering,
  EmailRevision,
  EmailRevisionHistory,
  SteeringCheck,
  ExecutionLog,
  ExecutionTimeline,
  GeneratedAsset,
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeDocumentDetail,
  KnowledgeSourceCreate,
  MappedSegment,
  MarketJob,
  MapOptions,
  MarketRead,
  ModelCatalog,
  ProofCandidate,
  ProofStatus,
  Prospect,
  ProspectSearchRequest,
  ProspectStatus,
  ProductCapabilityProfile,
  RadarEvent,
  Rival,
  RivalCreateRequest,
  RunForecast,
  RunningExecution,
  UserAudienceInput,
  UserSettings,
  UserSettingsUpdate,
} from "@/lib/types";
import type { EmailAnalysis, EmailAnalysisCapabilities, EmailAnalysisRequest } from "@/lib/email-analysis-types";
import type { ApiSchemas } from "@/lib/api-schema";

/** Where the bearer token comes from.
 *
 * The two callers answer this differently and cannot share an answer: a
 * browser reads a cookie the browser has, a server component reads the cookie
 * that arrived on the request it is rendering. Making it a parameter is what
 * keeps one definition of the sixty-odd calls below instead of two that drift.
 */
export interface AuthSource {
  /** Authorization header for a normal call, or {} when signed out. */
  header(): Promise<Record<string, string>>;
  refresh?(): Promise<boolean>;
}

/** The readable half of a FastAPI error.
 *
 * FastAPI puts the message a human should read in `detail`, and raising the
 * raw body instead surfaces `API error 422: {"detail":"GPT-5.6 Sol cannot run
 * ..."}` in a toast - the one sentence that would have helped, wrapped in
 * punctuation. Falls back to the body when it is not JSON, which is what a
 * proxy or a crash returns. */
async function errorMessage(response: Response): Promise<string> {
  const body = await response.text();
  try {
    const parsed = JSON.parse(body) as { detail?: unknown };
    if (typeof parsed.detail === "string" && parsed.detail) return problemText(parsed.detail);
    if (
      parsed.detail &&
      typeof parsed.detail === "object" &&
      "message" in parsed.detail &&
      typeof parsed.detail.message === "string"
    ) {
      return problemText(parsed.detail.message);
    }
  } catch {
    // Not JSON - fall through to the raw body below.
  }
  return `The request could not be completed (${response.status}). Please try again.`;
}

/** Thrown on a 401 so callers can tell "signed out" from "that failed".
 *
 * The distinction matters at exactly one place - the sign-in redirect - and
 * nowhere else, which is why it is a subclass rather than a second error
 * channel every call site has to handle. */
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

export class UnauthorizedError extends ApiError {
  constructor(message: string) {
    super(message, 401);
    this.name = "UnauthorizedError";
  }
}

/** Optional resources may be absent; outages and expired sessions must stay visible. */
export function nullIfMissing(error: unknown): null {
  if (error instanceof ApiError && error.status === 404) return null;
  throw error;
}

/** How long a GET answer is reused. Long enough to cover a layout and the
 * page inside it asking for the same thing one after the other; short enough
 * that nobody ever reads it as stale. */
const GET_REUSE_MS = 4000;

export function createApi(auth: AuthSource) {
  /**
   * GET answers from the last few seconds, and the ones still in flight.
   *
   * A brand's layout loads the brand, its knowledge base and its market for
   * the header and the tab counts; the tab inside it then loads the same three
   * again - 280KB, fetched twice, one round after the other, because the page
   * only mounts once the layout has its data. Sharing the answer halves that
   * page's load. Any write empties the cache, so nothing a mutation changed is
   * ever served from it, and `invalidate()` empties it for an explicit
   * refresh.
   */
  const recent = new Map<string, { at: number; answer: Promise<unknown> }>();

  function request<T>(path: string, init?: RequestInit, retry = true): Promise<T> {
    const method = (init?.method ?? "GET").toUpperCase();
    if (method !== "GET") {
      recent.clear();
      return send<T>(path, init, retry);
    }
    if (init?.credentials === "omit") return send<T>(path, init, retry);
    const hit = recent.get(path);
    if (hit && Date.now() - hit.at < GET_REUSE_MS) return hit.answer as Promise<T>;
    const answer = send<T>(path, init, retry);
    recent.set(path, { at: Date.now(), answer });
    // A failure is not an answer worth sharing: the next caller asks again.
    answer.catch(() => recent.delete(path));
    return answer;
  }

  async function send<T>(path: string, init?: RequestInit, retry = true): Promise<T> {
    const response = await fetch(`${API_URL}${path}`, {
      cache: "no-store",
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.credentials === "omit" ? {} : await auth.header()),
        ...init?.headers,
      },
    });

    if (response.status === 401) {
      if (retry && await auth.refresh?.()) return send<T>(path, init, false);
      throw new UnauthorizedError(await errorMessage(response));
    }
    if (!response.ok) {
      throw new ApiError(await errorMessage(response), response.status);
    }

    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  /** Multipart upload - the browser sets its own Content-Type boundary, so
   * this one does not spread the JSON headers over it. */
  async function upload<T>(path: string, body: FormData, retry = true): Promise<T> {
    recent.clear();
    const response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      body,
      cache: "no-store",
      headers: await auth.header(),
    });
    if (response.status === 401) {
      if (retry && await auth.refresh?.()) return upload<T>(path, body, false);
      throw new UnauthorizedError(await errorMessage(response));
    }
    if (!response.ok) {
      throw new ApiError(await errorMessage(response), response.status);
    }
    return (await response.json()) as T;
  }

  async function pages<T>(path: string): Promise<T[]> {
    const rows: T[] = [];
    const separator = path.includes("?") ? "&" : "?";
    for (let offset = 0; ; offset += 250) {
      const page = await request<T[]>(`${path}${separator}limit=250&offset=${offset}`);
      rows.push(...page);
      if (page.length < 250) return rows;
    }
  }

  async function file(path: string, retry = true): Promise<Blob> {
    const response = await fetch(`${API_URL}${path}`, { cache: "no-store", headers: await auth.header() });
    if (response.status === 401) {
      if (retry && await auth.refresh?.()) return file(path, false);
      throw new UnauthorizedError(await errorMessage(response));
    }
    if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
    return response.blob();
  }

  return {
    /** Forget every reused GET answer - for a Refresh button, which means
     * "ask the server", not "show me what you had". */
    invalidate: () => recent.clear(),

    reportOptions: (brandId: string, audience?: string) => request<ApiSchemas["ReportAvailability"]>(
      `/brands/${brandId}/reports/options${audience ? `?audience=${encodeURIComponent(audience)}` : ""}`),
    listReports: (brandId: string, offset = 0) => request<ApiSchemas["BrandReportRead"][]>(`/brands/${brandId}/reports?limit=25&offset=${offset}`),
    createReport: (brandId: string, options: ApiSchemas["ReportOptions"]) => request<ApiSchemas["BrandReportRead"]>(
      `/brands/${brandId}/reports`, { method: "POST", body: JSON.stringify(options) }),
    downloadReport: (brandId: string, reportId: string, format: "pdf" | "md") => file(
      `/brands/${brandId}/reports/${reportId}/download?format=${format}`),

    listRecentLinkedInRuns: () => request<LinkedInRun[]>("/linkedin/runs"),
    listLinkedInRuns: (brandId: string) => request<LinkedInRun[]>(`/market/${brandId}/linkedin/runs`),
    proposeLinkedInCriteria: (brandId: string, data: LinkedInCriteriaRequest) => request<LinkedInRun>(`/market/${brandId}/linkedin/criteria`, { method: "POST", body: JSON.stringify(data) }),
    searchLinkedIn: (brandId: string, data: LinkedInSearchRequest) => request<LinkedInRun>(`/market/${brandId}/linkedin/search`, { method: "POST", body: JSON.stringify(data) }),
    writeLinkedInMessage: (brandId: string, data: LinkedInMessageRequest) => request<LinkedInRun>(`/market/${brandId}/linkedin/messages`, { method: "POST", body: JSON.stringify(data) }),

    listKnowledgeJobs: () => request<CompilationJob[]>("/knowledge/jobs"),
    compileKnowledge: (brandId: string, model?: string) =>
      request<CompilationStatus>(`/brands/${brandId}/knowledge/compile`, {
        method: "POST", body: JSON.stringify({ model }),
      }),
    getKnowledgeCompilation: (brandId: string) =>
      request<CompilationStatus>(`/brands/${brandId}/knowledge/compile`),
    reviewDraft: (brandId: string, data: ApiSchemas["DraftReviewRequest"]) =>
      request<ApiSchemas["DraftReviewJobRead"]>(`/brands/${brandId}/draft-review`, {
        method: "POST", body: JSON.stringify(data),
      }),
    getDraftReview: (brandId: string, jobId: string) =>
      request<ApiSchemas["DraftReviewJobRead"]>(`/brands/${brandId}/draft-review/${jobId}`),
    getLatestDraftReview: (brandId: string) =>
      request<ApiSchemas["DraftReviewJobRead"] | null>(`/brands/${brandId}/draft-review`),
    listCampaigns: (includeArchived = false, page?: { limit?: number; offset?: number; brandId?: string }) => {
      if (!page) return pages<Campaign>(`/campaigns?include_archived=${includeArchived}`);
      const query = new URLSearchParams({ include_archived: String(includeArchived), limit: String(page.limit ?? 100), offset: String(page.offset ?? 0) });
      if (page.brandId) query.set("brand_id", page.brandId);
      return request<Campaign[]>(`/campaigns?${query}`);
    },
    /** Every live campaign for one brand, across pages - filtered by the API
     * rather than by fetching the whole account and discarding the rest. */
    listBrandCampaigns: (brandId: string) =>
      pages<Campaign>(`/campaigns?include_archived=false&brand_id=${encodeURIComponent(brandId)}`),
    getCampaign: (id: string) => request<Campaign>(`/campaigns/${id}`),
    createCampaign: (data: CampaignCreateRequest) =>
      request<Campaign>("/campaigns", { method: "POST", body: JSON.stringify(data) }),
    updateCampaignBrief: (id: string, data: CampaignBriefUpdate) =>
      request<Campaign>(`/campaigns/${id}/brief`, { method: "PUT", body: JSON.stringify(data) }),
    deleteCampaign: (id: string) => request<void>(`/campaigns/${id}`, { method: "DELETE" }),
    archiveCampaign: (id: string) =>
      request<Campaign>(`/campaigns/${id}/archive`, { method: "POST" }),
    unarchiveCampaign: (id: string) =>
      request<Campaign>(`/campaigns/${id}/unarchive`, { method: "POST" }),
    duplicateCampaign: (id: string) =>
      request<Campaign>(`/campaigns/${id}/duplicate`, { method: "POST" }),
    updateCampaignPolicy: (id: string, data: CampaignPolicyUpdate) =>
      request<Campaign>(`/campaigns/${id}/policy`, { method: "PUT", body: JSON.stringify(data) }),
    /** What running this campaign will cost, before it is run. Free and
     * instant - nothing behind this endpoint calls a model. */
    /** What the analyses offer to steer, and what the saved choices collide on. */
    getCampaignSteering: (id: string) => request<SteeringCheck>(`/campaigns/${id}/steering`),
    updateCampaignSteering: (id: string, data: CampaignSteering) =>
      request<SteeringCheck>(`/campaigns/${id}/steering`, { method: "PUT", body: JSON.stringify(data) }),
    getCampaignForecast: (id: string) => request<RunForecast>(`/campaigns/${id}/forecast`),
    getCampaignGenerationAdvice: (id: string) =>
      request<CampaignGenerationAdvice>(`/campaigns/${id}/generation-advice`),
    startCampaign: (id: string, generateAnyway = false, acquisitionArgumentId?: string) =>
      request<CampaignExecution>(`/campaigns/${id}/start`, {
        method: "POST",
        body: JSON.stringify({ generate_anyway: generateAnyway, acquisition_argument_id: acquisitionArgumentId }),
      }),
    restartCampaign: (id: string, generateAnyway = false, acquisitionArgumentId?: string) =>
      request<CampaignExecution>(`/campaigns/${id}/restart`, {
        method: "POST",
        body: JSON.stringify({ generate_anyway: generateAnyway, acquisition_argument_id: acquisitionArgumentId }),
      }),
    listCampaignExecutions: (id: string) =>
      request<CampaignExecution[]>(`/campaigns/${id}/executions`),

    resumeExecution: (executionId: string) =>
      request<CampaignExecution>(`/executions/${executionId}/resume`, { method: "POST" }),
    getExecutionResult: (executionId: string) =>
      request<CampaignResult>(`/executions/${executionId}/result`),
    getExecutionAssets: (executionId: string) =>
      request<GeneratedAsset[]>(`/executions/${executionId}/assets`),
    getBetaFeedback: (executionId: string) =>
      request<ApiSchemas["BetaFeedbackPrompt"] | null>(`/executions/${executionId}/beta-feedback`),
    submitBetaFeedback: (executionId: string, data: ApiSchemas["BetaFeedbackSubmit"]) =>
      request<ApiSchemas["BetaFeedbackRead"]>(`/executions/${executionId}/beta-feedback`, {
        method: "POST", body: JSON.stringify(data),
      }),
    recordBetaExport: (executionId: string, data: ApiSchemas["BetaExportCreate"]) =>
      request<void>(`/executions/${executionId}/beta-exports`, {
        method: "POST", body: JSON.stringify(data), keepalive: true,
      }),
    getClientReviewLink: (executionId: string, assetId: string) =>
      request<ApiSchemas["ClientReviewLink"] | null>(`/executions/${executionId}/assets/${assetId}/client-review`),
    createClientReviewLink: (executionId: string, assetId: string) =>
      request<ApiSchemas["ClientReviewLink"]>(`/executions/${executionId}/assets/${assetId}/client-review`, { method: "POST" }),
    revokeClientReviewLink: (executionId: string, assetId: string) =>
      request<void>(`/executions/${executionId}/assets/${assetId}/client-review`, { method: "DELETE" }),
    getSharedReview: (token: string) =>
      request<ApiSchemas["ClientReviewRead"]>("/client-review", {
        credentials: "omit", headers: { Authorization: `Bearer ${token}` },
      }, false),
    submitSharedReview: (token: string, data: ApiSchemas["ClientReviewSubmit"]) =>
      request<ApiSchemas["ClientReviewRead"]>("/client-review", {
        method: "POST", credentials: "omit", headers: { Authorization: `Bearer ${token}` },
        body: JSON.stringify(data),
      }, false),
    /** Every proposed edit of one email, with the original it started from. */
    getEmailRevisions: (executionId: string, assetId: string) =>
      request<EmailRevisionHistory>(`/executions/${executionId}/assets/${assetId}/revisions`),
    /** Ask for one change to a finished email. Bounded and asynchronous: poll
     * getEmailRevisions until the proposal leaves "running". */
    requestEmailRevision: (
      executionId: string,
      assetId: string,
      data: { instruction: string; base_revision_id?: string | null },
    ) =>
      request<EmailRevision>(`/executions/${executionId}/assets/${assetId}/revisions`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    acceptEmailRevision: (executionId: string, assetId: string, revisionId: string) =>
      request<EmailRevisionHistory>(
        `/executions/${executionId}/assets/${assetId}/revisions/${revisionId}/accept`,
        { method: "POST" },
      ),
    rejectEmailRevision: (executionId: string, assetId: string, revisionId: string) =>
      request<EmailRevisionHistory>(
        `/executions/${executionId}/assets/${assetId}/revisions/${revisionId}/reject`,
        { method: "POST" },
      ),
    restoreOriginalEmail: (executionId: string, assetId: string) =>
      request<EmailRevisionHistory>(
        `/executions/${executionId}/assets/${assetId}/restore-original`,
        { method: "POST" },
      ),
    cancelExecution: (executionId: string) =>
      request<{ status: string }>(`/executions/${executionId}/cancel`, { method: "POST" }),
    /** Everything broadcast for this run so far, replayed from the database -
     * what a page loads before opening the stream so a reload starts full
     * rather than blank. */
    getExecutionTimeline: (executionId: string) =>
      request<ExecutionTimeline>(`/executions/${executionId}/timeline`),
    /** One run's log lines, optionally narrowed to a single agent's lane.
     * DEBUG progress chatter is left out unless `includeDebug` asks for it. */
    getExecutionLogs: (
      executionId: string,
      options: { agentId?: string; includeDebug?: boolean } = {},
    ) => {
      const query = new URLSearchParams();
      if (options.agentId) query.set("agent_id", options.agentId);
      if (options.includeDebug) query.set("include_debug", "true");
      const suffix = query.size > 0 ? `?${query}` : "";
      return request<ExecutionLog[]>(`/executions/${executionId}/logs${suffix}`);
    },
    listRunningExecutions: () => request<RunningExecution[]>("/executions/running"),
    /** SSE URL for the live execution feed - opened directly as an EventSource
     * by the client component, not through the JSON `request()` helper.
     * `afterEventId` resumes where the timeline left off, so the handover from
     * HTTP to the stream neither skips events nor repeats them. */
    executionStreamUrl: (executionId: string, afterEventId?: number) => {
      // A plain URL on this origin: `EventSource` and a download link cannot
      // set an Authorization header, so these rely on the access token cookie,
      // which the API accepts for safe reads (app.auth.dependencies).
      const query = new URLSearchParams();
      if (afterEventId) query.set("after_event_id", String(afterEventId));
      const suffix = query.toString() ? `?${query}` : "";
      return `${API_URL}/executions/${executionId}/stream${suffix}`;
    },

    listKnowledgeDocuments: (scope: { campaignId?: string; brandId?: string } = {}, page?: { limit: number; offset: number }) => {
      const query = new URLSearchParams();
      if (scope.campaignId) query.set("campaign_id", scope.campaignId);
      if (scope.brandId) query.set("brand_id", scope.brandId);
      if (page) {
        query.set("limit", String(page.limit));
        query.set("offset", String(page.offset));
      }
      const suffix = query.size > 0 ? `?${query}` : "";
      return page ? request<KnowledgeDocument[]>(`/knowledge${suffix}`) : pages<KnowledgeDocument>(`/knowledge${suffix}`);
    },
    /** Everything compiled about one business, classified onto shelves and
     * ranked by what each fact is worth to a sale. 404s until the first
     * campaign run, which is when compilation happens. */
    getKnowledgeBase: (scope: { brandId?: string; campaignId?: string }) => {
      const query = new URLSearchParams();
      if (scope.brandId) query.set("brand_id", scope.brandId);
      if (scope.campaignId) query.set("campaign_id", scope.campaignId);
      return request<KnowledgeBase>(`/knowledge/base?${query}`);
    },
    addKnowledgeSource: (data: KnowledgeSourceCreate) =>
      request<KnowledgeDocumentDetail[]>("/knowledge", {
        method: "POST",
        body: JSON.stringify(data),
      }),
    uploadKnowledgeFile: (
      file: File,
      scope: { campaignId?: string; brandId?: string } = {},
      title?: string,
    ) => {
      const body = new FormData();
      body.append("file", file);
      if (scope.campaignId) body.append("campaign_id", scope.campaignId);
      if (scope.brandId) body.append("brand_id", scope.brandId);
      if (title) body.append("title", title);
      return upload<KnowledgeDocumentDetail[]>("/knowledge/upload", body);
    },
    deleteKnowledgeDocument: (id: string) => request<void>(`/knowledge/${id}`, { method: "DELETE" }),

    listBrands: () => request<Brand[]>("/brands"),
    listCampaignWorkspaces: () => request<Brand[]>("/brands?include_products=true"),
    /** Every brand with the state of its own workspace - sources, compiled
     * knowledge, competitors, waiting proof and unseen alerts - in one request
     * rather than three per brand. */
    listBrandOverviews: () => request<BrandOverview[]>("/brands/overview"),
    getBrand: (id: string) => request<Brand>(`/brands/${id}`),
    getCampaignPreferences: (id: string) => request<ApiSchemas["CampaignPreferences"]>(`/brands/${id}/campaign-preferences`),
    getProductSourceReview: (id: string) => request<ApiSchemas["ProductSourceReview"]>(`/brands/${id}/product-source-review`),
    refreshProductSource: (id: string) =>
      request<ApiSchemas["ProductSourceReview"]>(`/brands/${id}/product-source-review`, { method: "POST" }),
    saveCampaignPreferences: (id: string, data: ApiSchemas["CampaignPreferences"]) =>
      request<ApiSchemas["CampaignPreferences"]>(`/brands/${id}/campaign-preferences`, {
        method: "PUT", body: JSON.stringify(data),
      }),
    createBrand: (data: BrandCreateRequest) =>
      request<Brand>("/brands", { method: "POST", body: JSON.stringify(data) }),
    listProductOffers: (brandId: string) =>
      request<ApiSchemas["ProductOfferRead"][]>(`/brands/${brandId}/products`),
    createProductOffer: (brandId: string, data: ApiSchemas["ProductOfferCreate"]) =>
      request<ApiSchemas["ProductOfferRead"]>(`/brands/${brandId}/products`, {
        method: "POST", body: JSON.stringify(data),
      }),
    getBrandKnowledge: (id: string) => request<BrandKnowledge>(`/brands/${id}/knowledge`),
    /** How this brand's email looks once it is rendered. Every field optional —
     * a brand with none of it set still renders, with its name as a wordmark. */
    updateBrandStyle: (id: string, data: BrandStyleUpdate) =>
      request<Brand>(`/brands/${id}/style`, {
        method: "PATCH",
        body: JSON.stringify(data),
      }),
    /** The logo and colour the brand's home page declares. Saves nothing. */
    detectBrandStyle: (id: string) =>
      request<BrandIdentity>(`/brands/${id}/style/detect`, { method: "POST" }),

    /** Every model the picker can offer and every agent one can be pinned to.
     * Static for the lifetime of a build, so callers are free to fetch it once
     * and keep it. */
    getModelCatalog: () => request<ModelCatalog>("/models"),

    /** What the sign-in page needs before anybody has a token. */
    getAuthConfig: () => request<AuthConfig>("/auth/config"),
    getCurrentUser: () => request<Account>("/auth/me"),
    listSupportRequests: () => request<ApiSchemas["SupportRequestRead"][]>("/auth/support-requests"),
    submitSupportRequest: (data: ApiSchemas["SupportRequestCreate"]) =>
      request<ApiSchemas["SupportRequestRead"]>("/auth/support-requests", { method: "POST", body: JSON.stringify(data) }),
    getCredits: () => request<CreditBalance>("/credits"),
    createCreditCheckout: (packageId: string) => request<{ url: string }>("/credits/checkout", {
      method: "POST", body: JSON.stringify({ package: packageId }),
    }),
    listAuthSessions: () => request<AuthSession[]>("/auth/sessions"),
    changePassword: (data: ChangePasswordRequest) =>
      request<void>("/auth/password", { method: "POST", body: JSON.stringify(data) }),
    signOutEverywhere: () => request<void>("/auth/logout-all", { method: "POST" }),

    getSettings: () => request<UserSettings>("/settings"),
    updateSettings: (data: UserSettingsUpdate) =>
      request<UserSettings>("/settings", { method: "PATCH", body: JSON.stringify(data) }),

    listLogs: (limit = 200) => request<ExecutionLog[]>(`/logs?limit=${limit}`),

    // ------------------------------------------------------------------ market
    //
    // Everything here is scoped to a brand rather than to a campaign: a market
    // belongs to the business and outlives any one campaign, which is the same
    // reason compiled knowledge does.

    /** Everything the market page shows, in one request. */
    getMarket: (brandId: string) => request<MarketRead>(`/market/${brandId}`),
    addRival: (brandId: string, data: RivalCreateRequest) =>
      request<Rival>(`/market/${brandId}/rivals`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    /** Take a competitor out of the map without forgetting the decision -
     * deleting one only means the next scan proposes it again. */
    muteRival: (brandId: string, rivalId: string, muted: boolean) =>
      request<Rival>(`/market/${brandId}/rivals/${rivalId}`, {
        method: "PATCH",
        body: JSON.stringify({ muted }),
      }),
    deleteRival: (brandId: string, rivalId: string) =>
      request<void>(`/market/${brandId}/rivals/${rivalId}`, { method: "DELETE" }),

    /** Read the market. `discover` searches the web for competitors nobody has
     * named yet; off re-reads the existing list only, which is what a weekly
     * refresh wants. */
    startMarketScan: (brandId: string, discover = true, model?: string) =>
      request<MarketJob>(`/market/${brandId}/scan`, {
        method: "POST",
        body: JSON.stringify({ discover, model }),
      }),
    startProofHunt: (brandId: string) =>
      request<MarketJob>(`/market/${brandId}/proof/hunt`, { method: "POST" }),
    /** Where the running (or last finished) job for one brand got to. */
    getMarketJob: (brandId: string, kind?: "first_campaign") =>
      request<MarketJob | null>(`/market/${brandId}/job${kind ? `?kind=${kind}` : ""}`),
    prepareFirstCampaign: (brandId: string, data: ApiSchemas["FirstCampaignRequest"]) => request<MarketJob>(`/market/${brandId}/first-campaign`, {
      method: "POST",
      body: JSON.stringify(data),
    }),
    /** Every market job this server knows about, running ones first. Not
     * brand-scoped: the live board asks what is happening anywhere. */
    listMarketJobs: () => request<MarketJob[]>("/market/jobs"),

    listProof: (brandId: string, status?: ProofStatus) =>
      request<ProofCandidate[]>(
        `/market/${brandId}/proof${status ? `?status_filter=${status}` : ""}`,
      ),
    /** Approving a found proof is what turns it into a fact the copy may spend:
     * it enters the evidence ledger on the next run and the evidence gate
     * licenses the words in it. */
    decideProof: (brandId: string, proofId: string, approved: boolean) =>
      request<ProofCandidate>(`/market/${brandId}/proof/${proofId}`, {
        method: "POST",
        body: JSON.stringify({ approved }),
      }),

    // ---------------------------------------------------------------- demand
    //
    // Who would buy this, and which named organisations match. Brand-scoped
    // like the rest of the market, and for the same reason.

    /** The demand map and every organisation found for it, in one request.
     * `segment` narrows the prospect list without hiding the map - the map is
     * the context the numbers beside each name are read in. */
    getAudience: (brandId: string, segment?: string) =>
      request<AudienceRead>(
        `/market/${brandId}/audience${segment ? `?segment=${encodeURIComponent(segment)}` : ""}`,
      ),
    /** Describe a buyer yourself rather than searching for one. Spends nothing,
     * needs no compiled knowledge, and comes back with the same deterministic
     * admission receipt a mapped audience carries - which is the honest answer
     * to whether it can be researched yet. */
    addAudience: (brandId: string, audience: Partial<UserAudienceInput>) =>
      request<MappedSegment>(`/market/${brandId}/audience/segments`, {
        method: "POST",
        body: JSON.stringify(audience),
      }),
    draftAudience: (brandId: string, description: string) =>
      request<MarketJob>(`/market/${brandId}/audience/draft`, {
        method: "POST",
        body: JSON.stringify({ description }),
      }),
    /** Rewrite one audience you added. The name it is known by does not change:
     * research versions, prospects and campaigns all point at it by name. */
    updateAudience: (brandId: string, audience: Partial<UserAudienceInput>) =>
      request<MappedSegment>(`/market/${brandId}/audience/segments`, {
        method: "PATCH",
        body: JSON.stringify(audience),
      }),
    /** Take one audience you added off the map. Its research is left behind. */
    deleteAudience: (brandId: string, name: string) =>
      request<void>(
        `/market/${brandId}/audience/segments?name=${encodeURIComponent(name)}`,
        { method: "DELETE" },
      ),
    /** Work out who would actually buy this, including the buyers the company's
     * own website would never have named. */
    startAudienceMap: (brandId: string, options?: MapOptions) =>
      request<MarketJob>(`/market/${brandId}/audience/map`, {
        method: "POST",
        body: JSON.stringify(options ?? {}),
      }),
    /** Locate, process-fetch, synthesize and verify independent research for
     * one admitted mapped audience. Refreshes append a new persisted version. */
    startAudienceResearch: (brandId: string, segment: string, model?: string | null) =>
      request<MarketJob>(`/market/${brandId}/audience/research`, {
        method: "POST",
        body: JSON.stringify({ segment, model } satisfies MarketAudienceJobRequest),
      }),
    getAudienceResearch: (brandId: string, segment: string) =>
      request<AudienceResearch>(
        `/market/${brandId}/audience/research/latest?segment=${encodeURIComponent(segment)}`,
      ),
    getCapabilityProfile: (brandId: string) =>
      request<ProductCapabilityProfile>(`/market/${brandId}/capability-profile`),
    deriveCapabilityProfile: (brandId: string) =>
      request<ProductCapabilityProfile>(`/market/${brandId}/capability-profile/derive`, {
        method: "POST",
        body: JSON.stringify({}),
      }),
    saveCapabilityProfile: (
      brandId: string,
      data: Pick<ProductCapabilityProfile, "capabilities" | "constraints" | "claims">,
    ) =>
      request<ProductCapabilityProfile>(`/market/${brandId}/capability-profile`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    /** Build from the latest persisted knowledge, audience research and market scan.
     * An unchanged exact triple is reused without spending another call. */
    startRelevanceDossier: (brandId: string, segment: string, rebuild = false, model?: string | null, verifyProductGaps = false) =>
      request<MarketJob>(
        `/market/${brandId}/audience/relevance${rebuild ? "/rebuild" : ""}`,
        {
          method: "POST",
          body: JSON.stringify({ segment, model, ...(verifyProductGaps ? { verify_product_gaps: true } : {}) } satisfies MarketRelevanceJobRequest),
        },
      ),
    getRelevanceStatus: (brandId: string, segment: string) =>
      request<RelevanceStatus>(
        `/market/${brandId}/audience/relevance/status?segment=${encodeURIComponent(segment)}`,
      ),
    /** Name real organisations that match one mapped segment. Every contact it
     * produces was read off a page the server fetched and checked back against
     * it, so the list is short and it is real. */
    startProspectSearch: (brandId: string, data: ProspectSearchRequest) =>
      request<MarketJob>(`/market/${brandId}/audience/prospects`, {
        method: "POST",
        body: JSON.stringify(data),
      }),
    /** Keep or dismiss one organisation. A dismissal is remembered rather than
     * deleted, or the next search finds them again. */
    decideProspect: (brandId: string, prospectId: string, status: ProspectStatus) =>
      request<Prospect>(`/market/${brandId}/prospects/${prospectId}`, {
        method: "POST",
        body: JSON.stringify({ status }),
      }),
    /** The kept rows, as a file. A prospect list that cannot leave the product
     * is a demo - the people who use this already have somewhere they send mail
     * from. Kept rows only: a file that quietly included unreviewed ones would
     * defeat the review it came from. */
    prospectsCsvUrl: (brandId: string, segment?: string) => {
      // A plain link, so no header - the cookie, as for the stream URL above.
      const query = new URLSearchParams();
      if (segment) query.set("segment", segment);
      const suffix = query.toString() ? `?${query}` : "";
      return `${API_URL}/market/${brandId}/prospects.csv${suffix}`;
    },

    /** The whole analysis as one Markdown file: who to target first, what
     * buyers say with their sources, and the competitors read. A plain link
     * for the same reason as the CSV above. */
    marketReportUrl: (brandId: string) => `${API_URL}/market/${brandId}/report.md`,

    listRadar: (brandId: string, limit = 50) =>
      request<RadarEvent[]>(`/market/${brandId}/radar?limit=${limit}`),
    listEmailAnalyses: (brandId: string) => request<EmailAnalysis[]>(`/market/${brandId}/email-analyses`),
    getEmailAnalysisCapabilities: (brandId: string) => request<EmailAnalysisCapabilities>(`/market/${brandId}/email-analyses/capabilities`),
    getEmailAnalysis: (brandId: string, id: string) => request<EmailAnalysis>(`/market/${brandId}/email-analyses/${id}`),
    analyseEmail: (brandId: string, data: EmailAnalysisRequest) => request<EmailAnalysis>(`/market/${brandId}/email-analyses`, {
      method: "POST", body: JSON.stringify(data),
    }),
    markRadarSeen: (brandId: string) =>
      request<{ marked: number }>(`/market/${brandId}/radar/seen`, { method: "POST" }),
  };
}
