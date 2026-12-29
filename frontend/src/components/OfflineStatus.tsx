import { Help } from "../help/Help";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { changed, flush, pending, synced, type Receipt } from "../outbox";
import { api, readStoredBdmCode } from "../api";
import type { MyDayResponse } from "../types";
import { cachedReads, recall } from "../snapshots";

export function useOnline() {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    const update = () => setOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  return online;
}

export function usePending(owner: string) {
  const [items, setItems] = useState(() => pending(owner));
  useEffect(() => {
    const refresh = () => setItems(pending(owner));
    refresh();
    window.addEventListener(changed, refresh);
    window.addEventListener("storage", refresh);
    return () => {
      window.removeEventListener(changed, refresh);
      window.removeEventListener("storage", refresh);
    };
  }, [owner]);
  return items;
}

export function useRefreshOnSync(reload: React.Dispatch<React.SetStateAction<number>>) {
  useEffect(() => {
    const refresh = () => reload(n => n + 1);
    window.addEventListener(synced, refresh);
    window.addEventListener("online", refresh);
    return () => {
      window.removeEventListener(synced, refresh);
      window.removeEventListener("online", refresh);
    };
  }, [reload]);
}

export function CachedNotice({ data }: { data: object }) {
  const saved = cachedReads.get(data);
  return saved ? <p className="offline-strip" role="status">Saved copy · {new Date(saved).toLocaleString()} · Changes may be missing.</p> : null;
}

export function OfflineStatus({ owner }: { owner: string }) {
  const items = usePending(owner);
  const online = useOnline();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const retry = useCallback(async () => {
    if (!navigator.onLine || !pending(owner).some(item => !item.error)) return;
    setBusy(true);
    try { await flush(owner); }
    catch { setMessage("Check device storage and retry."); }
    finally { setBusy(false); }
  }, [owner]);
  useEffect(() => {
    const received = (event: Event) => {
      const receipt = (event as CustomEvent<Receipt>).detail;
      if (receipt.owner === owner) setMessage(`Synced visit ${receipt.result.visit.visit_ref}`);
    };
    window.addEventListener("online", retry);
    window.addEventListener(synced, received);
    void retry();
    const timer = window.setInterval(retry, 30000);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("online", retry);
      window.removeEventListener(synced, received);
    };
  }, [owner, retry]);
  if (online && !items.length && !message) return null;
  return <aside className="offline-strip" aria-label="Visit sync" aria-live="polite">
    {!online && <strong>Offline · Use saved briefs and manual visit notes.</strong>}
    {message && <span>{message} <button className="link-button" onClick={() => setMessage("")}>Dismiss</button></span>}
    {items.length > 0 && <>
      <strong>{items.length} unsynced</strong><Help topic="offline.sync" label="sync" />
      {items.map(item => <Link key={item.payload.client_request_id} to={`/outlets/${item.payload.outlet_code}#visit-workflow`}>
        {item.payload.outlet_code} · {item.error ? "Needs review" : "Queued"}
      </Link>)}
      {online && items.some(item => !item.error) && <button className="btn btn-secondary btn-small" disabled={busy} onClick={retry}>{busy ? "Syncing…" : "Retry sync"}</button>}
    </>}
  </aside>;
}

export function SavePlan({ data }: { data: MyDayResponse }) {
  const online = useOnline();
  const [progress, setProgress] = useState("");
  const [busy, setBusy] = useState(false);
  async function download() {
    const owner = data.bdm.bdm_code;
    let count = 0;
    setBusy(true);
    try {
      const stored = await recall<MyDayResponse>(owner, "/my-day");
      if (!stored || stored.plan.map(p => p.outlet.outlet_code).join() !== data.plan.map(p => p.outlet.outlet_code).join() || !await recall("bootstrap", "/bootstrap") ||
          !("serviceWorker" in navigator) || !(await navigator.serviceWorker.getRegistration())?.active) {
        setProgress("Offline startup requires a production build with storage enabled on HTTPS or localhost.");
        return;
      }
      for (const { outlet } of data.plan) {
        if (readStoredBdmCode() !== owner) return;
        setProgress(`Saving brief ${count + 1} of ${data.plan.length}…`);
        const code = outlet.outlet_code;
        const brief = await api.outletBrief(code);
        if (cachedReads.has(brief) || !await recall(owner, "/outlets/" + encodeURIComponent(code))) break;
        count++;
      }
      setProgress(`${count} of ${data.plan.length} briefs saved for offline use.`);
    } catch {
      setProgress(`${count} saved. Reconnect and retry to finish.`);
    } finally { setBusy(false); }
  }
  return <div className="offline-plan">
    <button type="button" className="btn btn-secondary btn-small" onClick={download} disabled={busy || !online}>Save plan offline</button>
    <Help topic="offline.download" label="offline visits" /><span className="muted small" role="status">{progress}</span>
  </div>;
}
