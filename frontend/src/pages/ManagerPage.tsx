import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type {
  BdmSummary,
  BootstrapResponse,
  CommitmentItem,
  ManagerFilters,
  ManagerSummaryResponse,
  ManagerVisitItem,
} from "../types";
import {
  dueStateLabel,
  formatCount,
  formatMonth,
  formatShortDate,
  formatTimestamp,
} from "../utils";
import {
  EmptyState,
  ErrorBlock,
  InlineNotice,
  LoadingBlock,
  Pill,
  SectionHeading,
} from "../components/States";
import { ShieldIcon } from "../components/Icons";
import { VisitEvidenceList } from "../components/VisitEvidenceList";
import { EvidencePhotoCards } from "../components/EvidencePhotos";
import { ConversationDetailCard } from "../components/ConversationDetailCard";

type ManagerTab = "activity" | "conversations" | "territories" | "quality";

const ACK_FILTER_OPTIONS: Array<{ value: NonNullable<ManagerFilters["acknowledgement_status"]>; label: string }> = [
  { value: "not_requested", label: "Not requested" },
  { value: "pending", label: "Pending acknowledgement" },
  { value: "simulated_acknowledged", label: "Simulated owner acknowledged" },
  { value: "owner_acknowledged", label: "Owner acknowledged (real provider)" },
  { value: "not_acknowledged", label: "Not acknowledged" },
  { value: "contact_unavailable", label: "Owner contact unavailable" },
  { value: "expired", label: "OTP expired" },
];

const REVIEW_FILTER_OPTIONS: Array<{ value: NonNullable<ManagerFilters["review_status"]>; label: string }> = [
  { value: "unreviewed", label: "Not flagged / unreviewed" },
  { value: "needs_review", label: "Needs manager review" },
  { value: "reviewed_ok", label: "Reviewed — no follow-up noted" },
  { value: "reviewed_concern", label: "Reviewed — follow-up noted" },
];

const OUTCOME_FILTER_OPTIONS: Array<{ value: NonNullable<ManagerFilters["outcome"]>; label: string }> = [
  { value: "conversation_completed", label: "Conversation completed" },
  { value: "owner_unavailable", label: "Owner unavailable" },
  { value: "shop_closed", label: "Shop closed" },
  { value: "visit_not_completed", label: "Visit could not be completed" },
];

const ACK_LABELS: Record<string, string> = {
  not_requested: "Acknowledgement not requested",
  pending: "Acknowledgement pending",
  simulated_acknowledged: "Simulated owner acknowledgement",
  owner_acknowledged: "Owner acknowledged",
  not_acknowledged: "Not acknowledged",
  contact_unavailable: "Owner contact unavailable",
  expired: "OTP expired",
};

const REVIEW_LABELS: Record<string, string> = {
  unreviewed: "Not flagged for review",
  needs_review: "Needs manager review",
  reviewed_ok: "Reviewed — no follow-up noted",
  reviewed_concern: "Reviewed — follow-up noted",
};

function outcomeTone(outcome: string | null): "good" | "warn" | "bad" | "neutral" | "info" {
  switch (outcome) {
    case "conversation_completed":
      return "good";
    case "shop_closed":
      return "warn";
    case "owner_unavailable":
      return "info";
    case "visit_not_completed":
      return "bad";
    default:
      return "neutral";
  }
}

function dueTone(item: CommitmentItem): "bad" | "warn" | "info" | "good" | "neutral" {
  switch (item.due_state) {
    case "overdue":
      return "bad";
    case "due_today":
      return "warn";
    case "upcoming":
      return "info";
    case "completed":
      return "good";
    default:
      return "neutral";
  }
}

export function ManagerPage({
  bootstrap,
  selectedBdm,
  refreshBootstrap,
}: {
  bootstrap: BootstrapResponse;
  selectedBdm: BdmSummary | null;
  refreshBootstrap: () => void;
}) {
  const [data, setData] = useState<ManagerSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [tab, setTab] = useState<ManagerTab>("activity");
  const [showAllDuplicates, setShowAllDuplicates] = useState(false);
  const [showIssueLog, setShowIssueLog] = useState(false);

  const [draftFilters, setDraftFilters] = useState<ManagerFilters>({});
  const [appliedFilters, setAppliedFilters] = useState<ManagerFilters>({});
  const [filterError, setFilterError] = useState<string | null>(null);
  const [expandedVisitId, setExpandedVisitId] = useState<number | null>(null);
  const [expandedConversationId, setExpandedConversationId] = useState<number | null>(null);

  const reload = useCallback(() => {
    setReloadKey((key) => key + 1);
    refreshBootstrap();
  }, [refreshBootstrap]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .managerSummary(appliedFilters, controller.signal)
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
  }, [
    reloadKey,
    appliedFilters.bdm_code,
    appliedFilters.territory,
    appliedFilters.outlet_code,
    appliedFilters.date_from,
    appliedFilters.date_to,
    appliedFilters.outcome,
    appliedFilters.acknowledgement_status,
    appliedFilters.review_status,
  ]);

  const territoryOptions = useMemo(() => {
    if (data?.available_territories?.length) return data.available_territories;
    return Array.from(
      new Set(
        bootstrap.bdms
          .map((bdm) => bdm.territory)
          .filter((value): value is string => Boolean(value)),
      ),
    ).sort((a, b) => a.localeCompare(b));
  }, [data, bootstrap.bdms]);

  function applyFilters(event: React.FormEvent) {
    event.preventDefault();
    if (
      draftFilters.date_from &&
      draftFilters.date_to &&
      draftFilters.date_from > draftFilters.date_to
    ) {
      setFilterError("Start date must be on or before end date.");
      return;
    }
    setFilterError(null);
    const cleaned: ManagerFilters = {};
    if (draftFilters.bdm_code) cleaned.bdm_code = draftFilters.bdm_code;
    if (draftFilters.territory) cleaned.territory = draftFilters.territory;
    if (draftFilters.outlet_code) cleaned.outlet_code = draftFilters.outlet_code;
    if (draftFilters.date_from) cleaned.date_from = draftFilters.date_from;
    if (draftFilters.date_to) cleaned.date_to = draftFilters.date_to;
    if (draftFilters.outcome) cleaned.outcome = draftFilters.outcome;
    if (draftFilters.acknowledgement_status) {
      cleaned.acknowledgement_status = draftFilters.acknowledgement_status;
    }
    if (draftFilters.review_status) cleaned.review_status = draftFilters.review_status;
    setAppliedFilters(cleaned);
    setExpandedVisitId(null);
    setExpandedConversationId(null);
    setReloadKey((key) => key + 1);
  }

  function clearFilters() {
    setDraftFilters({});
    setAppliedFilters({});
    setFilterError(null);
    setExpandedVisitId(null);
    setExpandedConversationId(null);
    setReloadKey((key) => key + 1);
  }

  const hasAppliedFilters = Boolean(
    appliedFilters.bdm_code ||
      appliedFilters.territory ||
      appliedFilters.outlet_code ||
      appliedFilters.date_from ||
      appliedFilters.date_to ||
      appliedFilters.outcome ||
      appliedFilters.acknowledgement_status ||
      appliedFilters.review_status,
  );

  return (
    <div className="page page-manager">
      <section className="hero-card hero-compact">
        <div className="hero-topline">
          <span className="eyebrow">Manager view · shared demo screen</span>
          <button type="button" className="hero-refresh" onClick={reload} disabled={loading}>
            {loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>
        <h1>Field follow-up & data quality</h1>
        <p>
          Read-only overview across all {bootstrap.counts.bdms} territories. This shared demo screen is
          not scoped to one BDM and has no production access control.
        </p>
        <div className="stat-strip">
          <div>
            <span className="stat-value">{formatShortDate(data?.business_date ?? bootstrap.business_date)}</span>
            <span className="stat-label">demo business date</span>
          </div>
          <div>
            <span className="stat-value">{formatMonth(data?.latest_reporting_month ?? null)}</span>
            <span className="stat-label">latest reporting month</span>
          </div>
          <div>
            <span className="stat-value">{formatShortDate(data?.latest_visit_date ?? null)}</span>
            <span className="stat-label">latest imported visit</span>
          </div>
          <div>
            <span className="stat-value">{formatCount(bootstrap.counts.app_visits)}</span>
            <span className="stat-label">structured demo visits recorded</span>
          </div>
        </div>
      </section>

      <InlineNotice tone="demo">
        <ShieldIcon width={16} height={16} style={{ verticalAlign: "-3px", marginRight: 6 }} />
        <strong>Demo access notice.</strong>{" "}
        {data?.demo_auth_notice ??
          "Manager view is a shared demo screen with no production access control or login."}{" "}
        {selectedBdm
          ? `Currently simulating ${selectedBdm.name} (${selectedBdm.bdm_code}) in the BDM views.`
          : "No BDM is currently selected for the BDM views."}
      </InlineNotice>

      <div className="segmented segmented-scroll" role="tablist" aria-label="Manager sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "activity"}
          className={tab === "activity" ? "segment segment-active" : "segment"}
          onClick={() => setTab("activity")}
        >
          Field activity
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "conversations"}
          className={tab === "conversations" ? "segment segment-active" : "segment"}
          onClick={() => setTab("conversations")}
        >
          Conversations
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "territories"}
          className={tab === "territories" ? "segment segment-active" : "segment"}
          onClick={() => setTab("territories")}
        >
          Territories
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "quality"}
          className={tab === "quality" ? "segment segment-active" : "segment"}
          onClick={() => setTab("quality")}
        >
          Data quality
        </button>
      </div>

      {tab === "activity" && (
        <form className="controls-card manager-filters" onSubmit={applyFilters} aria-label="Filter field activity">
          <div className="manager-filter-grid">
            <div className="form-row">
              <label className="form-label" htmlFor="manager-bdm-filter">
                BDM
              </label>
              <select
                id="manager-bdm-filter"
                className="input"
                value={draftFilters.bdm_code ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    bdm_code: event.target.value || undefined,
                  }))
                }
                disabled={loading}
              >
                <option value="">All BDMs</option>
                {bootstrap.bdms.map((bdm) => (
                  <option key={bdm.bdm_code} value={bdm.bdm_code}>
                    {bdm.name} ({bdm.bdm_code})
                  </option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-territory-filter">
                Territory
              </label>
              <select
                id="manager-territory-filter"
                className="input"
                value={draftFilters.territory ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    territory: event.target.value || undefined,
                  }))
                }
                disabled={loading}
              >
                <option value="">All territories</option>
                {territoryOptions.map((territory) => (
                  <option key={territory} value={territory}>
                    {territory}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-date-from">
                From date
              </label>
              <input
                id="manager-date-from"
                className="input"
                type="date"
                value={draftFilters.date_from ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    date_from: event.target.value || undefined,
                  }))
                }
                disabled={loading}
              />
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-date-to">
                To date
              </label>
              <input
                id="manager-date-to"
                className="input"
                type="date"
                value={draftFilters.date_to ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    date_to: event.target.value || undefined,
                  }))
                }
                disabled={loading}
              />
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-outlet-filter">
                Outlet
              </label>
              <select
                id="manager-outlet-filter"
                className="input"
                value={draftFilters.outlet_code ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    outlet_code: event.target.value || undefined,
                  }))
                }
                disabled={loading}
              >
                <option value="">All outlets</option>
                {(data?.outlet_options ?? []).map((outlet) => (
                  <option key={outlet.outlet_code} value={outlet.outlet_code}>
                    {outlet.outlet_code} — {outlet.display_name}
                    {outlet.town ? ` (${outlet.town})` : ""}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-outcome-filter">
                Conversation outcome
              </label>
              <select
                id="manager-outcome-filter"
                className="input"
                value={draftFilters.outcome ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    outcome: (event.target.value || undefined) as ManagerFilters["outcome"],
                  }))
                }
                disabled={loading}
              >
                <option value="">All outcomes</option>
                {OUTCOME_FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-ack-filter">
                Acknowledgement status
              </label>
              <select
                id="manager-ack-filter"
                className="input"
                value={draftFilters.acknowledgement_status ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    acknowledgement_status: (event.target.value ||
                      undefined) as ManagerFilters["acknowledgement_status"],
                  }))
                }
                disabled={loading}
              >
                <option value="">All acknowledgement statuses</option>
                {ACK_FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <label className="form-label" htmlFor="manager-review-filter">
                Review status
              </label>
              <select
                id="manager-review-filter"
                className="input"
                value={draftFilters.review_status ?? ""}
                onChange={(event) =>
                  setDraftFilters((current) => ({
                    ...current,
                    review_status: (event.target.value || undefined) as ManagerFilters["review_status"],
                  }))
                }
                disabled={loading}
              >
                <option value="">All review statuses</option>
                {REVIEW_FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <p className="muted small">
            BDM, territory, outlet and date range apply to structured and imported visit dates and
            follow-up due dates. Conversation outcome, acknowledgement status and review status apply
            to structured visits only; commitments and imported history keep the BDM/territory/outlet/
            date scope. Leave filters blank for all.
          </p>
          {filterError && (
            <p className="form-error" role="alert">
              {filterError}
            </p>
          )}
          <div className="button-row">
            <button type="submit" className="btn btn-primary btn-small" disabled={loading}>
              {loading ? "Applying…" : "Apply filters"}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={clearFilters}
              disabled={loading && !hasAppliedFilters}
            >
              Clear filters
            </button>
            {hasAppliedFilters && (
              <span className="muted small filter-active-note">
                Filters active:{" "}
                {[
                  appliedFilters.bdm_code,
                  appliedFilters.territory,
                  appliedFilters.outlet_code ? `outlet ${appliedFilters.outlet_code}` : null,
                  appliedFilters.date_from ? `from ${formatShortDate(appliedFilters.date_from)}` : null,
                  appliedFilters.date_to ? `to ${formatShortDate(appliedFilters.date_to)}` : null,
                  appliedFilters.outcome
                    ? OUTCOME_FILTER_OPTIONS.find((item) => item.value === appliedFilters.outcome)?.label
                    : null,
                  appliedFilters.acknowledgement_status
                    ? ACK_FILTER_OPTIONS.find(
                        (item) => item.value === appliedFilters.acknowledgement_status,
                      )?.label
                    : null,
                  appliedFilters.review_status
                    ? REVIEW_FILTER_OPTIONS.find((item) => item.value === appliedFilters.review_status)?.label
                    : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            )}
          </div>
        </form>
      )}

      {error ? <ErrorBlock error={error} onRetry={reload} /> : null}
      {!error && loading && !data && <LoadingBlock label="Loading manager summary…" />}

      {!error && data && tab === "activity" && (
        <FieldActivityPanel
          data={data}
          loading={loading}
          expandedVisitId={expandedVisitId}
          setExpandedVisitId={setExpandedVisitId}
          onReviewed={reload}
        />
      )}

      {!error && data && tab === "conversations" && (
        <ManagerConversationPanel
          data={data}
          loading={loading}
          expandedConversationId={expandedConversationId}
          setExpandedConversationId={setExpandedConversationId}
        />
      )}

      {!error && data && tab === "territories" && (
        <>
          <SectionHeading title="Territories" count={data.territories.length} />
          <p className="muted small section-intro">
            Outlet counts use the documented assumption that outlets belong to the BDM whose territory matches the
            outlet&apos;s normalized town. Imported visits are counted by the BDM code in the visit log, not by
            territory.
          </p>
          <div className="table-wrap card">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">BDM</th>
                  <th scope="col">Territory</th>
                  <th scope="col" className="num">
                    Outlets
                  </th>
                  <th scope="col" className="num">
                    Imported visits
                  </th>
                  <th scope="col" className="num">
                    Structured visits recorded
                  </th>
                  <th scope="col" className="num">
                    Open follow-ups
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.territories.map((row) => (
                  <tr key={row.bdm_code}>
                    <th scope="row">
                      <span className="table-primary">{row.name}</span>
                      <span className="mono muted small">{row.bdm_code}</span>
                    </th>
                    <td>
                      {row.territory ?? <span className="muted">Unmatched</span>}
                      {row.territory_raw.trim().toLowerCase() !== (row.territory ?? "").toLowerCase() && (
                        <span className="muted small block-note">source: {row.territory_raw}</span>
                      )}
                    </td>
                    <td className="num">{formatCount(row.territory_outlets)}</td>
                    <td className="num">{formatCount(row.historical_visits_imported)}</td>
                    <td className="num">{formatCount(row.app_visits_recorded)}</td>
                    <td className="num">
                      {formatCount(row.open_follow_ups)}
                      {row.overdue_follow_ups > 0 && (
                        <span className="block-note">
                          <Pill tone="bad">{row.overdue_follow_ups} overdue</Pill>
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <th scope="row" colSpan={2}>
                    Total
                  </th>
                  <td className="num">{formatCount(data.territories.reduce((n, r) => n + r.territory_outlets, 0))}</td>
                  <td className="num">
                    {formatCount(data.territories.reduce((n, r) => n + r.historical_visits_imported, 0))}
                  </td>
                  <td className="num">{formatCount(data.territories.reduce((n, r) => n + r.app_visits_recorded, 0))}</td>
                  <td className="num">{formatCount(data.territories.reduce((n, r) => n + r.open_follow_ups, 0))}</td>
                </tr>
              </tfoot>
            </table>
          </div>

          <SectionHeading title="How to read imported visits" />
          <div className="explain-card">
            <p>
              The visit log is a self-reported historical record. Imported rows may include duplicate same-day
              entries, overlapping intervals or geographically implausible sequences; they are imported as supplied
              and labelled unverified throughout the app. They are never used to claim attendance or GPS
              verification.
            </p>
            <p>
              Structured demo visits are new entries created through the guided workflow in this application and
              stored separately in the persistent database. They are also self-reported and not verified
              attendance. Re-importing the unchanged dataset never deletes them.
            </p>
          </div>
        </>
      )}

      {!error && data && tab === "quality" && (
        <QualityPanel
          data={data}
          showAllDuplicates={showAllDuplicates}
          setShowAllDuplicates={setShowAllDuplicates}
          showIssueLog={showIssueLog}
          setShowIssueLog={setShowIssueLog}
        />
      )}
    </div>
  );
}

function ManagerConversationPanel({
  data,
  loading,
  expandedConversationId,
  setExpandedConversationId,
}: {
  data: ManagerSummaryResponse;
  loading: boolean;
  expandedConversationId: number | null;
  setExpandedConversationId: (id: number | null) => void;
}) {
  const summary = data.conversation_summary;
  return (
    <div aria-busy={loading} className="manager-conversation-panel">
      {loading && (
        <p className="muted small" role="status">
          Updating filtered conversation view…
        </p>
      )}
      <SectionHeading title="Conversation intelligence review" />
      <InlineNotice tone="warn">
        <strong>Supporting context only.</strong> {summary.disclosure} {data.conversation_note}
      </InlineNotice>

      <div className="manager-stat-grid" aria-label="Filtered conversation summary">
        <div className="stat-tile">
          <span className="stat-tile-label">Consented conversations recorded</span>
          <strong>{formatCount(summary.conversations_recorded)}</strong>
          <span className="muted small">
            Recordings uploaded after explicit consent. Audio is private to owning BDM / authorised manager demo
            view and is never proof of attendance.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Visits with recorded consent</span>
          <strong>{formatCount(summary.visits_with_consent)}</strong>
          <span className="muted small">
            Visits in filter that recorded explicit consent before recording.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Transcripts available</span>
          <strong>{formatCount(summary.transcripts_available)}</strong>
          <span className="muted small">
            Transcripts from configured provider (demo provider is deterministic mock, not real speech
            recognition). PII fields are masked where redaction is enabled.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Analyzed conversations</span>
          <strong>{formatCount(summary.analyzed_conversations)}</strong>
          <span className="muted small">
            Latest grounded AI analysis per conversation. AI outputs are suggestions only.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Grounded AI insights</span>
          <strong>{formatCount(summary.total_insights)}</strong>
          <span className="muted small">
            Each insight cites a transcript excerpt. Counted from latest analysis per conversation.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Accepted field suggestions</span>
          <strong>{formatCount(summary.accepted_field_suggestions)}</strong>
          <span className="muted small">
            {formatCount(summary.pending_field_suggestions)} pending ·{" "}
            {formatCount(summary.rejected_field_suggestions)} rejected by BDM. Only accepted values inform
            BDM-confirmed fields.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Accepted follow-up recommendations</span>
          <strong>{formatCount(summary.accepted_follow_up_recommendations)}</strong>
          <span className="muted small">
            {formatCount(summary.pending_follow_up_recommendations)} pending ·{" "}
            {formatCount(summary.rejected_follow_up_recommendations)} rejected. Accepted recommendations create
            persistent follow-ups.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Conversation open follow-ups</span>
          <strong>{formatCount(summary.conversation_open_follow_ups)}</strong>
          <span className="muted small">
            Open follow-ups created from accepted recommendations ·{" "}
            {formatCount(summary.conversation_completed_follow_ups)} completed.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Audio purged (retention)</span>
          <strong>{formatCount(summary.audio_purged_count)}</strong>
          <span className="muted small">
            Audio bytes removed by configured retention policy; transcript/analysis metadata may remain.
          </span>
        </div>
      </div>

      <SectionHeading title="Insights by category" count={data.conversation_insight_categories.length} />
      {data.conversation_insight_categories.length === 0 ? (
        <EmptyState title="No conversation insights in these filters">
          Record a conversation and extract insights to see aggregated categories.
        </EmptyState>
      ) : (
        <div className="conversation-category-grid">
          {data.conversation_insight_categories.map((row) => (
            <div key={row.category} className="conversation-category-tile">
              <strong>{row.label}</strong>
              <span className="stat-value">{formatCount(row.count)}</span>
              <span className="muted small">
                {formatCount(row.outlets_count)} outlet(s) · {formatCount(row.bdms_count)} BDM(s) · AI-extracted
                from transcripts
              </span>
            </div>
          ))}
        </div>
      )}

      <div className="manager-two-col">
        <div>
          <SectionHeading title="Product / model demand" count={data.conversation_product_demands.length} />
          {data.conversation_product_demands.length === 0 ? (
            <p className="muted small">No product or model mentions extracted in these filters.</p>
          ) : (
            <div className="table-wrap card">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Product / model mentioned</th>
                    <th scope="col" className="num">Mentions</th>
                    <th scope="col" className="num">Outlets</th>
                    <th scope="col" className="num">BDMs</th>
                  </tr>
                </thead>
                <tbody>
                  {data.conversation_product_demands.map((row) => (
                    <tr key={row.product}>
                      <th scope="row">{row.product}</th>
                      <td className="num">{formatCount(row.mentions)}</td>
                      <td className="num">{formatCount(row.outlets_count)}</td>
                      <td className="num">{formatCount(row.bdms_count)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div>
          <SectionHeading title="Recurring distributor issues" count={data.recurring_distributor_issues.length} />
          {data.recurring_distributor_issues.length === 0 ? (
            <p className="muted small">No recurring distributor issues extracted in these filters.</p>
          ) : (
            <div className="card-list">
              {data.recurring_distributor_issues.map((issue) => (
                <article key={issue.issue_key} className="card conversation-issue-card">
                  <div className="followup-head">
                    <strong>{issue.label}</strong>
                    <Pill tone="warn">{formatCount(issue.count)} mention(s)</Pill>
                  </div>
                  <p className="muted small">
                    {formatCount(issue.outlets_count)} outlet(s) · {formatCount(issue.bdms_count)} BDM(s)
                  </p>
                  {issue.example_excerpts.map((excerpt, index) => (
                    <blockquote key={index} className="excerpt-quote">
                      <span className="muted small">Example transcript excerpt</span>
                      <p>{excerpt}</p>
                    </blockquote>
                  ))}
                </article>
              ))}
            </div>
          )}
        </div>
      </div>

      <SectionHeading title="Conversation activity by BDM" count={data.conversation_by_bdm.length} />
      <div className="table-wrap card">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">BDM</th>
              <th scope="col" className="num">Conversations</th>
              <th scope="col" className="num">Transcribed</th>
              <th scope="col" className="num">Analyzed</th>
              <th scope="col" className="num">Insights</th>
              <th scope="col" className="num">Accepted field suggestions</th>
              <th scope="col" className="num">Accepted follow-ups</th>
              <th scope="col" className="num">Open / done follow-ups</th>
            </tr>
          </thead>
          <tbody>
            {data.conversation_by_bdm.length === 0 ? (
              <tr>
                <td colSpan={8} className="muted">
                  No conversations in these filters.
                </td>
              </tr>
            ) : (
              data.conversation_by_bdm.map((row) => (
                <tr key={row.bdm_code}>
                  <th scope="row">
                    <span className="table-primary">{row.bdm_name}</span>
                    <span className="mono muted small">{row.bdm_code}</span>
                    {row.territory && <span className="block-note muted small">{row.territory}</span>}
                  </th>
                  <td className="num">{formatCount(row.conversations)}</td>
                  <td className="num">{formatCount(row.transcribed)}</td>
                  <td className="num">{formatCount(row.analyzed)}</td>
                  <td className="num">{formatCount(row.insights)}</td>
                  <td className="num">{formatCount(row.accepted_field_suggestions)}</td>
                  <td className="num">{formatCount(row.accepted_follow_up_recommendations)}</td>
                  <td className="num">
                    {formatCount(row.open_follow_ups)} / {formatCount(row.completed_follow_ups)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <SectionHeading title="Conversation activity by outlet" count={data.conversation_by_outlet.length} />
      <div className="table-wrap card">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Outlet</th>
              <th scope="col">BDM / territory</th>
              <th scope="col" className="num">Conversations</th>
              <th scope="col" className="num">Insights</th>
              <th scope="col" className="num">Opportunities</th>
              <th scope="col" className="num">Pricing objections</th>
              <th scope="col" className="num">Stock concerns</th>
              <th scope="col" className="num">Product enquiries</th>
              <th scope="col" className="num">Competitor mentions</th>
              <th scope="col" className="num">Payment discussions</th>
              <th scope="col" className="num">Open follow-ups</th>
            </tr>
          </thead>
          <tbody>
            {data.conversation_by_outlet.length === 0 ? (
              <tr>
                <td colSpan={11} className="muted">
                  No conversations in these filters.
                </td>
              </tr>
            ) : (
              data.conversation_by_outlet.map((row) => (
                <tr key={`${row.outlet_code}-${row.bdm_code}`}>
                  <th scope="row">
                    <span className="table-primary">{row.outlet_display_name}</span>
                    <span className="mono muted small">{row.outlet_code}</span>
                    {row.town && <span className="block-note muted small">{row.town}</span>}
                  </th>
                  <td>
                    {row.bdm_name}
                    <span className="block-note muted small">
                      {row.bdm_code}
                      {row.territory ? ` · ${row.territory}` : ""}
                    </span>
                  </td>
                  <td className="num">{formatCount(row.conversations)}</td>
                  <td className="num">{formatCount(row.insights)}</td>
                  <td className="num">{formatCount(row.opportunities)}</td>
                  <td className="num">{formatCount(row.pricing_objections)}</td>
                  <td className="num">{formatCount(row.stock_concerns)}</td>
                  <td className="num">{formatCount(row.product_enquiries)}</td>
                  <td className="num">{formatCount(row.competitor_mentions)}</td>
                  <td className="num">{formatCount(row.payment_discussions)}</td>
                  <td className="num">{formatCount(row.open_follow_ups)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <SectionHeading
        title="Conversation review queue"
        count={data.conversations.length}
      />
      <p className="muted small section-intro">
        Recordings, transcripts, summaries, confirmed commitments, objections, opportunities and product demand
        from conversations in the selected filters. Expand a conversation to review details and play audio
        through the manager demo header. None of this is definitive proof of attendance, sales, payment or
        authenticity.
      </p>
      {data.conversations_truncated && (
        <InlineNotice tone="info">
          Showing the most recent {formatCount(data.conversations.length)} conversations in this filter.
        </InlineNotice>
      )}
      {data.conversations.length === 0 ? (
        <EmptyState title="No conversations in these filters">
          Record a consented conversation through the guided visit workflow to review it here.
        </EmptyState>
      ) : (
        <div className="card-list">
          {data.conversations.map((item) => {
            const expanded = expandedConversationId === item.visit_id;
            const detail = item.conversation;
            const analysis = detail.analysis;
            return (
              <article key={`${item.visit_id}-${detail.recording.id}`} className="card manager-visit-card">
                <div className="followup-head">
                  <div>
                    <span className="mono small muted">
                      {item.visit_ref} · {formatShortDate(item.visit_date)} ·{" "}
                      {detail.recording.recording_ref}
                    </span>
                    <h3>{item.outlet_display_name}</h3>
                  </div>
                  <Pill tone={analysis ? "info" : "neutral"}>
                    {analysis ? `${analysis.insights.length} insight(s)` : "Not analyzed"}
                  </Pill>
                </div>
                <p className="followup-meta">
                  <span className="mono muted">{item.outlet_code}</span>
                  {item.town ? ` · ${item.town}` : ""} · {item.bdm_name} ({item.bdm_code})
                  {item.territory ? ` · ${item.territory}` : ""}
                </p>
                <div className="chip-row manager-visit-chips">
                  <Pill tone="neutral">{item.outcome_label}</Pill>
                  {detail.transcript && (
                    <Pill tone="info">{detail.transcript.language_label}</Pill>
                  )}
                  {analysis?.summary && <Pill tone="warn">AI summary available</Pill>}
                  {item.follow_ups.length > 0 && (
                    <Pill tone="good">{item.follow_ups.length} follow-up(s)</Pill>
                  )}
                  {detail.recording.audio_purged_at && <Pill tone="neutral">Audio purged</Pill>}
                </div>
                {analysis?.summary && <p className="small">{analysis.summary}</p>}
                {item.agreed_action && (
                  <p className="small">
                    <strong>BDM-confirmed action:</strong> {item.agreed_action}
                    {item.responsible_person ? ` · ${item.responsible_person}` : ""}
                    {item.follow_up_date ? ` · due ${formatShortDate(item.follow_up_date)}` : ""}
                  </p>
                )}
                <div className="button-row">
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    aria-expanded={expanded}
                    aria-controls={`manager-conversation-detail-${item.visit_id}`}
                    onClick={() =>
                      setExpandedConversationId(expanded ? null : item.visit_id)
                    }
                  >
                    {expanded ? "Hide conversation" : "Review conversation"}
                  </button>
                </div>
                {expanded && (
                  <div
                    className="manager-visit-detail"
                    id={`manager-conversation-detail-${item.visit_id}`}
                  >
                    {item.follow_ups.length > 0 && (
                      <>
                        <h4 className="workflow-subhead">Follow-ups saved from this visit</h4>
                        <ul className="manager-followup-list">
                          {item.follow_ups.map((followUp) => (
                            <li key={followUp.id}>
                              <span className="mono small muted">{followUp.commitment_ref}</span>{" "}
                              <strong>{followUp.description}</strong> · due{" "}
                              {formatShortDate(followUp.due_date)}{" "}
                              <Pill tone={dueTone(followUp)}>
                                {followUp.status === "done"
                                  ? "Completed"
                                  : dueStateLabel(followUp.due_state, followUp.days_until_due)}
                              </Pill>
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                    <ConversationDetailCard
                      detail={detail}
                      viewer="manager"
                      heading="Conversation recording, transcript & AI analysis (authorised manager demo view)"
                    />
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

function FieldActivityPanel({
  data,
  loading,
  expandedVisitId,
  setExpandedVisitId,
  onReviewed,
}: {
  data: ManagerSummaryResponse;
  loading: boolean;
  expandedVisitId: number | null;
  setExpandedVisitId: (id: number | null) => void;
  onReviewed: () => void;
}) {
  return (
    <div aria-busy={loading}>
      {loading && (
        <p className="muted small" role="status">
          Updating filtered view…
        </p>
      )}

      <div className="manager-stat-grid" aria-label="Filtered field activity summary">
        <div className="stat-tile">
          <span className="stat-tile-label">Structured visits recorded</span>
          <strong>{formatCount(data.structured_visits_recorded)}</strong>
          <span className="muted small">
            Guided-workflow records in filter. Self-reported; visit recorded ≠ visit verified.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Imported historical visits (self-reported)</span>
          <strong>{formatCount(data.historical_visits_imported_in_scope)}</strong>
          <span className="muted small">
            Imported log entries in filter. Not verified attendance; counted separately and never
            added to the structured total.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Open commitments</span>
          <strong>{formatCount(data.open_commitments.length)}</strong>
          <span className="muted small">
            Open follow-ups with due date in filter; includes overdue commitments.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Overdue commitments</span>
          <strong>{formatCount(data.overdue_commitments.length)}</strong>
          <span className="muted small">
            Subset of open commitments due before {formatShortDate(data.business_date)}.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Outlets needing attention</span>
          <strong>{formatCount(data.outlets_needing_attention.length)}</strong>
          <span className="muted small">
            Outlets with an open commitment overdue or due today in this filter.
          </span>
        </div>
      </div>

      <SectionHeading title="Visit evidence overview (separate signals)" />
      <div className="manager-stat-grid" aria-label="Filtered visit evidence summary">
        <div className="stat-tile">
          <span className="stat-tile-label">Visits with camera photo</span>
          <strong>{formatCount(data.structured_visits_with_photo)}</strong>
          <span className="muted small">
            Photo evidence available (live-camera capture, server stored and hashed). Not proof of attendance.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Visits with location captured</span>
          <strong>{formatCount(data.structured_visits_with_location)}</strong>
          <span className="muted small">
            Single device-reported location reading stored on the visit or an attached photo. No continuous
            tracking.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Simulated owner acknowledged</span>
          <strong>{formatCount(data.structured_visits_simulated_acknowledged)}</strong>
          <span className="muted small">
            OTP matched through the local simulated provider only. Not a real independent acknowledgement.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Owner acknowledged (real provider)</span>
          <strong>{formatCount(data.structured_visits_owner_acknowledged)}</strong>
          <span className="muted small">
            Reserved for a real external OTP provider. The demo currently uses only the simulated provider.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Acknowledgement pending</span>
          <strong>{formatCount(data.structured_visits_pending_acknowledgement)}</strong>
          <span className="muted small">
            OTP was requested but not verified before save. Tracked separately from visit recording.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Duplicate photo warnings</span>
          <strong>{formatCount(data.structured_visits_duplicate_photo_warning)}</strong>
          <span className="muted small">
            Exact or perceptual-hash similarity flag for manager review, not proof of fraud.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Location discrepancies</span>
          <strong>{formatCount(data.structured_visits_location_discrepancy)}</strong>
          <span className="muted small">
            Approximate distance outside configured threshold and usable accuracy; review flag, not proof
            of fraud. GPS cannot distinguish neighbouring outlets sharing a wall.
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Visits requiring review</span>
          <strong>{formatCount(data.structured_visits_requiring_review)}</strong>
          <span className="muted small">
            Has a duplicate or location review flag and has not yet been marked reviewed by a manager.
          </span>
        </div>
      </div>
      <InlineNotice tone="info">
        Evidence signals are reported independently; there is no combined trust score. Photo hashes,
        approximate proximity, duplicate flags and OTP statuses are supporting signals only. A review flag
        is not a fraud finding, and manager review notes do not automatically penalize a BDM.
      </InlineNotice>

      <div className="explain-card">
        <p>
          <strong>Structured visits.</strong> {data.structured_visit_note}
        </p>
        <p>
          <strong>Filter date rule.</strong> {data.filter_note}
        </p>
        <p>
          <strong>Outlets needing attention.</strong> {data.attention_definition}
        </p>
      </div>

      <SectionHeading title="Newly recorded visits by outcome" />
      <div className="card">
        <p className="muted small card-intro">
          Share denominator: {formatCount(data.structured_visits_recorded)} structured visits
          recorded in the selected filters.
          {data.structured_visits_recorded === 0
            ? " No structured visits are recorded in this filter, so shares are not defined."
            : " Shares are rounded to one decimal place and may not total exactly 100%."}
        </p>
        <ul className="outcome-list">
          {data.structured_visits_by_outcome.map((item) => (
            <li key={item.outcome} className="outcome-row">
              <div className="outcome-label">
                <span>{item.label}</span>
                <span className="muted small">outcome of structured visit recorded</span>
              </div>
              <div className="outcome-values">
                <strong>{formatCount(item.count)}</strong>
                <span className="muted small">
                  {item.share_pct === null ? "—" : `${item.share_pct.toFixed(1)}%`}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <SectionHeading
        title="Structured visits recorded"
        count={data.structured_visits_recorded}
      />
      <p className="muted small section-intro">
        New records saved through the guided workflow. Imported historical visits are not listed
        here and are counted separately above. Select a visit to see what was agreed and its
        evidence signals.
      </p>
      {data.structured_visits.length === 0 ? (
        <EmptyState title="No structured visits recorded in these filters">
          Adjust the BDM, territory or date filters, or record a visit through an outlet brief.
        </EmptyState>
      ) : (
        <>
          {data.structured_visits_truncated && (
            <InlineNotice tone="info">
              Showing the {data.structured_visits_returned} most recent of{" "}
              {formatCount(data.structured_visits_recorded)} structured visits in this filter.
            </InlineNotice>
          )}
          <div className="card-list">
            {data.structured_visits.map((visit) => {
              const expanded = expandedVisitId === visit.visit_id;
              return (
                <article className="card manager-visit-card" key={visit.visit_id}>
                  <div className="followup-head">
                    <div>
                      <span className="mono small muted">
                        {visit.visit_ref} · {formatShortDate(visit.visit_date)}
                      </span>
                      <h3>{visit.outlet_display_name}</h3>
                    </div>
                    <Pill tone={outcomeTone(visit.outcome)}>{visit.outcome_label}</Pill>
                  </div>
                  <p className="followup-meta">
                    <span className="mono muted">{visit.outlet_code}</span>
                    {visit.town ? ` · ${visit.town}` : ""}
                  </p>
                  <p className="muted small">
                    {visit.bdm_name} ({visit.bdm_code}) · {visit.territory ?? "Unmatched territory"}
                  </p>
                  <div className="chip-row manager-visit-chips">
                    <Pill tone={visit.requires_review ? "bad" : visit.review_status === "reviewed_concern" ? "warn" : "neutral"}>
                      {visit.requires_review ? "Needs review" : REVIEW_LABELS[visit.review_status] ?? visit.review_status}
                    </Pill>
                    <Pill tone={visit.has_photo_evidence ? "good" : "neutral"}>
                      {visit.photo_count > 0 ? `${visit.photo_count} photo${visit.photo_count === 1 ? "" : "s"}` : "No photo"}
                    </Pill>
                    {visit.has_location_evidence && <Pill tone="info">Location captured</Pill>}
                    <Pill
                      tone={
                        visit.acknowledgement_status === "simulated_acknowledged" ||
                        visit.acknowledgement_status === "owner_acknowledged"
                          ? "good"
                          : visit.acknowledgement_status === "pending"
                            ? "warn"
                            : "neutral"
                      }
                    >
                      {ACK_LABELS[visit.acknowledgement_status] ?? visit.acknowledgement_status}
                    </Pill>
                    {visit.duplicate_photo_warning && <Pill tone="bad">Duplicate photo flag</Pill>}
                    {visit.location_discrepancy && <Pill tone="bad">Location discrepancy</Pill>}
                  </div>
                  {visit.agreed_action && (
                    <p className="small">
                      <strong>Agreed action:</strong> {visit.agreed_action}
                      {visit.responsible_person ? ` · ${visit.responsible_person}` : ""}
                    </p>
                  )}
                  <div className="button-row">
                    <button
                      type="button"
                      className="btn btn-secondary btn-small"
                      aria-expanded={expanded}
                      aria-controls={`manager-visit-detail-${visit.visit_id}`}
                      onClick={() =>
                        setExpandedVisitId(expanded ? null : visit.visit_id)
                      }
                    >
                      {expanded ? "Hide visit details" : "View visit details"}
                    </button>
                  </div>
                  {expanded && (
                    <div
                      className="manager-visit-detail"
                      id={`manager-visit-detail-${visit.visit_id}`}
                    >
                      <p className="muted small">
                        {visit.source_label}. Saved {formatTimestamp(visit.created_at)} (system
                        clock).
                      </p>
                      <dl className="workflow-summary-grid">
                        <div>
                          <dt>Outcome</dt>
                          <dd>{visit.outcome_label}</dd>
                        </div>
                        <div>
                          <dt>Blocker</dt>
                          <dd>{visit.blocker ?? <span className="muted">Not recorded</span>}</dd>
                        </div>
                        <div>
                          <dt>Order interest (not a fulfilled order)</dt>
                          <dd>
                            {visit.order_interest_label ?? (
                              <span className="muted">Not recorded</span>
                            )}
                          </dd>
                        </div>
                        <div>
                          <dt>Collection discussion (not verified payment)</dt>
                          <dd>
                            {visit.collection_discussion_label ?? (
                              <span className="muted">Not recorded</span>
                            )}
                          </dd>
                        </div>
                        {visit.collection_note && (
                          <div className="workflow-summary-wide">
                            <dt>Collection discussion note</dt>
                            <dd>{visit.collection_note}</dd>
                          </div>
                        )}
                        <div className="workflow-summary-wide">
                          <dt>Agreed action</dt>
                          <dd>
                            {visit.agreed_action ?? (
                              <span className="muted">Not recorded</span>
                            )}
                          </dd>
                        </div>
                        <div>
                          <dt>Responsible person</dt>
                          <dd>
                            {visit.responsible_person ?? (
                              <span className="muted">Not recorded</span>
                            )}
                          </dd>
                        </div>
                        <div>
                          <dt>Follow-up date</dt>
                          <dd>
                            {visit.follow_up_date ? (
                              formatShortDate(visit.follow_up_date)
                            ) : (
                              <span className="muted">Not recorded</span>
                            )}
                          </dd>
                        </div>
                        {visit.outcome_note && (
                          <div className="workflow-summary-wide">
                            <dt>Conversation / visit note</dt>
                            <dd>{visit.outcome_note}</dd>
                          </div>
                        )}
                        <div>
                          <dt>Shopkeeper acknowledgement</dt>
                          <dd>
                            {visit.acknowledgement_label}
                            {visit.acknowledgement_note ? ` — ${visit.acknowledgement_note}` : ""}
                          </dd>
                        </div>
                        <div>
                          <dt>Evidence summary</dt>
                          <dd>
                            {visit.photo_count} photo{visit.photo_count === 1 ? "" : "s"} ·{" "}
                            {visit.has_location_evidence ? "location captured" : "no location captured"}
                            {visit.duplicate_photo_warning ? " · duplicate photo flag" : ""}
                            {visit.location_discrepancy ? " · location discrepancy" : ""}
                          </dd>
                        </div>
                        {visit.missing_photo_reason && (
                          <div className="workflow-summary-wide">
                            <dt>Missing photo reason</dt>
                            <dd>{visit.missing_photo_reason}</dd>
                          </div>
                        )}
                        {visit.missing_location_reason && (
                          <div className="workflow-summary-wide">
                            <dt>Missing location reason</dt>
                            <dd>{visit.missing_location_reason}</dd>
                          </div>
                        )}
                        <div>
                          <dt>Manager review</dt>
                          <dd>
                            {visit.review_status_label}
                            {visit.reviewed_at ? ` · ${formatTimestamp(visit.reviewed_at)}` : ""}
                          </dd>
                        </div>
                        {visit.review_note && (
                          <div className="workflow-summary-wide">
                            <dt>Manager review note</dt>
                            <dd>{visit.review_note}</dd>
                          </div>
                        )}
                      </dl>

                      <EvidencePhotoCards
                        photos={visit.photos}
                        manager
                        heading="Camera photo evidence (authorised manager view)"
                      />
                      {visit.photos.length === 0 && (
                        <p className="muted small">
                          No camera photo evidence attached to this visit.
                          {visit.missing_photo_reason ? ` Recorded reason: ${visit.missing_photo_reason}` : ""}
                        </p>
                      )}

                      {visit.follow_ups.length > 0 && (
                        <>
                          <h4 className="workflow-subhead">Follow-ups created from this visit</h4>
                          <ul className="manager-followup-list">
                            {visit.follow_ups.map((item) => (
                              <li key={item.id}>
                                <span className="mono small muted">{item.commitment_ref}</span>{" "}
                                <strong>{item.description}</strong> · due{" "}
                                {formatShortDate(item.due_date)}{" "}
                                <Pill tone={dueTone(item)}>
                                  {item.status === "done"
                                    ? "Completed"
                                    : dueStateLabel(item.due_state, item.days_until_due)}
                                </Pill>
                              </li>
                            ))}
                          </ul>
                        </>
                      )}

                      <div className="manager-evidence-block">
                        <VisitEvidenceList
                          evidence={visit.evidence}
                          heading="Evidence signals (listed separately)"
                        />
                      </div>
                      <ManagerReviewForm visit={visit} onReviewed={onReviewed} />
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </>
      )}

      <SectionHeading title="Overdue commitments" count={data.overdue_commitments.length} />
      <p className="muted small section-intro">
        Open commitments with a due date before {formatShortDate(data.business_date)} within the
        selected filters. These are also included in Open commitments below.
      </p>
      {data.overdue_commitments.length === 0 ? (
        <EmptyState title="No overdue commitments in these filters">
          No open commitment has a due date before the demo business date in this scope.
        </EmptyState>
      ) : (
        <div className="card-list">
          {data.overdue_commitments.map((item) => (
            <ManagerCommitmentCard key={item.id} item={item} />
          ))}
        </div>
      )}

      <SectionHeading title="Open commitments" count={data.open_commitments.length} />
      <p className="muted small section-intro">
        All open follow-up commitments with a due date in the selected filters, including overdue
        items. Completed commitments are excluded. Counts describe recorded commitments, not visit
        verification.
      </p>
      {data.open_commitments.length === 0 ? (
        <EmptyState title="No open commitments in these filters">
          No open follow-up commitment has a due date in this scope and date range. Record a guided
          visit with an agreed action and follow-up date to create one.
        </EmptyState>
      ) : (
        <div className="card-list">
          {data.open_commitments.map((item) => (
            <ManagerCommitmentCard key={item.id} item={item} />
          ))}
        </div>
      )}

      <SectionHeading
        title="Outlets needing attention"
        count={data.outlets_needing_attention.length}
      />
      <p className="muted small section-intro">{data.attention_definition}</p>
      {data.outlets_needing_attention.length === 0 ? (
        <EmptyState title="No outlets need attention in these filters">
          No outlet has an open commitment overdue or due today in this scope.
        </EmptyState>
      ) : (
        <div className="card-list">
          {data.outlets_needing_attention.map((item) => (
            <article className="card manager-attention-card" key={item.outlet_code}>
              <div className="followup-head">
                <div>
                  <span className="mono small muted">{item.outlet_code}</span>
                  <h3>{item.outlet_display_name}</h3>
                </div>
                <div className="chip-row">
                  {item.overdue_commitments > 0 && (
                    <Pill tone="bad">{item.overdue_commitments} overdue</Pill>
                  )}
                  {item.due_today_commitments > 0 && (
                    <Pill tone="warn">{item.due_today_commitments} due today</Pill>
                  )}
                </div>
              </div>
              <p className="followup-meta">
                {item.town ? `${item.town} · ` : ""}
                {item.bdm_name} ({item.bdm_code}) · {item.territory ?? "Unmatched territory"}
              </p>
              <p className="muted small">
                {item.open_commitments} open commitment
                {item.open_commitments === 1 ? "" : "s"} in filter · Earliest due{" "}
                {formatShortDate(item.earliest_due_date)}
              </p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

function ManagerCommitmentCard({ item }: { item: CommitmentItem }) {
  return (
    <article className={`card manager-commitment-card ${item.status === "done" ? "followup-done" : ""}`}>
      <div className="followup-head">
        <div>
          <span className="mono small muted">{item.commitment_ref}</span>
          <h3>{item.description}</h3>
        </div>
        <Pill tone={dueTone(item)}>
          {item.status === "done"
            ? "Completed"
            : dueStateLabel(item.due_state, item.days_until_due)}
        </Pill>
      </div>
      <p className="followup-meta">
        {item.outlet_display_name} <span className="muted">· {item.outlet_code}</span>
      </p>
      <p className="muted small">
        {item.bdm_name ?? item.bdm_code} ({item.bdm_code}) · {item.territory ?? "Unmatched territory"}
        {" · "}Due {formatShortDate(item.due_date)}
        {item.responsible_person ? ` · Responsible: ${item.responsible_person}` : ""}
        {item.source_visit_ref ? ` · Originating visit ${item.source_visit_ref}` : ""}
      </p>
      {item.rescheduled_at && item.previous_due_date && (
        <p className="followup-reschedule small">
          Rescheduled from {formatShortDate(item.previous_due_date)}
          {item.reschedule_reason ? ` — “${item.reschedule_reason}”` : ""}
        </p>
      )}
    </article>
  );
}

function ManagerReviewForm({
  visit,
  onReviewed,
}: {
  visit: ManagerVisitItem;
  onReviewed: () => void;
}) {
  const [status, setStatus] = useState<"reviewed_ok" | "reviewed_concern">(
    visit.review_status === "reviewed_concern" ? "reviewed_concern" : "reviewed_ok",
  );
  const [note, setNote] = useState(visit.review_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  async function submitReview(event: React.FormEvent) {
    event.preventDefault();
    if (note.trim().length < 3) {
      setError("Add a short manager review note (at least 3 characters).");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const response = await api.reviewManagerVisit(visit.visit_id, {
        review_status: status,
        review_note: note.trim(),
      });
      setMessage(response.message);
      onReviewed();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not save the manager review note.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="manager-review-form" onSubmit={submitReview}>
      <h4 className="workflow-subhead">Manager review note</h4>
      <p className="muted small">
        Record a manual review outcome. Review notes are displayed as manager context only and do not
        automatically penalize the BDM. Review flags are prompts, not proof of fraud.
      </p>
      <div className="form-row">
        <label className="form-label" htmlFor={`review-status-${visit.visit_id}`}>
          Review status
        </label>
        <select
          id={`review-status-${visit.visit_id}`}
          className="input"
          value={status}
          onChange={(event) =>
            setStatus(event.target.value as "reviewed_ok" | "reviewed_concern")
          }
          disabled={busy}
        >
          <option value="reviewed_ok">Reviewed — no follow-up noted</option>
          <option value="reviewed_concern">Reviewed — follow-up noted</option>
        </select>
      </div>
      <div className="form-row">
        <label className="form-label" htmlFor={`review-note-${visit.visit_id}`}>
          Review note <span className="required">Required</span>
        </label>
        <textarea
          id={`review-note-${visit.visit_id}`}
          className="input textarea"
          rows={2}
          maxLength={1000}
          placeholder="e.g. Checked duplicate flag; same display photo confirmed as accidental reuse."
          value={note}
          onChange={(event) => setNote(event.target.value)}
          disabled={busy}
        />
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {message && (
        <p className="small" role="status">
          {message}
        </p>
      )}
      <div className="button-row">
        <button type="submit" className="btn btn-primary btn-small" disabled={busy}>
          {busy ? "Saving review…" : "Save manager review"}
        </button>
      </div>
    </form>
  );
}

function QualityPanel({
  data,
  showAllDuplicates,
  setShowAllDuplicates,
  showIssueLog,
  setShowIssueLog,
}: {
  data: ManagerSummaryResponse;
  showAllDuplicates: boolean;
  setShowAllDuplicates: (value: boolean) => void;
  showIssueLog: boolean;
  setShowIssueLog: (value: boolean) => void;
}) {
  const quality = data.data_quality;
  const { counts, missing } = quality;
  const duplicates = showAllDuplicates
    ? quality.suspected_duplicates
    : quality.suspected_duplicates.slice(0, 8);

  return (
    <>
      <SectionHeading title="Dataset counts" />
      <div className="stat-grid">
        <div className="stat-tile">
          <span className="stat-tile-label">Outlets</span>
          <strong>{formatCount(counts.total_outlets)}</strong>
          <span className="muted small">
            {formatCount(counts.assigned_outlets)} assigned · {formatCount(counts.unassigned_outlets)} unassigned
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Recorded billing coverage</span>
          <strong>{formatCount(counts.outlets_with_recorded_billing)}</strong>
          <span className="muted small">
            {formatCount(counts.outlets_without_recorded_billing)} outlets with no recorded billing
          </span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Monthly billing rows</span>
          <strong>{formatCount(counts.billing_rows)}</strong>
          <span className="muted small">Missing months are not zero-filled</span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Historical imported visits</span>
          <strong>{formatCount(counts.historical_visits)}</strong>
          <span className="muted small">Unverified, self-reported log rows</span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Demo app visits</span>
          <strong>{formatCount(counts.app_visits)}</strong>
          <span className="muted small">User-entered, persisted separately</span>
        </div>
        <div className="stat-tile">
          <span className="stat-tile-label">Suspected duplicate outlets</span>
          <strong>{formatCount(counts.suspected_duplicate_outlets)}</strong>
          <span className="muted small">Flagged, not merged</span>
        </div>
      </div>

      <SectionHeading title="Missing or unusable source values" />
      <p className="muted small section-intro">
        Counts below are preserved as missing or flagged. Normalizers never invent values to hide gaps.
      </p>
      <div className="card missing-grid">
        <MissingRow label="Outlets with blank name" value={missing.missing_outlet_names} />
        <MissingRow label="Outlets without a usable phone" value={missing.outlets_without_usable_phone} />
        <MissingRow label="Outlets missing or with invalid coordinates" value={missing.outlets_missing_coordinates} />
        <MissingRow label="Outlets with unknown/blank master status" value={missing.outlets_status_unknown} />
        <MissingRow label="Outlets with unknown/blank credit terms" value={missing.outlets_credit_terms_unknown} />
        <MissingRow label="BDMs without a usable phone" value={missing.bdms_without_usable_phone} />
        <MissingRow label="Imported visits without check-in time" value={missing.visits_without_check_in} />
        <MissingRow label="Imported visits without duration" value={missing.visits_without_duration} />
        <MissingRow label="Imported visits without purpose" value={missing.visits_without_purpose} />
        <MissingRow label="Imported visits without remarks" value={missing.visits_without_remarks} />
      </div>

      <SectionHeading title="Unassigned outlets" count={quality.unassigned_outlets.length} />
      <div className="card">
        <p className="card-intro">{quality.unassigned_town_note}</p>
        {quality.unassigned_outlets.length === 0 ? (
          <p className="muted small">
            Every outlet in the current file maps to a normalized town owned by exactly one BDM.
          </p>
        ) : (
          <ul className="plain-list">
            {quality.unassigned_outlets.map((item) => (
              <li key={item.outlet_code}>
                <strong>{item.display_name}</strong> <span className="mono muted">{item.outlet_code}</span> · town
                source “{item.town_raw}” → {item.town ?? "unmatched"} · {item.territory_status}
              </li>
            ))}
          </ul>
        )}
      </div>

      <SectionHeading title="Suspected duplicates" count={quality.suspected_duplicates.length} />
      <p className="muted small section-intro">
        Flagged when outlets share a normalized town, base name (ignoring a trailing “- Branch”) and at least one of:
        normalized phone, exact coordinates, or owner name plus onboarding date. These records remain separate.
      </p>
      <div className="card">
        {quality.suspected_duplicates.length === 0 ? (
          <p className="muted small">No suspected duplicates flagged.</p>
        ) : (
          <>
            <div className="duplicate-list">
              {duplicates.map((item) => (
                <div className="duplicate-row" key={item.outlet_code}>
                  <div className="duplicate-head">
                    <strong>{item.display_name}</strong>
                    <span className="mono muted">{item.outlet_code}</span>
                  </div>
                  <p className="small">
                    Possible duplicate of <strong className="mono">{item.possible_duplicate_of}</strong>
                    {item.town ? ` · ${item.town}` : ""}
                    {item.assigned_bdm_code ? ` · ${item.assigned_bdm_code}` : ""}
                  </p>
                  <div className="chip-row">
                    {item.evidence.map((evidence) => (
                      <Pill key={evidence} tone="warn">
                        {evidence}
                      </Pill>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            {quality.suspected_duplicates.length > 8 && (
              <button
                type="button"
                className="btn btn-secondary btn-small"
                onClick={() => setShowAllDuplicates(!showAllDuplicates)}
              >
                {showAllDuplicates
                  ? "Show fewer"
                  : `Show all ${quality.suspected_duplicates.length} suspected duplicates`}
              </button>
            )}
          </>
        )}
      </div>

      <SectionHeading title="Import issue log" count={quality.import_issue_count} />
      <div className="card">
        <div className="chip-row">
          {Object.entries(quality.issue_counts_by_severity).map(([severity, count]) => (
            <Pill key={severity} tone={severity === "error" ? "bad" : severity === "warning" ? "warn" : "info"}>
              {severity}: {count}
            </Pill>
          ))}
        </div>
        <div className="issue-category-list">
          {Object.entries(quality.issue_counts_by_category).map(([category, count]) => (
            <div key={category}>
              <span className="mono small">{category}</span>
              <strong>{count}</strong>
            </div>
          ))}
        </div>
        <p className="muted small">
          Issues from the latest import run only. Warnings and info items are retained in the database for audit;
          conflicting duplicates keep the first row and skip later conflicting rows.
        </p>
        {quality.issues.length > 0 && (
          <>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              onClick={() => setShowIssueLog(!showIssueLog)}
            >
              {showIssueLog ? "Hide issue details" : `Show issue details (${quality.issues.length})`}
            </button>
            {showIssueLog && (
              <ul className="issue-list">
                {quality.issues.map((issue, index) => (
                  <li key={`${issue.entity_id}-${issue.category}-${index}`}>
                    <div className="issue-head">
                      <Pill tone={issue.severity === "error" ? "bad" : issue.severity === "warning" ? "warn" : "info"}>
                        {issue.severity}
                      </Pill>
                      <span className="mono small">{issue.category}</span>
                      <span className="muted small">
                        {issue.entity}: {issue.entity_id}
                      </span>
                    </div>
                    <p className="small">{issue.detail}</p>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>

      <InlineNotice tone="info">
        <strong>Data coverage note.</strong> Latest reporting month is derived from actual billing rows (
        {formatMonth(quality.latest_reporting_month)}); latest imported visit is {formatShortDate(quality.latest_visit_date)}.
        The demo business date is set to the day after the data snapshot ({formatShortDate(quality.business_date)}) so
        “recent” priority rules remain meaningful, and is labelled throughout the app.
      </InlineNotice>
    </>
  );
}

function MissingRow({ label, value }: { label: string; value: number }) {
  return (
    <div className="missing-row">
      <span>{label}</span>
      <strong>{formatCount(value)}</strong>
    </div>
  );
}
