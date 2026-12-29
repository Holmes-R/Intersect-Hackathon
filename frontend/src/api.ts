import { remember, recall, forget } from "./snapshots";
import type {
  BootstrapResponse,
  CaptureSessionRequest,
  CaptureSessionResponse,
  CommitmentItem,
  ConversationAnalyzeResponse,
  ConversationConsentRequest,
  ConversationConsentResponse,
  ConversationDeleteResponse,
  ConversationFieldSuggestionItem,
  ConversationFollowUpRecommendationItem,
  ConversationFollowUpRecommendationReviewRequest,
  ConversationRecordingDetailResponse,
  ConversationSuggestionReviewRequest,
  ConversationTranscriptUpdateRequest,
  ConversationTranscriptUpdateResponse,
  ConversationTranscribeResponse,
  DataQualitySummary,
  EvidenceUploadResponse,
  FollowUpUpdateRequest,
  FollowUpsResponse,
  ManagerFilters,
  ManagerReviewResponse,
  ManagerReviewUpdateRequest,
  ManagerSummaryResponse,
  MyDayResponse,
  OtpActionResponse,
  OtpPrepareRequest,
  OtpVerifyRequest,
  OutletBriefResponse,
  QueueFilter,
  QueueResponse,
  RuleSettings,
  QrValidateRequest,
  QrValidateResponse,
  Scope,
  SimulatedInboxResponse,
  VisitCreateRequest,
  VisitCreateResponse,
  WorkflowContext,
  WorkflowVisitCreateRequest,
  WorkflowVisitResponse,
} from "./types";

export const SESSION_STORAGE_KEY = "visit-companion.demo-bdm.v1";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function readStoredBdmCode(): string | null {
  try {
    return window.localStorage.getItem(SESSION_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function storeBdmCode(code: string | null): void {
  try {
    if (code) {
      window.localStorage.setItem(SESSION_STORAGE_KEY, code);
    } else {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
    }
  } catch {
    // Storage can be unavailable in private modes; selection still works for this tab.
  }
}

function extractDetail(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            const msg = String((item as { msg: unknown }).msg);
            const loc = Array.isArray((item as { loc?: unknown }).loc)
              ? ((item as { loc: unknown[] }).loc.join("."))
              : "";
            return loc ? `${loc}: ${msg}` : msg;
          }
          return typeof item === "string" ? item : JSON.stringify(item);
        })
        .filter(Boolean);
      if (parts.length) return parts.join("; ");
    }
  }
  return fallback;
}

async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; bdmCode?: string | null; signal?: AbortSignal } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const bdmCode = options.bdmCode === undefined ? readStoredBdmCode() : options.bdmCode;
  if (bdmCode) headers["X-Demo-BDM"] = bdmCode;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  const route = path.split("/").slice(0, 2).join("/");
  const snapshot = !options.method && (path === "/bootstrap" ||
    (bdmCode && (path === "/my-day" || path === "/follow-ups" || /^\/outlets\/[^/]+$/.test(path))));
  const owner = bdmCode ?? "bootstrap";
  const fallback = async (error: ApiError): Promise<T> => {
    if (snapshot && retryable(error)) {
      const cached = await recall<T>(owner, path);
      if (cached) return cached;
      throw new ApiError(error.status, "Offline. Open this page online first to save a copy.");
    }
    throw error;
  };
  if (snapshot && !navigator.onLine) return fallback(new ApiError(0, "Offline"));
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: (snapshot || path === "/visits/workflow") && typeof AbortSignal.any === "function"
        ? AbortSignal.any([...(options.signal ? [options.signal] : []), AbortSignal.timeout(15000)])
        : options.signal,
    });
  } catch (error) {
    if ((error as { name?: string }).name === "AbortError") throw error;
    return fallback(new ApiError(0, "Could not reach the API. Check that the backend service is running."));
  }

  const contentType = response.headers.get("content-type") ?? "";
  let payload: unknown = null;
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  } else {
    payload = await response.text().catch(() => null);
  }

  if (!response.ok) {
    const error = new ApiError(response.status,
      extractDetail(payload, `Request failed (${response.status} ${response.statusText})`));
    if (snapshot && [401, 403, 404].includes(response.status)) await forget(owner, path);
    return fallback(error);
  }
  if ((snapshot || path === "/visits/workflow") && (!payload || typeof payload !== "object" ||
      (path === "/visits/workflow" && !(payload as WorkflowVisitResponse).visit?.id))) {
    return fallback(new ApiError(0, "Incomplete API response. Retry when connected."));
  }
  if (snapshot || (bdmCode && route === "/my-day")) await remember(owner, route === "/my-day" ? route : path, payload);
  return payload as T;
}

export function retryable(error: unknown) {
  return error instanceof ApiError && (error.status === 0 || error.status >= 500 || [408, 429].includes(error.status));
}

export const api = {
  bootstrap: (signal?: AbortSignal) => request<BootstrapResponse>("/bootstrap", { signal, bdmCode: null }),

  queue: (
    params: { scope?: Scope; filter?: QueueFilter; q?: string } = {},
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params.scope) search.set("scope", params.scope);
    if (params.filter && params.filter !== "all") search.set("filter", params.filter);
    if (params.q && params.q.trim()) search.set("q", params.q.trim());
    const suffix = search.toString() ? `?${search.toString()}` : "";
    return request<QueueResponse>(`/outlets${suffix}`, { signal });
  },

  outletBrief: (outletCode: string, signal?: AbortSignal) =>
    request<OutletBriefResponse>(`/outlets/${encodeURIComponent(outletCode)}`, { signal }),

  outletWorkflow: (outletCode: string, signal?: AbortSignal) =>
    request<WorkflowContext>(`/outlets/${encodeURIComponent(outletCode)}/workflow`, { signal }),

  validateQr: (payload: QrValidateRequest) =>
    request<QrValidateResponse>("/workflow/validate-qr", { method: "POST", body: payload }),

  myDay: (signal?: AbortSignal) => request<MyDayResponse>("/my-day", { signal }),

  updateMyDayRules: (settings: RuleSettings) =>
    request<MyDayResponse>("/my-day/rules", { method: "PUT", body: settings }),

  addToMyDayPlan: (outletCode: string) =>
    request<MyDayResponse>("/my-day/plan", { method: "POST", body: { outlet_code: outletCode } }),

  reorderMyDayPlan: (outletCodes: string[]) =>
    request<MyDayResponse>("/my-day/plan/order", {
      method: "PUT",
      body: { outlet_codes: outletCodes },
    }),

  removeFromMyDayPlan: (outletCode: string) =>
    request<MyDayResponse>(`/my-day/plan/${encodeURIComponent(outletCode)}`, { method: "DELETE" }),

  dismissMyDaySuggestion: (outletCode: string, note?: string) =>
    request<MyDayResponse>(
      `/my-day/suggestions/${encodeURIComponent(outletCode)}/dismiss`,
      { method: "POST", body: { note: note?.trim() || null } },
    ),

  restoreMyDaySuggestion: (outletCode: string) =>
    request<MyDayResponse>(
      `/my-day/suggestions/${encodeURIComponent(outletCode)}/dismiss`,
      { method: "DELETE" },
    ),

  followUps: (signal?: AbortSignal) => request<FollowUpsResponse>("/follow-ups", { signal }),

  createVisit: (payload: VisitCreateRequest) =>
    request<VisitCreateResponse>("/visits", { method: "POST", body: payload }),

  createWorkflowVisit: (payload: WorkflowVisitCreateRequest, bdmCode: string) =>
    request<WorkflowVisitResponse>("/visits/workflow", { method: "POST", body: payload, bdmCode }),

  visitDetail: (visitId: number, signal?: AbortSignal) =>
    request<WorkflowVisitResponse>(`/visits/${visitId}`, { signal }),

  updateFollowUp: (commitmentId: number, payload: FollowUpUpdateRequest) =>
    request<CommitmentItem>(`/follow-ups/${commitmentId}`, { method: "PATCH", body: payload }),

  dataQuality: (signal?: AbortSignal) => request<DataQualitySummary>("/data-quality", { signal, bdmCode: null }),

  managerSummary: (filters: ManagerFilters = {}, signal?: AbortSignal) => {
    const search = new URLSearchParams();
    if (filters.bdm_code) search.set("bdm_code", filters.bdm_code);
    if (filters.territory) search.set("territory", filters.territory);
    if (filters.outlet_code) search.set("outlet_code", filters.outlet_code);
    if (filters.date_from) search.set("date_from", filters.date_from);
    if (filters.date_to) search.set("date_to", filters.date_to);
    if (filters.outcome) search.set("outcome", filters.outcome);
    if (filters.acknowledgement_status) {
      search.set("acknowledgement_status", filters.acknowledgement_status);
    }
    if (filters.review_status) search.set("review_status", filters.review_status);
    const suffix = search.toString() ? `?${search.toString()}` : "";
    return request<ManagerSummaryResponse>(`/manager/summary${suffix}`, {
      signal,
      bdmCode: null,
    });
  },

  createCaptureSession: (payload: CaptureSessionRequest) =>
    request<CaptureSessionResponse>("/capture-sessions", {
      method: "POST",
      body: payload,
    }),

  uploadEvidence: async (formData: FormData): Promise<EvidenceUploadResponse> => {
    const headers: Record<string, string> = { Accept: "application/json" };
    const bdmCode = readStoredBdmCode();
    if (bdmCode) headers["X-Demo-BDM"] = bdmCode;
    let response: Response;
    try {
      response = await fetch("/api/evidence/upload", {
        method: "POST",
        headers,
        body: formData,
      });
    } catch {
      throw new ApiError(
        0,
        "Could not reach the API to upload this photo. The photo is still on this screen; retry when connected.",
      );
    }
    const contentType = response.headers.get("content-type") ?? "";
    let payload: unknown = null;
    if (contentType.includes("application/json")) {
      payload = await response.json().catch(() => null);
    }
    if (!response.ok) {
      throw new ApiError(
        response.status,
        extractDetail(payload, `Photo upload failed (${response.status} ${response.statusText})`),
      );
    }
    return payload as EvidenceUploadResponse;
  },

  evidenceImage: async (
    endpoint: string,
    options: { manager?: boolean; signal?: AbortSignal } = {},
  ): Promise<Blob> => {
    const headers: Record<string, string> = {};
    if (options.manager) {
      headers["X-Demo-Manager"] = "1";
    } else {
      const bdmCode = readStoredBdmCode();
      if (bdmCode) headers["X-Demo-BDM"] = bdmCode;
    }
    let response: Response;
    try {
      response = await fetch(endpoint, { headers, signal: options.signal });
    } catch (error) {
      if ((error as { name?: string }).name === "AbortError") throw error;
      throw new ApiError(0, "Could not load the evidence image from the API.");
    }
    if (!response.ok) {
      let detail = `Could not load evidence image (${response.status}).`;
      try {
        const body = await response.json();
        detail = extractDetail(body, detail);
      } catch {
        // Keep default detail.
      }
      throw new ApiError(response.status, detail);
    }
    return response.blob();
  },

  prepareOtp: (payload: OtpPrepareRequest) =>
    request<OtpActionResponse>("/visits/acknowledgement/otp", {
      method: "POST",
      body: payload,
    }),

  verifyOtp: (payload: OtpVerifyRequest) =>
    request<OtpActionResponse>("/visits/acknowledgement/verify", {
      method: "POST",
      body: payload,
    }),

  simulatedInbox: (signal?: AbortSignal) =>
    request<SimulatedInboxResponse>("/simulated-shopkeeper/inbox", {
      signal,
      bdmCode: null,
    }),

  reviewManagerVisit: (visitId: number, payload: ManagerReviewUpdateRequest) =>
    request<ManagerReviewResponse>(`/manager/visits/${visitId}/review`, {
      method: "PATCH",
      body: payload,
      bdmCode: null,
    }),

  createConversationConsent: (payload: ConversationConsentRequest) =>
    request<ConversationConsentResponse>("/conversations/consent", {
      method: "POST",
      body: payload,
    }),

  uploadConversationRecording: async (
    formData: FormData,
  ): Promise<ConversationRecordingDetailResponse> => {
    const headers: Record<string, string> = { Accept: "application/json" };
    const bdmCode = readStoredBdmCode();
    if (bdmCode) headers["X-Demo-BDM"] = bdmCode;
    let response: Response;
    try {
      response = await fetch("/api/conversations/recordings", {
        method: "POST",
        headers,
        body: formData,
      });
    } catch {
      throw new ApiError(
        0,
        "Could not reach the API to upload this recording. The recording is still on this device; retry when connected.",
      );
    }
    const contentType = response.headers.get("content-type") ?? "";
    let payload: unknown = null;
    if (contentType.includes("application/json")) {
      payload = await response.json().catch(() => null);
    }
    if (!response.ok) {
      throw new ApiError(
        response.status,
        extractDetail(payload, `Recording upload failed (${response.status} ${response.statusText})`),
      );
    }
    return payload as ConversationRecordingDetailResponse;
  },

  conversationDetail: (recordingId: number, signal?: AbortSignal) =>
    request<ConversationRecordingDetailResponse>(`/conversations/recordings/${recordingId}`, {
      signal,
    }),

  transcribeConversation: (recordingId: number, force = false) =>
    request<ConversationTranscribeResponse>(
      `/conversations/recordings/${recordingId}/transcribe${force ? "?force=true" : ""}`,
      { method: "POST" },
    ),

  updateConversationTranscript: (
    recordingId: number,
    payload: ConversationTranscriptUpdateRequest,
  ) =>
    request<ConversationTranscriptUpdateResponse>(
      `/conversations/recordings/${recordingId}/transcript`,
      { method: "PATCH", body: payload },
    ),

  analyzeConversation: (recordingId: number) =>
    request<ConversationAnalyzeResponse>(`/conversations/recordings/${recordingId}/analyze`, {
      method: "POST",
    }),

  reviewConversationSuggestion: (
    suggestionId: number,
    payload: ConversationSuggestionReviewRequest,
  ) =>
    request<ConversationFieldSuggestionItem>(`/conversations/suggestions/${suggestionId}`, {
      method: "PATCH",
      body: payload,
    }),

  reviewConversationRecommendation: (
    recommendationId: number,
    payload: ConversationFollowUpRecommendationReviewRequest,
  ) =>
    request<ConversationFollowUpRecommendationItem>(
      `/conversations/follow-up-recommendations/${recommendationId}`,
      { method: "PATCH", body: payload },
    ),

  deleteConversationRecording: (recordingId: number) =>
    request<ConversationDeleteResponse>(`/conversations/recordings/${recordingId}`, {
      method: "DELETE",
    }),

  conversationAudio: async (
    endpoint: string,
    options: { manager?: boolean; signal?: AbortSignal } = {},
  ): Promise<Blob> => {
    const headers: Record<string, string> = {};
    if (options.manager) {
      headers["X-Demo-Manager"] = "1";
    } else {
      const bdmCode = readStoredBdmCode();
      if (bdmCode) headers["X-Demo-BDM"] = bdmCode;
    }
    let response: Response;
    try {
      response = await fetch(endpoint, { headers, signal: options.signal });
    } catch (error) {
      if ((error as { name?: string }).name === "AbortError") throw error;
      throw new ApiError(0, "Could not load the conversation recording from the API.");
    }
    if (!response.ok) {
      let detail = `Could not load conversation recording (${response.status}).`;
      try {
        const body = await response.json();
        detail = extractDetail(body, detail);
      } catch {
        // Keep default detail.
      }
      throw new ApiError(response.status, detail);
    }
    return response.blob();
  },
};
