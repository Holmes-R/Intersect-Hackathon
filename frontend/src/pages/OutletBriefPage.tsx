import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api";
import type {
  BdmSummary,
  BootstrapResponse,
  CommitmentItem,
  OutletBriefResponse,
} from "../types";
import {
  accessBasisLabel,
  billingStateLabel,
  formatCount,
  formatInr,
  formatMonth,
  formatPhone,
  formatShortDate,
  formatTimestamp,
  outcomeLabel,
  phoneStatusLabel,
  statusTone,
} from "../utils";
import { FollowUpCard } from "../components/FollowUpCard";
import { SuggestionReasonList } from "../components/SuggestionReason";
import { VisitWorkflow } from "../components/VisitWorkflow";
import {
  EmptyState,
  ErrorBlock,
  Field,
  InlineNotice,
  LoadingBlock,
  Pill,
  SectionHeading,
} from "../components/States";
import { AlertIcon, BackIcon, ShieldIcon } from "../components/Icons";

export function OutletBriefPage({
  bootstrap,
  bdm,
  refreshBootstrap,
}: {
  bootstrap: BootstrapResponse;
  bdm: BdmSummary;
  refreshBootstrap: () => void;
}) {
  const { outletCode = "" } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState<OutletBriefResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [showAllHistory, setShowAllHistory] = useState(false);

  useEffect(() => {
    setData(null);
    setShowAllHistory(false);
  }, [outletCode, bdm.bdm_code]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .outletBrief(outletCode, controller.signal)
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
  }, [outletCode, bdm.bdm_code, reloadKey]);

  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  const openCommitments = useMemo(
    () => (data ? data.commitments.filter((item) => item.status === "open") : []),
    [data],
  );

  if (loading && !data) {
    return (
      <div className="page">
        <BackLink />
        <LoadingBlock label="Loading outlet brief…" />
      </div>
    );
  }

  if (error && !data) {
    const notFound = error instanceof ApiError && error.status === 404;
    return (
      <div className="page">
        <BackLink />
        {notFound ? (
          <div className="state-block state-empty">
            <div>
              <strong>Outlet not available in your demo scope</strong>
              <p>
                This outlet is not in {bdm.name}&apos;s assigned territory and you have no recorded visit or
                follow-up for it. Switch to the outlet&apos;s territory BDM to view its brief.
              </p>
              <button type="button" className="btn btn-secondary btn-small" onClick={() => navigate("/today")}>
                Back to My Day
              </button>
            </div>
          </div>
        ) : (
          <ErrorBlock error={error} onRetry={reload} />
        )}
      </div>
    );
  }

  if (!data) return null;

  const { outlet, billing } = data;
  const visibleHistory = showAllHistory ? data.historical_visits : data.historical_visits.slice(0, 5);
  const completedFollowUpsHere = data.commitments.filter((item) => item.status === "done");
  const openNewVisitIds = new Set(data.open_commitments_from_new_visits.map((item) => item.id));
  const otherFollowUps = [
    ...openCommitments.filter((item) => !openNewVisitIds.has(item.id)),
    ...completedFollowUpsHere,
  ];
  const comparison = data.unit_comparison;
  const maxComparisonUnits = Math.max(
    comparison?.earlier_units ?? 0,
    comparison?.later_units ?? 0,
    1,
  );
  const hasRawDiff =
    (outlet.town && outlet.town_raw.trim() && outlet.town.toLowerCase() !== outlet.town_raw.trim().toLowerCase()) ||
    (outlet.status && outlet.status_raw.trim() && outlet.status.toLowerCase() !== outlet.status_raw.trim().toLowerCase());

  return (
    <div className="page page-brief">
      <BackLink />

      {data && error ? (
        <InlineNotice tone="warn">
          <strong>Could not refresh this brief.</strong>{" "}
          {error instanceof ApiError ? error.detail : "Please try again."}{" "}
          <button type="button" className="link-button" onClick={reload}>
            Retry
          </button>
        </InlineNotice>
      ) : null}

      <section className="hero-card brief-hero">
        <div className="hero-topline">
          <span className="mono hero-code">{outlet.outlet_code}</span>
          <span className="hero-date">{formatShortDate(data.business_date)}</span>
        </div>
        <h1>{outlet.display_name}</h1>
        <p>
          {outlet.outlet_type} · {outlet.town ?? "Unassigned town"}
        </p>
        <div className="brief-contact-row">
          <div>
            <span className="basis-label">Owner</span>
            <strong>{outlet.owner_name || "Not recorded"}</strong>
          </div>
          <div>
            <span className="basis-label">Contact</span>
            {outlet.phone_status === "valid" && outlet.phone ? (
              <a href={`tel:${outlet.phone}`} className="brief-phone-link">
                {outlet.phone}
              </a>
            ) : (
              <span>{formatPhone(outlet.phone, outlet.phone_status, outlet.phone_raw)}</span>
            )}
          </div>
        </div>
        <details className="basis-details">
          <summary>Planning date &amp; billing period</summary>
          <div className="basis-grid brief-basis" aria-label="Dates and reporting period">
            <div className="basis-item">
              <span className="basis-label">Demo business date (planning clock)</span>
              <strong>{formatShortDate(data.business_date)}</strong>
              <span className="basis-note">
                New visits and follow-up due dates use this demo date, not the wall clock.
              </span>
            </div>
            <div className="basis-item">
              <span className="basis-label">Reporting period for billing insights</span>
              <strong>{data.reporting_period_label}</strong>
              <span className="basis-note">
                Latest dataset reporting month: {formatMonth(data.latest_reporting_month)}
                {data.data_as_of ? ` · data as of ${formatShortDate(data.data_as_of)}` : ""}.
              </span>
            </div>
          </div>
          {data.business_date_notice && <p>{data.business_date_notice}</p>}
        </details>
        <div className="chip-row chip-row-hero">
          {outlet.status ? (
            <Pill tone={statusTone(outlet.status)}>{outlet.status}</Pill>
          ) : (
            <Pill tone="neutral">Status unknown</Pill>
          )}
          {outlet.phone_status !== "valid" && (
            <Pill tone={outlet.phone_status === "missing" ? "warn" : "neutral"}>
              {formatPhone(outlet.phone, outlet.phone_status, outlet.phone_raw)}
            </Pill>
          )}
          {outlet.possible_duplicate_of && (
            <Pill tone="warn">Possible duplicate of {outlet.possible_duplicate_of}</Pill>
          )}
        </div>
        {data.access_basis !== "territory" && (
          <div className="hero-callout">
            <AlertIcon width={17} height={17} />
            <span>{accessBasisLabel(data.access_basis)}</span>
          </div>
        )}
      </section>

      <nav className="section-shortcuts" aria-label="Outlet sections">
        <a className="btn btn-primary btn-small" href="#visit-workflow">Record visit</a>
        <a className="btn btn-secondary btn-small" href="#outlet-followups">Follow-ups</a>
        <a className="btn btn-secondary btn-small" href="#outlet-billing">Billing</a>
        <a className="btn btn-secondary btn-small" href="#outlet-history">Visit history</a>
      </nav>

      <VisitWorkflow
        key={`${bdm.bdm_code}:${outlet.outlet_code}`}
        data={data}
        bdm={bdm}
        onSaved={() => {
          refreshBootstrap();
          reload();
        }}
      />

      {data.suggestion_context && (
        <section className="section" aria-labelledby="why-heading">
          <SectionHeading
            title="Why this outlet is suggested"
            action={
              data.suggestion_context.is_suggested ? (
                <Pill tone={data.suggestion_context.is_reactivation ? "accent" : "info"}>
                  {data.suggestion_context.is_reactivation ? "Reactivation" : "Follow-up"} ·{" "}
                  {data.suggestion_context.priority_score} pts
                </Pill>
              ) : (
                <Pill tone="neutral">No active rule</Pill>
              )
            }
          />
          <div className="card suggestion-context-card" id="why-heading">
            <p className="muted small card-intro">
              {data.suggestion_context.summary} Rules are deterministic and configurable in My Day —
              not machine learning.{" "}
              {data.suggestion_context.in_plan && "This outlet is in today’s plan. "}
              {data.suggestion_context.dismissed &&
                "This suggestion was dismissed by the BDM, so it is hidden from My Day suggestions. "}
              <Link to="/today" className="text-link">
                Adjust rules in My Day
              </Link>
              .
            </p>
            {data.suggestion_context.reasons.length > 0 ? (
              <SuggestionReasonList reasons={data.suggestion_context.reasons} />
            ) : (
              <p className="muted small">
                No active suggestion rule currently flags this outlet. The facts below are still shown
                for the visit.
              </p>
            )}
          </div>
        </section>
      )}

      <section className="section" aria-labelledby="latest-visit-heading">
        <SectionHeading
          title="Latest recorded visit"
          action={<Pill tone="neutral">Recorded history · not verified attendance</Pill>}
        />
        {data.latest_recorded_visit ? (
          <article className="card latest-visit-card" id="latest-visit-heading">
            <div className="visit-head">
              <div>
                <span className="mono small muted">{data.latest_recorded_visit.visit_ref}</span>
                <h3>{formatShortDate(data.latest_recorded_visit.visit_date)}</h3>
              </div>
              <Pill
                tone={
                  data.latest_recorded_visit.record_type === "historical_import"
                    ? "neutral"
                    : "accent"
                }
              >
                {data.latest_recorded_visit.record_type === "historical_import"
                  ? "Historical import"
                  : "Demo app entry"}
              </Pill>
            </div>
            <p className="latest-visit-source">
              <strong>Source:</strong> {data.latest_recorded_visit.source_label}
            </p>
            <div className="visit-facts">
              {data.latest_recorded_visit.check_in && (
                <span>
                  <strong>Check-in:</strong> {data.latest_recorded_visit.check_in}
                </span>
              )}
              {data.latest_recorded_visit.duration_minutes !== null && (
                <span>
                  <strong>Duration:</strong> {data.latest_recorded_visit.duration_minutes} mins
                </span>
              )}
              {data.latest_recorded_visit.purpose && (
                <span>
                  <strong>Purpose:</strong> {data.latest_recorded_visit.purpose}
                </span>
              )}
            </div>
            {data.latest_recorded_visit.remarks && (
              <p className="visit-note">{data.latest_recorded_visit.remarks}</p>
            )}
            <p className="muted small">{data.latest_recorded_visit.note}</p>
            <p className="muted small">
              Latest by recorded visit date among stored visits for this outlet. Imported historical
              records are self-reported log entries and are not proof of attendance.
            </p>
          </article>
        ) : (
          <EmptyState title="No recorded visit on file">
            No imported historical visit or demo app visit is recorded for this outlet.
          </EmptyState>
        )}
      </section>

      <section id="outlet-followups" className="section" aria-labelledby="new-commitments-heading">
        <SectionHeading
          title="Open commitments from new visits"
          count={data.open_commitments_from_new_visits.length}
        />
        <p id="new-commitments-heading" className="muted small section-intro">
          Open follow-ups created while logging a visit outcome in this demo app. They are separate
          from imported historical visits and use the demo business calendar.
        </p>
        {data.open_commitments_from_new_visits.length === 0 ? (
          <EmptyState title="No open commitments from new visits">
            When you log a visit and add a promise or next step, it appears here with its due date.
          </EmptyState>
        ) : (
          <div className="card-list">
            {data.open_commitments_from_new_visits.map((item) => (
              <FollowUpCard
                key={item.id}
                item={item}
                businessDate={data.business_date}
                onChanged={reload}
                showOutletLink={false}
              />
            ))}
          </div>
        )}
      </section>

      <section className="section" aria-labelledby="context-heading">
        <SectionHeading title="Conversation context" />
        <div className="card context-card">
          <p className="muted small card-intro">
            Deterministic prompts derived only from stored records. No generative AI, external data or debt
            calculation is used.
          </p>
          <ul id="context-heading" className="context-list">
            {data.conversation_context.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        </div>
      </section>

      <section id="outlet-billing" className="section" aria-labelledby="billing-heading">
        <SectionHeading
          title="Recorded billing & unit trend"
          action={
            <span className="muted small">
              {data.reporting_period_label} · latest: {formatMonth(billing.latest_reporting_month)}
            </span>
          }
        />
        <div className="card">
          <InlineNotice tone="info">{billing.notice}</InlineNotice>

          {comparison && (
            <div className={`unit-compare unit-compare-${comparison.state}`} aria-label="Month-over-month unit comparison">
              <div className="unit-compare-head">
                <div>
                  <span className="basis-label">Month-over-month recorded units</span>
                  <strong>{comparison.headline}</strong>
                </div>
                <Pill
                  tone={
                    comparison.state === "decline" ||
                    comparison.state === "not_comparable_missing_month" ||
                    comparison.state === "not_comparable_zero_baseline"
                      ? "warn"
                      : comparison.state === "increase"
                        ? "good"
                        : "neutral"
                  }
                >
                  {comparisonStateLabel(comparison.state)}
                </Pill>
              </div>
              <p className="small">{comparison.explanation}</p>
              {(comparison.earlier_units !== null || comparison.later_units !== null) && (
                <div className="unit-compare-bars">
                  <div className="unit-bar-row">
                    <span className="unit-bar-month">{formatMonth(comparison.earlier_month)}</span>
                    <span className="unit-bar-track" aria-hidden="true">
                      <span
                        className="unit-bar-fill unit-bar-earlier"
                        style={{
                          width: `${Math.round(((comparison.earlier_units ?? 0) / maxComparisonUnits) * 100)}%`,
                        }}
                      />
                    </span>
                    <strong>
                      {comparison.earlier_units === null
                        ? "No row"
                        : `${formatCount(comparison.earlier_units)} units`}
                    </strong>
                  </div>
                  <div className="unit-bar-row">
                    <span className="unit-bar-month">{formatMonth(comparison.later_month)}</span>
                    <span className="unit-bar-track" aria-hidden="true">
                      <span
                        className="unit-bar-fill unit-bar-later"
                        style={{
                          width: `${Math.round(((comparison.later_units ?? 0) / maxComparisonUnits) * 100)}%`,
                        }}
                      />
                    </span>
                    <strong>
                      {comparison.later_units === null
                        ? "No row"
                        : `${formatCount(comparison.later_units)} units`}
                    </strong>
                  </div>
                </div>
              )}
              {(comparison.unit_change !== null ||
                comparison.change_pct !== null ||
                comparison.decline_pct !== null) && (
                <dl className="unit-compare-metrics">
                  <div>
                    <dt>Unit change</dt>
                    <dd>
                      {comparison.unit_change === null
                        ? "Not comparable"
                        : `${comparison.unit_change > 0 ? "+" : ""}${formatCount(comparison.unit_change)} units`}
                    </dd>
                  </div>
                  <div>
                    <dt>Change</dt>
                    <dd>
                      {comparison.change_pct === null
                        ? "Undefined"
                        : `${comparison.change_pct > 0 ? "+" : ""}${comparison.change_pct.toFixed(1)}%`}
                    </dd>
                  </div>
                  <div>
                    <dt>Decline</dt>
                    <dd>
                      {comparison.decline_pct === null
                        ? "Not calculated"
                        : `${comparison.decline_pct.toFixed(1)}%`}
                    </dd>
                  </div>
                </dl>
              )}
            </div>
          )}

          <div className="stat-grid" id="billing-heading">
            <div className="stat-tile">
              <span className="stat-tile-label">Total recorded value</span>
              <strong>{billing.total_value === null ? "No recorded billing" : formatInr(billing.total_value)}</strong>
              <span className="muted small">Across supplied months only</span>
            </div>
            <div className="stat-tile">
              <span className="stat-tile-label">Total recorded units</span>
              <strong>{billing.total_units === null ? "—" : formatCount(billing.total_units)}</strong>
              <span className="muted small">
                {billing.recorded_month_count} recorded · {billing.months_without_record_count} no record
              </span>
            </div>
            <div className="stat-tile">
              <span className="stat-tile-label">Explicit zero months</span>
              <strong>{billing.explicit_zero_month_count}</strong>
              <span className="muted small">Rows supplied as 0 units / ₹0</span>
            </div>
          </div>

          <h3 className="month-grid-title">
            Six-month recorded units &amp; billing history{" "}
            <span className="muted small">
              ({billing.months.length} supplied reporting month{billing.months.length === 1 ? "" : "s"})
            </span>
          </h3>
          <div className="month-grid" aria-label="Monthly recorded billing">
            {billing.months.map((month) => (
              <div key={month.month} className={`month-tile month-${month.state}`}>
                <div className="month-head">
                  <strong>{formatMonth(month.month)}</strong>
                  <span className="month-state">{billingStateLabel(month.state)}</span>
                </div>
                {month.state === "no_recorded_billing" ? (
                  <>
                    <span className="month-value muted">No recorded billing</span>
                    <span className="muted small">No row supplied — not zero</span>
                  </>
                ) : (
                  <>
                    <span className="month-value">
                      {formatCount(month.units)} unit{month.units === 1 ? "" : "s"}
                    </span>
                    <span className="muted small">{formatInr(month.value)} recorded value</span>
                  </>
                )}
              </div>
            ))}
          </div>
          <p className="muted small footer-note">
            “No recorded billing” means no billing row exists for that month in the supplied file. It is not filled
            with zero and may mean no sales or a missing record. Recorded billing is not receivables data, and no
            outstanding amount is derived from credit terms.
          </p>
        </div>
      </section>

      <details className="section card disclosure-card">
        <summary>Outlet details</summary>
        <div className="card">
          <dl className="detail-grid" id="master-heading">
            <Field label="Outlet code" value={outlet.outlet_code} mono />
            <Field
              label="Outlet name"
              value={
                <>
                  {outlet.outlet_name || <span className="muted">Blank in source; code used for display</span>}
                  {outlet.outlet_name && outlet.name_missing && <Pill tone="warn">Missing</Pill>}
                </>
              }
            />
            <Field
              label="Town"
              value={
                <>
                  {outlet.town ?? <span className="muted">Unmatched</span>}
                  {hasRawDiff && outlet.town_raw.trim().toLowerCase() !== (outlet.town ?? "").toLowerCase() && (
                    <span className="muted small"> · source “{outlet.town_raw}”</span>
                  )}
                </>
              }
            />
            <Field
              label="Type"
              value={
                <>
                  {outlet.outlet_type}
                  {outlet.outlet_type_raw.trim().toLowerCase() !== outlet.outlet_type.toLowerCase() && (
                    <span className="muted small"> · source “{outlet.outlet_type_raw}”</span>
                  )}
                </>
              }
            />
            <Field label="Owner" value={outlet.owner_name || <span className="muted">Not recorded</span>} />
            <Field
              label="Phone"
              value={
                <>
                  {formatPhone(outlet.phone, outlet.phone_status, outlet.phone_raw)}
                  <span className="muted small"> · {phoneStatusLabel(outlet.phone_status)}, stored as text</span>
                  {outlet.phone_status !== "missing" && outlet.phone_raw !== outlet.phone && (
                    <span className="raw-line">Source value: “{outlet.phone_raw}”</span>
                  )}
                </>
              }
            />
            <Field
              label="Onboarded"
              value={
                outlet.onboarded_date ? (
                  <>
                    {formatShortDate(outlet.onboarded_date)}
                    <span className="muted small"> · parsed {outlet.onboarded_format}</span>
                  </>
                ) : (
                  <span className="muted">Not parseable · source “{outlet.onboarded_raw}”</span>
                )
              }
            />
            <Field
              label="Credit terms"
              value={
                <>
                  {outlet.credit_terms ?? <span className="muted">Not recorded</span>}
                  {outlet.credit_terms === null && outlet.credit_terms_raw && (
                    <span className="muted small"> · source “{outlet.credit_terms_raw}”</span>
                  )}
                  <span className="raw-line">
                    Terms only — no receivables data supplied, so no outstanding amount is calculated.
                  </span>
                </>
              }
            />
            <Field
              label="Master status"
              value={
                <>
                  {outlet.status ?? <span className="muted">Unknown</span>}
                  <span className="muted small"> · kept separate from billing activity</span>
                  {(outlet.status_raw.trim() !== (outlet.status ?? "") || outlet.status === null) && (
                    <span className="raw-line">Source value: “{outlet.status_raw}”</span>
                  )}
                </>
              }
            />
            <Field
              label="Territory"
              value={
                <>
                  {outlet.territory_status === "assigned" && outlet.assigned_bdm_code
                    ? outlet.assigned_bdm_code
                    : "Unassigned"}
                  <span className="raw-line">
                    Assumption: assignment is by normalized town only; there is no explicit outlet-to-BDM field in
                    the source data.
                  </span>
                </>
              }
            />
            <Field
              label="Coordinates"
              value={
                outlet.latitude !== null && outlet.longitude !== null ? (
                  <>
                    <span className="mono">
                      {outlet.latitude.toFixed(4)}, {outlet.longitude.toFixed(4)}
                    </span>
                    <span className="raw-line">City-level context only; never treated as visit verification.</span>
                  </>
                ) : (
                  <span className="muted">Not recorded</span>
                )
              }
            />
          </dl>
        </div>
      </details>

      <section className="section" aria-labelledby="flags-heading">
        <SectionHeading title="Data quality and visit flags" count={data.quality_flags.length} />
        {data.quality_flags.length === 0 ? (
          <div className="card quality-clear-card" id="flags-heading">
            <p className="muted small">
              No data-quality flags apply to this outlet’s master record for this visit. Possible
              duplicates are listed separately below when flagged.
            </p>
          </div>
        ) : (
          <div className="card flag-card" id="flags-heading">
            {data.quality_flags.map((flag) => (
              <div className="flag-row" key={flag.code}>
                <span className="flag-icon" aria-hidden="true">
                  !
                </span>
                <div>
                  <strong>{flag.label}</strong>
                  <p className="muted small">{flag.detail}</p>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {data.possible_duplicates.length > 0 && (
        <section className="section" aria-labelledby="dupes-heading">
          <SectionHeading title="Possible duplicates" />
          <div className="card" id="dupes-heading">
            <p className="muted small card-intro">
              High-confidence matches flagged during import. Records are kept separate and never merged
              automatically; confirm with the business before combining.
            </p>
            {data.possible_duplicates.map((related) => (
              <div className="related-row" key={related.outlet_code}>
                <div>
                  <strong>
                    {related.display_name} <span className="mono muted">{related.outlet_code}</span>
                  </strong>
                  <p className="muted small">
                    {related.town ?? "Unmatched town"} · Evidence: {related.evidence.join("; ") || "see data quality"}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {otherFollowUps.length > 0 && (
        <section className="section" aria-labelledby="followups-heading">
          <SectionHeading
            title="Other follow-ups & completed history"
            count={otherFollowUps.length}
          />
          <p id="followups-heading" className="muted small section-intro">
            Completed commitments and any open follow-ups not created from a new demo visit.
          </p>
          <div className="card-list">
            {otherFollowUps.map((item: CommitmentItem) => (
              <FollowUpCard
                key={item.id}
                item={item}
                businessDate={data.business_date}
                onChanged={reload}
                showOutletLink={false}
              />
            ))}
          </div>
        </section>
      )}

      <section id="outlet-history" className="section" aria-labelledby="app-visits-heading">
        <SectionHeading title="Demo app visits" count={data.app_visits.length} />
        <p className="muted small section-intro">
          New visits recorded in this demo app, kept separately from the imported historical log. Stored in the
          persistent database volume.
        </p>
        {data.app_visits.length === 0 ? (
          <EmptyState title="No demo app visits recorded for this outlet yet">
            Use the guided visit workflow above to record one.
          </EmptyState>
        ) : (
          <div className="card-list" id="app-visits-heading">
            {data.app_visits.map((visit) => (
              <article className="card visit-card visit-app" key={visit.id}>
                <div className="visit-head">
                  <div>
                    <span className="mono small muted">{visit.visit_ref}</span>
                    <h3>{formatShortDate(visit.visit_date)}</h3>
                  </div>
                  <Pill tone="accent">Demo app entry</Pill>
                </div>
                <p className="visit-outcome">
                  {visit.workflow_outcome_label ?? outcomeLabel(visit.outcome_tag, bootstrap.outcome_tags)}
                </p>
                <p className="visit-note">{visit.outcome_note || "No conversation note recorded."}</p>
                {visit.workflow_outcome && (
                  <div className="visit-facts">
                    {visit.blocker && (
                      <span>
                        <strong>Blocker:</strong> {visit.blocker}
                      </span>
                    )}
                    {visit.agreed_action && (
                      <span>
                        <strong>Action:</strong> {visit.agreed_action}
                      </span>
                    )}
                    {visit.responsible_person && (
                      <span>
                        <strong>Responsible:</strong> {visit.responsible_person}
                      </span>
                    )}
                    {visit.follow_up_date && (
                      <span>
                        <strong>Follow-up:</strong> {formatShortDate(visit.follow_up_date)}
                      </span>
                    )}
                  </div>
                )}
                <p className="muted small">
                  Saved in the persistent database {formatTimestamp(visit.created_at)} (system clock; the visit date
                  itself is the demo business date).
                </p>
                <div className="button-row">
                  <Link to={`/visits/${visit.id}`} className="btn btn-secondary btn-small">
                    Open visit details
                  </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <details className="section card disclosure-card">
        <summary>Imported visit history</summary>
        <p className="muted small section-intro">
          Read-only rows from <code>visit-log.csv</code> joined by BDM code and outlet code. These are self-reported
          log entries, not verified attendance. Dates use explicit day-first or ISO parsing.
        </p>
        {data.historical_visits.length === 0 ? (
          <EmptyState title="No imported historical visits for this BDM at this outlet" />
        ) : (
          <>
            <div className="card-list" id="history-heading">
              {visibleHistory.map((visit) => (
                <article className="card visit-card visit-history" key={visit.visit_id}>
                  <div className="visit-head">
                    <div>
                      <span className="mono small muted">{visit.visit_id}</span>
                      <h3>{formatShortDate(visit.visit_date)}</h3>
                    </div>
                    <Pill tone="neutral">Imported · unverified</Pill>
                  </div>
                  <div className="visit-facts">
                    <span>
                      <strong>Check-in:</strong> {visit.check_in ?? "not recorded"}
                    </span>
                    <span>
                      <strong>Duration:</strong>{" "}
                      {visit.duration_minutes !== null ? `${visit.duration_minutes} mins` : "not recorded"}
                    </span>
                    <span>
                      <strong>Purpose:</strong> {visit.purpose_normalized || visit.purpose_raw || "not recorded"}
                    </span>
                  </div>
                  <p className="visit-note">
                    {visit.remarks || <span className="muted">No remarks in source record.</span>}
                  </p>
                  <p className="muted small">{visit.record_note}</p>
                </article>
              ))}
            </div>
            {data.historical_visits.length > 5 && (
              <button
                type="button"
                className="btn btn-secondary btn-block"
                onClick={() => setShowAllHistory((value) => !value)}
              >
                {showAllHistory
                  ? "Show fewer historical visits"
                  : `Show all ${data.historical_visits.length} historical visits`}
              </button>
            )}
          </>
        )}
      </details>

      <p className="muted small footer-note">
        <ShieldIcon width={14} height={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
        Demo authentication only — scope is simulated via the selected BDM header. Visit history is imported,
        self-reported data and is not verified attendance.
      </p>
    </div>
  );
}

function BackLink() {
  return (
    <Link to="/today" className="back-link">
      <BackIcon width={18} height={18} /> My Day
    </Link>
  );
}

function comparisonStateLabel(state: string): string {
  switch (state) {
    case "decline":
      return "Decline";
    case "increase":
      return "Increase";
    case "flat":
      return "Unchanged";
    case "not_comparable_missing_month":
      return "Missing month · not comparable";
    case "not_comparable_zero_baseline":
      return "Zero baseline · not comparable";
    default:
      return state;
  }
}
