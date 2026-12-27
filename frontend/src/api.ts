import type {
  BootstrapResponse,
  CommitmentItem,
  DataQualitySummary,
  FollowUpUpdateRequest,
  FollowUpsResponse,
  ManagerFilters,
  ManagerSummaryResponse,
  MyDayResponse,
  OutletBriefResponse,
  QueueFilter,
  QueueResponse,
  RuleSettings,
  QrValidateRequest,
  QrValidateResponse,
  Scope,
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

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if ((error as { name?: string }).name === "AbortError") throw error;
    throw new ApiError(0, "Could not reach the API. Check that the backend service is running.");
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
    throw new ApiError(
      response.status,
      extractDetail(payload, `Request failed (${response.status} ${response.statusText})`),
    );
  }
  return payload as T;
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

  createWorkflowVisit: (payload: WorkflowVisitCreateRequest) =>
    request<WorkflowVisitResponse>("/visits/workflow", { method: "POST", body: payload }),

  visitDetail: (visitId: number, signal?: AbortSignal) =>
    request<WorkflowVisitResponse>(`/visits/${visitId}`, { signal }),

  updateFollowUp: (commitmentId: number, payload: FollowUpUpdateRequest) =>
    request<CommitmentItem>(`/follow-ups/${commitmentId}`, { method: "PATCH", body: payload }),

  dataQuality: (signal?: AbortSignal) => request<DataQualitySummary>("/data-quality", { signal, bdmCode: null }),

  managerSummary: (filters: ManagerFilters = {}, signal?: AbortSignal) => {
    const search = new URLSearchParams();
    if (filters.bdm_code) search.set("bdm_code", filters.bdm_code);
    if (filters.territory) search.set("territory", filters.territory);
    if (filters.date_from) search.set("date_from", filters.date_from);
    if (filters.date_to) search.set("date_to", filters.date_to);
    const suffix = search.toString() ? `?${search.toString()}` : "";
    return request<ManagerSummaryResponse>(`/manager/summary${suffix}`, {
      signal,
      bdmCode: null,
    });
  },
};
