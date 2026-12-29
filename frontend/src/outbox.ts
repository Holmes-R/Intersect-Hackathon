import { api, ApiError, readStoredBdmCode, retryable } from "./api";
import type { WorkflowVisitCreateRequest, WorkflowVisitResponse } from "./types";

const prefix = "visit-companion.pending.v1:";
export const changed = "visit-outbox-change";
export const synced = "visit-synced";

export function draftStorageKey(owner: string, outlet: string) {
  return `visit-companion.workflow-draft.v1:${owner}:${outlet}`;
}

interface Entry {
  owner: string;
  payload: WorkflowVisitCreateRequest;
  queuedAt: number;
  error?: string;
}

function key(entry: Entry) {
  return prefix + entry.owner + ":" + entry.payload.client_request_id;
}

export function pending(owner: string): Entry[] {
  const items: Entry[] = [];
  try {
    for (const name of Object.keys(localStorage)) {
      if (!name.startsWith(prefix + owner + ":")) continue;
      const item: Entry = JSON.parse(localStorage.getItem(name)!);
      if (item?.owner === owner && key(item) === name) items.push(item);
    }
  } catch { /* Storage can be unavailable. Save attempts report errors to the BDM. */ }
  return items.sort((a,b) => a.queuedAt - b.queuedAt);
}

export function enqueue(owner: string, payload: WorkflowVisitCreateRequest, draft: unknown) {
  const entry: Entry = { owner, payload, queuedAt: Date.now() };
  localStorage.setItem(draftStorageKey(owner, payload.outlet_code), JSON.stringify(draft));
  localStorage.setItem(key(entry), JSON.stringify(entry));
  window.dispatchEvent(new Event(changed));
}

export function reopen(entry: Entry) {
  if (!entry.error) return;
  localStorage.removeItem(key(entry));
  window.dispatchEvent(new Event(changed));
}

export type Receipt = { owner: string; requestId: string; result: WorkflowVisitResponse };
const running = new Set<string>();
export async function flush(owner: string) {
  if (running.has(owner) || !navigator.onLine) return;
  running.add(owner);
  try {
    for (const item of pending(owner)) {
      if (readStoredBdmCode() !== owner) break;
      if (item.error) continue;
      let result: WorkflowVisitResponse;
      try {
        result = await api.createWorkflowVisit(item.payload, owner);
      } catch (error) {
        if (retryable(error) || !(error instanceof ApiError)) break;
        if (localStorage.getItem(key(item))) {
          localStorage.setItem(key(item), JSON.stringify({ ...item, error: error.detail }));
        }
        continue;
      }
      const draftKey = draftStorageKey(owner, item.payload.outlet_code);
      const draft = JSON.parse(localStorage.getItem(draftKey) || "null");
      if (draft?.client_request_id === item.payload.client_request_id) localStorage.removeItem(draftKey);
      localStorage.removeItem(key(item));
      window.dispatchEvent(new CustomEvent<Receipt>(synced, {
        detail: { owner, requestId: item.payload.client_request_id, result },
      }));
    }
  } finally {
    running.delete(owner);
    window.dispatchEvent(new Event(changed));
  }
}
