import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { BdmSummary, BootstrapResponse, FollowUpsResponse } from "../types";
import { formatShortDate } from "../utils";
import { FollowUpCard } from "../components/FollowUpCard";
import { ErrorBlock, InlineNotice, LoadingBlock, SectionHeading } from "../components/States";

export function FollowUpsPage({ bdm }: { bootstrap: BootstrapResponse; bdm: BdmSummary }) {
  const [data, setData] = useState<FollowUpsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [tab, setTab] = useState<"open" | "completed">("open");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .followUps(controller.signal)
      .then((response) => {
        setData(response);
        setLoading(false);
      })
      .catch((err) => {
        if ((err as { name?: string }).name === "AbortError") return;
        setError(err);
        setLoading(false);
      });
    return () => controller.abort();
  }, [bdm.bdm_code, reloadKey]);

  const reload = useCallback(() => {
    setReloadKey((key) => key + 1);
  }, []);

  const open = data?.open ?? [];
  const completed = data?.completed ?? [];
  const overdue = open.filter((item) => item.due_state === "overdue").length;
  const shown = tab === "open" ? open : completed;

  return (
    <div className="page page-followups">
      <section className="hero-card hero-compact">
        <span className="eyebrow">Follow-ups · demo</span>
        <h1>Keep every commitment visible</h1>
        <p>
          Open follow-ups for <strong>{bdm.name}</strong> as of the demo business date{" "}
          <strong>{formatShortDate(data?.business_date ?? "")}</strong>.
          {overdue > 0 && (
            <>
              {" "}
              <strong className="hero-alert">{overdue} overdue.</strong>
            </>
          )}
        </p>
      </section>

      <InlineNotice tone="info">
        Follow-ups are stored in the persistent SQLite volume. Completing or rescheduling here updates the outlet
        brief and priority score in this demo.
      </InlineNotice>

      <div className="segmented" role="tablist" aria-label="Follow-up lists">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "open"}
          className={tab === "open" ? "segment segment-active" : "segment"}
          onClick={() => setTab("open")}
        >
          Open <span className="segment-count">{open.length}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "completed"}
          className={tab === "completed" ? "segment segment-active" : "segment"}
          onClick={() => setTab("completed")}
        >
          Completed <span className="segment-count">{completed.length}</span>
        </button>
      </div>

      {error ? <ErrorBlock error={error} onRetry={reload} /> : null}
      {!error && loading && !data && <LoadingBlock label="Loading follow-ups…" />}

      {!error && data && (
        <section aria-label={tab === "open" ? "Open follow-ups" : "Completed follow-ups"}>
          <SectionHeading
            title={tab === "open" ? "Open commitments" : "Recently completed"}
            count={shown.length}
            action={
              loading ? (
                <span className="muted small">Updating…</span>
              ) : (
                <button type="button" className="link-button" onClick={reload}>
                  Refresh
                </button>
              )
            }
          />
          {shown.length === 0 ? (
            <div className="state-block state-empty">
              <div>
                <strong>{tab === "open" ? "No open follow-ups" : "No completed follow-ups yet"}</strong>
                <p>
                  {tab === "open"
                    ? "Log an outlet visit and add a commitment with a due date. It will appear here for this BDM only."
                    : "Complete an open follow-up to see it here."}
                </p>
              </div>
            </div>
          ) : (
            <div className="card-list">
              {shown.map((item) => (
                <FollowUpCard
                  key={item.id}
                  item={item}
                  businessDate={data.business_date}
                  onChanged={reload}
                />
              ))}
            </div>
          )}
          {tab === "completed" && completed.length >= 25 && (
            <p className="muted small footer-note">Showing the 25 most recently completed follow-ups.</p>
          )}
        </section>
      )}
    </div>
  );
}
