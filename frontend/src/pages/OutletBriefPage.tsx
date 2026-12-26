import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api";
import type {
  BdmSummary,
  BootstrapResponse,
  CommitmentItem,
  OutletBriefResponse,
  OutcomeTag,
  VisitCreateResponse,
} from "../types";
import {
  accessBasisLabel,
  addDaysIso,
  billingStateLabel,
  dueStateLabel,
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
import {
  EmptyState,
  ErrorBlock,
  Field,
  InlineNotice,
  LoadingBlock,
  Pill,
  SectionHeading,
} from "../components/States";
import { AlertIcon, BackIcon, PlusIcon, ShieldIcon } from "../components/Icons";

interface DraftCommitment {
  key: number;
  description: string;
  dueDate: string;
}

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

  const [logOpen, setLogOpen] = useState(false);
  const [outcomeTag, setOutcomeTag] = useState<OutcomeTag | "">("");
  const [note, setNote] = useState("");
  const [drafts, setDrafts] = useState<DraftCommitment[]>([]);
  const [resolveIds, setResolveIds] = useState<Set<number>>(new Set());
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState<VisitCreateResponse | null>(null);
  const [showAllHistory, setShowAllHistory] = useState(false);
  const draftKey = useRef(0);

  useEffect(() => {
    setData(null);
    setSuccess(null);
    setLogOpen(false);
    setDrafts([]);
    setResolveIds(new Set());
    setFormError(null);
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

  function addDraft() {
    if (drafts.length >= 10) return;
    draftKey.current += 1;
    const baseDate = data?.business_date ?? bootstrap.business_date;
    setDrafts((current) => [
      ...current,
      { key: draftKey.current, description: "", dueDate: addDaysIso(baseDate, 2) },
    ]);
  }

  function updateDraft(key: number, patch: Partial<DraftCommitment>) {
    setDrafts((current) => current.map((item) => (item.key === key ? { ...item, ...patch } : item)));
  }

  function removeDraft(key: number) {
    setDrafts((current) => current.filter((item) => item.key !== key));
  }

  function toggleResolve(id: number) {
    setResolveIds((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function submitVisit(event: React.FormEvent) {
    event.preventDefault();
    if (!data) return;
    setFormError(null);
    const trimmedNote = note.trim();
    if (!trimmedNote) {
      setFormError("Add a short outcome note so the visit record is useful later.");
      return;
    }
    for (const draft of drafts) {
      if (!draft.description.trim()) {
        setFormError("Each new follow-up needs a description, or remove the row.");
        return;
      }
      if (!draft.dueDate) {
        setFormError("Each new follow-up needs a due date, or remove the row.");
        return;
      }
      if (draft.dueDate < data.business_date) {
        setFormError(
          `Follow-up due dates cannot be before the demo business date (${formatShortDate(data.business_date)}).`,
        );
        return;
      }
    }
    setSubmitting(true);
    try {
      const response = await api.createVisit({
        outlet_code: data.outlet.outlet_code,
        outcome_tag: outcomeTag || null,
        outcome_note: trimmedNote,
        commitments: drafts.map((draft) => ({
          description: draft.description.trim(),
          due_date: draft.dueDate,
        })),
        completed_commitment_ids: Array.from(resolveIds),
      });
      setSuccess(response);
      setOutcomeTag("");
      setNote("");
      setDrafts([]);
      setResolveIds(new Set());
      setLogOpen(false);
      refreshBootstrap();
      reload();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.detail : "Could not save the visit. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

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
                Back to today&apos;s queue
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
  const openFollowUpsHere = openCommitments;
  const completedFollowUpsHere = data.commitments.filter((item) => item.status === "done");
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

      {success && (
        <div className="success-banner" role="status">
          <strong>Visit {success.visit.visit_ref} recorded.</strong>{" "}
          {success.visit.visit_date} · {outcomeLabel(success.visit.outcome_tag, bootstrap.outcome_tags)}
          {success.created_follow_ups.length > 0 &&
            ` · ${success.created_follow_ups.length} follow-up${success.created_follow_ups.length === 1 ? "" : "s"} created`}
          {success.completed_follow_ups.length > 0 &&
            ` · ${success.completed_follow_ups.length} resolved`}
          . Saved in the persistent demo database; the historical log was not modified.
        </div>
      )}

      <section className="hero-card brief-hero">
        <div className="hero-topline">
          <span className="mono hero-code">{outlet.outlet_code}</span>
          <span className="hero-date">{formatShortDate(data.business_date)}</span>
        </div>
        <h1>{outlet.display_name}</h1>
        <p>
          {outlet.outlet_type} · {outlet.town ?? "Unassigned town"} · Owner: {outlet.owner_name || "not recorded"}
        </p>
        <div className="chip-row chip-row-hero">
          {outlet.status ? (
            <Pill tone={statusTone(outlet.status)}>{outlet.status}</Pill>
          ) : (
            <Pill tone="neutral">Status unknown</Pill>
          )}
          <Pill tone="neutral">{formatPhone(outlet.phone, outlet.phone_status, outlet.phone_raw)}</Pill>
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

      <section className="section" aria-labelledby="billing-heading">
        <SectionHeading
          title="Recorded billing"
          action={<span className="muted small">Latest month: {formatMonth(billing.latest_reporting_month)}</span>}
        />
        <div className="card">
          <InlineNotice tone="info">{billing.notice}</InlineNotice>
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

          <div className="month-grid" aria-label="Monthly recorded billing">
            {billing.months.map((month) => (
              <div key={month.month} className={`month-tile month-${month.state}`}>
                <div className="month-head">
                  <strong>{formatMonth(month.month)}</strong>
                  <span className="month-state">{billingStateLabel(month.state)}</span>
                </div>
                {month.state === "no_recorded_billing" ? (
                  <span className="month-value muted">No row supplied</span>
                ) : (
                  <>
                    <span className="month-value">{formatInr(month.value)}</span>
                    <span className="muted small">{formatCount(month.units)} units</span>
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

      <section className="section" aria-labelledby="master-heading">
        <SectionHeading title="Outlet master" />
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
      </section>

      {data.quality_flags.length > 0 && (
        <section className="section" aria-labelledby="flags-heading">
          <SectionHeading title="Data quality flags" count={data.quality_flags.length} />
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
        </section>
      )}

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

      <section className="section" aria-labelledby="log-heading">
        <SectionHeading title="Log this visit" />
        <div className="card log-card">
          {!logOpen ? (
            <>
              <p id="log-heading" className="card-intro">
                Record what happened during this demo visit. New visits are stored separately from the imported
                historical log and are dated with the demo business date ({formatShortDate(data.business_date)}).
              </p>
              <button type="button" className="btn btn-primary btn-block" onClick={() => setLogOpen(true)}>
                <PlusIcon width={18} height={18} /> Log visit outcome
              </button>
            </>
          ) : (
            <form onSubmit={(event) => void submitVisit(event)} className="visit-form" noValidate>
              <h3 id="log-heading">New demo visit · {formatShortDate(data.business_date)}</h3>
              <p className="muted small">
                No GPS or attendance verification is claimed. This is a self-reported record stored in the local
                demo database.
              </p>

              <fieldset className="form-fieldset">
                <legend>Outcome tag (optional)</legend>
                <div className="choice-grid">
                  <button
                    type="button"
                    className={`choice-chip ${outcomeTag === "" ? "choice-chip-active" : ""}`}
                    aria-pressed={outcomeTag === ""}
                    onClick={() => setOutcomeTag("")}
                  >
                    No tag
                  </button>
                  {bootstrap.outcome_tags.map((tag) => (
                    <button
                      key={tag.value}
                      type="button"
                      className={`choice-chip ${outcomeTag === tag.value ? "choice-chip-active" : ""}`}
                      aria-pressed={outcomeTag === tag.value}
                      onClick={() => setOutcomeTag(tag.value)}
                    >
                      {tag.label}
                    </button>
                  ))}
                </div>
              </fieldset>

              <div className="form-row">
                <label className="form-label" htmlFor="outcome-note">
                  What happened? <span className="required">Required</span>
                </label>
                <textarea
                  id="outcome-note"
                  className="input textarea"
                  rows={3}
                  maxLength={1000}
                  placeholder="e.g. Owner reviewed the new model; asked for a price list before ordering."
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                  disabled={submitting}
                  required
                />
                <span className="muted small">{note.length}/1000</span>
              </div>

              {openFollowUpsHere.length > 0 && (
                <fieldset className="form-fieldset">
                  <legend>
                    Resolve open follow-ups during this visit <span className="muted">(optional)</span>
                  </legend>
                  <div className="resolve-list">
                    {openFollowUpsHere.map((item) => (
                      <label key={item.id} className="resolve-item">
                        <input
                          type="checkbox"
                          checked={resolveIds.has(item.id)}
                          onChange={() => toggleResolve(item.id)}
                          disabled={submitting}
                        />
                        <span>
                          <strong>{item.description}</strong>
                          <span className="muted small">
                            {" "}
                            · {item.commitment_ref} · due {formatShortDate(item.due_date)} ·{" "}
                            {dueStateLabel(item.due_state, item.days_until_due)}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>
              )}

              <fieldset className="form-fieldset">
                <legend>
                  New follow-up commitments <span className="muted">(optional)</span>
                </legend>
                {drafts.length === 0 && (
                  <p className="muted small">None added. Add one if you promised a callback, demo or price list.</p>
                )}
                {drafts.map((draft, index) => (
                  <div className="draft-commitment" key={draft.key}>
                    <div className="form-row">
                      <label className="form-label" htmlFor={`draft-desc-${draft.key}`}>
                        Commitment {index + 1}
                      </label>
                      <input
                        id={`draft-desc-${draft.key}`}
                        className="input"
                        type="text"
                        maxLength={300}
                        placeholder="e.g. Share price list on WhatsApp"
                        value={draft.description}
                        onChange={(event) => updateDraft(draft.key, { description: event.target.value })}
                        disabled={submitting}
                      />
                    </div>
                    <div className="draft-row">
                      <div className="form-row">
                        <label className="form-label" htmlFor={`draft-date-${draft.key}`}>
                          Due date
                        </label>
                        <input
                          id={`draft-date-${draft.key}`}
                          className="input"
                          type="date"
                          min={data.business_date}
                          value={draft.dueDate}
                          onChange={(event) => updateDraft(draft.key, { dueDate: event.target.value })}
                          disabled={submitting}
                        />
                      </div>
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        onClick={() => removeDraft(draft.key)}
                        disabled={submitting}
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                ))}
                {drafts.length < 10 && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={addDraft}
                    disabled={submitting}
                  >
                    <PlusIcon width={16} height={16} /> Add follow-up commitment
                  </button>
                )}
              </fieldset>

              {formError && (
                <p className="form-error" role="alert">
                  {formError}
                </p>
              )}

              <div className="button-row">
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  {submitting ? "Saving…" : "Save visit outcome"}
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    setLogOpen(false);
                    setFormError(null);
                  }}
                  disabled={submitting}
                >
                  Cancel
                </button>
              </div>
              <p className="muted small">
                Saved via the selected demo identity ({bdm.bdm_code}). The source CSV files are never modified.
              </p>
            </form>
          )}
        </div>
      </section>

      <section className="section" aria-labelledby="followups-heading">
        <SectionHeading
          title="Follow-ups for this outlet"
          count={openFollowUpsHere.length + completedFollowUpsHere.length}
        />
        {openFollowUpsHere.length === 0 && completedFollowUpsHere.length === 0 ? (
          <EmptyState title="No follow-ups logged for this outlet">
            Add a commitment when you log a visit so the next action is not forgotten.
          </EmptyState>
        ) : (
          <div className="card-list">
            {openFollowUpsHere.map((item: CommitmentItem) => (
              <FollowUpCard
                key={item.id}
                item={item}
                businessDate={data.business_date}
                onChanged={reload}
                showOutletLink={false}
              />
            ))}
            {completedFollowUpsHere.map((item: CommitmentItem) => (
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

      <section className="section" aria-labelledby="app-visits-heading">
        <SectionHeading title="Demo app visits" count={data.app_visits.length} />
        <p className="muted small section-intro">
          New visits recorded in this demo app, kept separately from the imported historical log. Stored in the
          persistent database volume.
        </p>
        {data.app_visits.length === 0 ? (
          <EmptyState title="No demo app visits recorded for this outlet yet">
            Use “Log visit outcome” above to record one.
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
                <p className="visit-outcome">{outcomeLabel(visit.outcome_tag, bootstrap.outcome_tags)}</p>
                <p className="visit-note">{visit.outcome_note}</p>
                <p className="muted small">
                  Saved in the persistent database {formatTimestamp(visit.created_at)} (system clock; the visit date
                  itself is the demo business date).
                </p>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="section" aria-labelledby="history-heading">
        <SectionHeading title="Imported historical visits" count={data.historical_visits.length} />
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
      </section>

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
      <BackIcon width={18} height={18} /> Today&apos;s queue
    </Link>
  );
}
