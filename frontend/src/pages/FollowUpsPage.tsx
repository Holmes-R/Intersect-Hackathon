import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { BdmSummary, BootstrapResponse, CommitmentItem, FollowUpsResponse } from "../types";
import { formatShortDate } from "../utils";
import { FollowUpCard } from "../components/FollowUpCard";
import { ErrorBlock, InlineNotice, LoadingBlock, SectionHeading } from "../components/States";

type FollowUpTab = "all" | "due" | "overdue" | "upcoming" | "completed";

export function FollowUpsPage({ bdm }: { bootstrap: BootstrapResponse; bdm: BdmSummary }) {
  const [data, setData] = useState<FollowUpsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [tab, setTab] = useState<FollowUpTab>("all");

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
  const dueToday = data?.due_today ?? [];
  const overdue = data?.overdue ?? [];
  const upcoming = data?.upcoming ?? [];
  const completed = data?.completed ?? [];

  const tabs: { value: FollowUpTab; label: string; count: number }[] = [
    { value: "all", label: "All open", count: open.length },
    { value: "due", label: "Due today", count: dueToday.length },
    { value: "overdue", label: "Overdue", count: overdue.length },
    { value: "upcoming", label: "Upcoming", count: upcoming.length },
    { value: "completed", label: "Completed", count: completed.length },
  ];

  function renderCards(items: CommitmentItem[]) {
    return (
      <div className="card-list">
        {items.map((item) => (
          <FollowUpCard
            key={item.id}
            item={item}
            businessDate={data!.business_date}
            onChanged={reload}
          />
        ))}
      </div>
    );
  }

  return (
    <div className="page page-followups">
      <section className="hero-card hero-compact">
        <span className="eyebrow">Follow-ups · demo</span>
        <h1>Keep every commitment visible</h1>
        <p>
          Commitments for <strong>{bdm.name}</strong> as of the demo business date{" "}
          <strong>{formatShortDate(data?.business_date ?? "")}</strong>.
          {overdue.length > 0 && (
            <>
              {" "}
              <strong className="hero-alert">{overdue.length} overdue.</strong>
            </>
          )}
        </p>
      </section>

      <InlineNotice tone="info">
        Follow-ups are saved in the persistent demo database. Marking one complete requires a short
        outcome; rescheduling requires a reason and stores the previous due date. Updates appear in
        My Day, the outlet brief and the Manager view.
      </InlineNotice>

      <div className="segmented segmented-scroll" role="tablist" aria-label="Follow-up lists">
        {tabs.map((item) => (
          <button
            key={item.value}
            type="button"
            role="tab"
            aria-selected={tab === item.value}
            className={tab === item.value ? "segment segment-active" : "segment"}
            onClick={() => setTab(item.value)}
          >
            {item.label} <span className="segment-count">{item.count}</span>
          </button>
        ))}
      </div>

      {error ? <ErrorBlock error={error} onRetry={reload} /> : null}
      {!error && loading && !data && <LoadingBlock label="Loading follow-ups…" />}

      {!error && data && (
        <section
          aria-label={
            tab === "all"
              ? "All open follow-ups grouped by due state"
              : `${tabs.find((item) => item.value === tab)?.label} follow-ups`
          }
        >
          <SectionHeading
            title={tab === "completed" ? "Completed commitments" : "Commitments"}
            count={
              tab === "all"
                ? open.length
                : tab === "due"
                  ? dueToday.length
                  : tab === "overdue"
                    ? overdue.length
                    : tab === "upcoming"
                      ? upcoming.length
                      : completed.length
            }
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

          {tab === "all" && open.length === 0 && (
            <div className="state-block state-empty">
              <div>
                <strong>No open follow-ups</strong>
                <p>
                  Record a guided visit and agree an action with a follow-up date. It will appear
                  here for this BDM only. Completed actions can be reviewed on the Completed tab.
                </p>
              </div>
            </div>
          )}

          {tab === "all" && open.length > 0 && (
            <>
              {overdue.length > 0 && (
                <div className="followup-group">
                  <h3 className="followup-group-heading">
                    Overdue <span className="count-badge">{overdue.length}</span>
                  </h3>
                  {renderCards(overdue)}
                </div>
              )}
              {dueToday.length > 0 && (
                <div className="followup-group">
                  <h3 className="followup-group-heading">
                    Due today <span className="count-badge">{dueToday.length}</span>
                  </h3>
                  {renderCards(dueToday)}
                </div>
              )}
              {upcoming.length > 0 && (
                <div className="followup-group">
                  <h3 className="followup-group-heading">
                    Upcoming <span className="count-badge">{upcoming.length}</span>
                  </h3>
                  {renderCards(upcoming)}
                </div>
              )}
            </>
          )}

          {tab === "due" &&
            (dueToday.length === 0 ? (
              <div className="state-block state-empty">
                <div>
                  <strong>No follow-ups due today</strong>
                  <p>
                    Nothing is due on {formatShortDate(data.business_date)}. Check Overdue and
                    Upcoming for other open commitments.
                  </p>
                </div>
              </div>
            ) : (
              renderCards(dueToday)
            ))}

          {tab === "overdue" &&
            (overdue.length === 0 ? (
              <div className="state-block state-empty">
                <div>
                  <strong>No overdue follow-ups</strong>
                  <p>
                    No open commitment is due before {formatShortDate(data.business_date)}.
                  </p>
                </div>
              </div>
            ) : (
              renderCards(overdue)
            ))}

          {tab === "upcoming" &&
            (upcoming.length === 0 ? (
              <div className="state-block state-empty">
                <div>
                  <strong>No upcoming follow-ups</strong>
                  <p>
                    No open commitment is due after {formatShortDate(data.business_date)}. Record
                    an action with a due date to schedule one.
                  </p>
                </div>
              </div>
            ) : (
              renderCards(upcoming)
            ))}

          {tab === "completed" &&
            (completed.length === 0 ? (
              <div className="state-block state-empty">
                <div>
                  <strong>No completed follow-ups yet</strong>
                  <p>
                    Mark an open follow-up complete with a short outcome to see it here. Imported
                    historical visits are not commitments and are not listed.
                  </p>
                </div>
              </div>
            ) : (
              renderCards(completed)
            ))}

          {tab === "completed" && completed.length >= 25 && (
            <p className="muted small footer-note">
              Showing the 25 most recently completed follow-ups.
            </p>
          )}
        </section>
      )}

      <p className="muted small footer-note">
        Need a visit record? Open an outlet brief from My Day or{" "}
        <Link to="/today" className="text-link">
          return to My Day
        </Link>
        .
      </p>
    </div>
  );
}
