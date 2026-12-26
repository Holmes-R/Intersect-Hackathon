import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { BdmSummary, BootstrapResponse, ManagerSummaryResponse } from "../types";
import { formatCount, formatMonth, formatShortDate } from "../utils";
import { ErrorBlock, InlineNotice, LoadingBlock, Pill, SectionHeading } from "../components/States";
import { ShieldIcon } from "../components/Icons";

type ManagerTab = "territories" | "quality";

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
  const [tab, setTab] = useState<ManagerTab>("territories");
  const [showAllDuplicates, setShowAllDuplicates] = useState(false);
  const [showIssueLog, setShowIssueLog] = useState(false);

  const reload = useCallback(() => {
    setReloadKey((key) => key + 1);
    refreshBootstrap();
  }, [refreshBootstrap]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .managerSummary(controller.signal)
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
  }, [reloadKey]);

  return (
    <div className="page page-manager">
      <section className="hero-card hero-compact">
        <div className="hero-topline">
          <span className="eyebrow">Manager view · shared demo screen</span>
          <button type="button" className="hero-refresh" onClick={reload} disabled={loading}>
            {loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>
        <h1>Territories & data quality</h1>
        <p>
          Read-only overview of all {bootstrap.counts.bdms} territories, imported data coverage and flagged data
          issues. This screen is not scoped to one BDM; it is a demo-only shared view.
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
            <span className="stat-label">demo visits recorded</span>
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

      <div className="segmented" role="tablist" aria-label="Manager sections">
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

      {error ? <ErrorBlock error={error} onRetry={reload} /> : null}
      {!error && loading && !data && <LoadingBlock label="Loading manager summary…" />}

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
                    Demo visits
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
              Demo app visits are new entries created in this application and stored separately in the persistent
              database. Re-importing the unchanged dataset never deletes them.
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
