import { useEffect, useMemo, useState } from "react";
import type { BdmSummary, BootstrapResponse, QueueFilter, QueueResponse, Scope } from "../types";
import { api, ApiError } from "../api";
import { formatCount, formatMonth, formatShortDate } from "../utils";
import { OutletCard } from "../components/OutletCard";
import { EmptyState, ErrorBlock, InlineNotice, LoadingBlock, SectionHeading } from "../components/States";
import { CloseIcon, SearchIcon } from "../components/Icons";

const FILTERS: { value: QueueFilter; label: string }[] = [
  { value: "all", label: "All outlets" },
  { value: "follow_ups", label: "Follow-ups" },
  { value: "billing_signals", label: "Billing signals" },
  { value: "visit_gap", label: "Visit gap" },
  { value: "duplicates", label: "Suspected duplicates" },
];

export function TodayPage({
  bootstrap,
  bdm,
}: {
  bootstrap: BootstrapResponse;
  bdm: BdmSummary;
}) {
  const [scope, setScope] = useState<Scope>("territory");
  const [filter, setFilter] = useState<QueueFilter>("all");
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState<QueueResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const timer = window.setTimeout(() => setQ(searchInput.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .queue({ scope, filter, q }, controller.signal)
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
  }, [bdm.bdm_code, scope, filter, q, reloadKey]);

  const outlets = useMemo(() => data?.outlets ?? [], [data]);
  const stats = useMemo(() => {
    return {
      high: outlets.filter((item) => item.priority_score >= 60).length,
      openFollowUps: outlets.reduce((total, item) => total + item.open_follow_ups, 0),
      overdueFollowUps: outlets.reduce((total, item) => total + item.overdue_follow_ups, 0),
      withBilling: outlets.filter((item) => item.recorded_billing.has_recorded_billing).length,
      noBilling: outlets.filter((item) => !item.recorded_billing.has_recorded_billing).length,
    };
  }, [outlets]);

  const filtersActive = filter !== "all" || q.length > 0;
  const isAuthError = error instanceof ApiError && error.status === 401;
  const crossCount = data?.cross_territory_count ?? 0;

  return (
    <div className="page page-today">
      <section className="hero-card hero-today">
        <div className="hero-topline">
          <span className="eyebrow">Today&apos;s visit plan · demo</span>
          <span className="hero-date">{formatShortDate(bootstrap.business_date)}</span>
        </div>
        <h1>Plan visits with reasons you can explain</h1>
        <p>
          <strong>{bdm.name}</strong> · {bdm.territory ?? bdm.territory_raw} territory. Latest reporting month in
          the imported data is <strong>{formatMonth(bootstrap.latest_reporting_month)}</strong>.
        </p>
        <div className="stat-strip" aria-label="Queue summary">
          <div>
            <span className="stat-value">{loading && !data ? "…" : formatCount(data?.total_in_scope ?? 0)}</span>
            <span className="stat-label">{scope === "all" ? "in scope (territory + linked)" : "in my territory"}</span>
          </div>
          <div>
            <span className="stat-value">{loading && !data ? "…" : formatCount(data?.returned_count ?? 0)}</span>
            <span className="stat-label">shown{loading && data ? " · updating" : ""}</span>
          </div>
          <div>
            <span className="stat-value">{loading && !data ? "…" : formatCount(stats.high)}</span>
            <span className="stat-label">score 60+ in view</span>
          </div>
          <div>
            <span className="stat-value">
              {loading && !data ? "…" : formatCount(stats.openFollowUps)}
            </span>
            <span className="stat-label">
              open follow-ups{stats.overdueFollowUps > 0 ? ` · ${stats.overdueFollowUps} overdue` : ""}
            </span>
          </div>
        </div>
      </section>

      <section className="controls-card" aria-label="Queue controls">
        <div className="segmented" role="group" aria-label="Scope">
          <button
            type="button"
            className={scope === "territory" ? "segment segment-active" : "segment"}
            onClick={() => setScope("territory")}
            aria-pressed={scope === "territory"}
          >
            My territory
          </button>
          <button
            type="button"
            className={scope === "all" ? "segment segment-active" : "segment"}
            onClick={() => setScope("all")}
            aria-pressed={scope === "all"}
          >
            Include linked{crossCount > 0 ? ` (+${crossCount})` : ""}
          </button>
        </div>
        <p className="muted small scope-hint">
          {scope === "territory"
            ? "Outlets assigned to you by normalized town. Cross-territory outlets with your visit history stay hidden."
            : `Adds ${crossCount} outlet${crossCount === 1 ? "" : "s"} outside your territory where you have imported visits, demo visits or follow-ups.`}
        </p>

        <form
          className="search-box"
          role="search"
          onSubmit={(event) => {
            event.preventDefault();
            setQ(searchInput.trim());
          }}
        >
          <SearchIcon width={18} height={18} />
          <input
            type="search"
            aria-label="Search outlets"
            placeholder="Search name, code, town, owner or type"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            maxLength={100}
          />
          {searchInput && (
            <button
              type="button"
              className="icon-button"
              aria-label="Clear search"
              onClick={() => {
                setSearchInput("");
                setQ("");
              }}
            >
              <CloseIcon width={16} height={16} />
            </button>
          )}
        </form>

        <div className="filter-row" role="group" aria-label="Priority filters">
          {FILTERS.map((item) => (
            <button
              key={item.value}
              type="button"
              className={`filter-chip ${filter === item.value ? "filter-chip-active" : ""}`}
              aria-pressed={filter === item.value}
              onClick={() => setFilter(item.value)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </section>

      {error ? (
        isAuthError ? (
          <InlineNotice tone="warn">
            <strong>Demo identity no longer valid.</strong> {(error as ApiError).detail} Go to the BDM tab and select a
            BDM again.
          </InlineNotice>
        ) : (
          <ErrorBlock error={error} onRetry={() => setReloadKey((key) => key + 1)} />
        )
      ) : null}

      {!error && loading && !data && <LoadingBlock label="Building your visit queue…" />}

      {!error && data && (
        <>
          <div className="list-meta">
            <p className="muted small">
              {formatCount(data.returned_count)} of {formatCount(data.total_in_scope)} outlets
              {filtersActive ? " matching filters" : ""}
              {q ? ` for “${q}”` : ""} · sorted by priority score
            </p>
            {filtersActive && (
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  setFilter("all");
                  setSearchInput("");
                  setQ("");
                }}
              >
                Clear filters
              </button>
            )}
          </div>

          {outlets.length === 0 ? (
            <EmptyState
              title={filtersActive ? "No outlets match these filters" : "No outlets in scope"}
            >
              {filtersActive
                ? "Try clearing the search or filter, or switch to Include linked outlets."
                : scope === "territory"
                  ? "No outlets are assigned to this BDM by normalized town. Unmatched towns appear in the Manager data-quality view."
                  : "No outlets are linked to this BDM."}
            </EmptyState>
          ) : (
            <div className="card-list">
              {outlets.map((item) => (
                <OutletCard key={item.outlet_code} item={item} />
              ))}
            </div>
          )}

          <SectionHeading title="How this list is ordered" />
          <div className="explain-card">
            <p>
              Priority is a transparent rule-based score, not a prediction or a sales target. Points add up from:
              overdue follow-ups (100), due-today follow-ups (80), due-soon follow-ups (55), open follow-ups (25);
              recorded billing lapsed in the last three months (45), recorded value down 25%+ with at least two
              months in each window (35), only one of the last three months recorded (20); no recent recorded visit
              for more than 30 days (20–30) or never recorded (30); and a visit gap at a top-quartile recent
              recorded-billing outlet (25). Plain no-recorded-billing outlets get 15 points because the data may be
              missing.
            </p>
            <p>
              Missing billing months are never treated as zero and recorded billing is not outstanding debt.
              Historical visits are imported, self-reported records and are not verified attendance. Demo
              authentication is a role selector, not production-grade access control.
            </p>
          </div>

          {scope === "all" && (
            <p className="muted small footer-note">
              In this dataset {bootstrap.counts.outlets} outlets are assigned by normalized town;{" "}
              {bootstrap.counts.outlets_without_recorded_billing} have no recorded billing rows and are labelled
              “no recorded billing”, not zero.
            </p>
          )}
        </>
      )}
    </div>
  );
}
