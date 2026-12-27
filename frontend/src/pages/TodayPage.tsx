import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type {
  BdmSummary,
  BootstrapResponse,
  MyDayResponse,
  OutletPickerItem,
  OutletSuggestion,
  RuleCode,
  RuleSettings,
} from "../types";
import { api, ApiError } from "../api";
import {
  formatCount,
  formatInr,
  formatMonth,
  formatShortDate,
  formatTimestamp,
  scopeBasisShort,
  sourceLabel,
  statusTone,
} from "../utils";
import {
  EmptyState,
  ErrorBlock,
  InlineNotice,
  LoadingBlock,
  Pill,
  SectionHeading,
} from "../components/States";
import { CloseIcon, PlusIcon, SearchIcon } from "../components/Icons";
import { SuggestionReasonList } from "../components/SuggestionReason";
import { FollowUpCard } from "../components/FollowUpCard";

type SuggestionFilter = "all" | "reactivation" | RuleCode;
type RuleDraft = Record<keyof RuleSettings, string>;

const SUGGESTION_FILTERS: { value: SuggestionFilter; label: string }[] = [
  { value: "all", label: "All suggestions" },
  { value: "reactivation", label: "Reactivation" },
  { value: "follow_up_due", label: "Follow-up due" },
  { value: "unit_decline", label: "Unit decline" },
  { value: "billing_lapsed", label: "Billing lapsed" },
  { value: "valuable_visit_gap", label: "Valuable visit gap" },
  { value: "no_billing_history", label: "No billing history" },
];

const RULE_FIELDS: {
  key: keyof RuleSettings;
  label: string;
  hint: string;
  min: number;
  max: number;
}[] = [
  {
    key: "follow_up_window_days",
    label: "Follow-up due window",
    hint: "Days after the demo business date to include upcoming follow-ups (0–60).",
    min: 0,
    max: 60,
  },
  {
    key: "recent_months",
    label: "Recent billing window",
    hint: "Number of latest reporting months treated as recent (1–6).",
    min: 1,
    max: 6,
  },
  {
    key: "decline_threshold_pct",
    label: "Unit decline threshold",
    hint: "Minimum unit decline between the latest two comparable months (1–100%).",
    min: 1,
    max: 100,
  },
  {
    key: "visit_gap_days",
    label: "Visit-gap threshold",
    hint: "Flag a valuable outlet with no recorded visit for more than this many days (1–365).",
    min: 1,
    max: 365,
  },
  {
    key: "valuable_top_pct",
    label: "Historically valuable top share",
    hint: "Top percent of your territory by total recorded value (1–100).",
    min: 1,
    max: 100,
  },
];

const SUGGESTION_PAGE_SIZE = 6;
const MANUAL_RESULT_LIMIT = 10;

function toRuleDraft(settings: RuleSettings): RuleDraft {
  return {
    follow_up_window_days: String(settings.follow_up_window_days),
    recent_months: String(settings.recent_months),
    decline_threshold_pct: String(settings.decline_threshold_pct),
    visit_gap_days: String(settings.visit_gap_days),
    valuable_top_pct: String(settings.valuable_top_pct),
  };
}

function parseRuleDraft(draft: RuleDraft): RuleSettings | null {
  const parsed = {} as RuleSettings;
  for (const field of RULE_FIELDS) {
    const raw = draft[field.key].trim();
    if (!raw) return null;
    const value = Number(raw);
    if (!Number.isInteger(value) || value < field.min || value > field.max) return null;
    parsed[field.key] = value;
  }
  return parsed;
}

function pickerMatches(outlet: OutletPickerItem, query: string): boolean {
  const haystack = [
    outlet.outlet_code,
    outlet.outlet_name,
    outlet.display_name,
    outlet.town ?? "",
    outlet.town_raw,
    outlet.owner_name,
    outlet.outlet_type,
    outlet.status ?? "",
  ]
    .join(" ")
    .toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((token) => haystack.includes(token));
}

function suggestionMatches(item: OutletSuggestion, query: string): boolean {
  if (!pickerMatches(item.outlet, query)) {
    const extra = item.reasons
      .map((reason) => `${reason.rule_label} ${reason.rule_code} ${reason.explanation}`)
      .join(" ");
    return query
      .toLowerCase()
      .split(/\s+/)
      .filter(Boolean)
      .every((token) => extra.toLowerCase().includes(token));
  }
  return true;
}

function PickerFacts({ outlet }: { outlet: OutletPickerItem }) {
  const billing = outlet.recorded_billing;
  return (
    <dl className="mini-stats">
      <div>
        <dt>Recorded billing · supplied months</dt>
        <dd>
          {billing.has_recorded_billing ? (
            <>
              {formatInr(billing.total_value)}
              <span className="muted">
                {" "}
                · {formatCount(billing.total_units)} units · {billing.recorded_month_count} month
                {billing.recorded_month_count === 1 ? "" : "s"}
              </span>
            </>
          ) : (
            <span className="muted">No recorded billing (not treated as zero)</span>
          )}
        </dd>
      </div>
      <div>
        <dt>Last recorded visit · self-reported record</dt>
        <dd>
          {outlet.last_recorded_visit_date ? (
            <>
              {formatShortDate(outlet.last_recorded_visit_date)}
              <span className="muted"> · {sourceLabel(outlet.last_visit_source)}</span>
            </>
          ) : (
            <span className="muted">None recorded</span>
          )}
        </dd>
      </div>
    </dl>
  );
}

export function TodayPage({
  bootstrap,
  bdm,
}: {
  bootstrap: BootstrapResponse;
  bdm: BdmSummary;
}) {
  const [data, setData] = useState<MyDayResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [pending, setPending] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [filter, setFilter] = useState<SuggestionFilter>("all");
  const [visibleLimit, setVisibleLimit] = useState(SUGGESTION_PAGE_SIZE);
  const [manualQuery, setManualQuery] = useState("");
  const [ruleDraft, setRuleDraft] = useState<RuleDraft | null>(null);
  const [ruleError, setRuleError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setData(null);
    setPending(null);
    setActionError(null);
    setSearchInput("");
    setFilter("all");
    setVisibleLimit(SUGGESTION_PAGE_SIZE);
    setManualQuery("");
    setRuleDraft(null);
    setRuleError(null);
    api
      .myDay(controller.signal)
      .then((response) => {
        setData(response);
        setRuleDraft(toRuleDraft(response.rule_info.settings));
        setLoading(false);
      })
      .catch((err) => {
        if ((err as { name?: string }).name === "AbortError") return;
        setError(err);
        setLoading(false);
      });
    return () => controller.abort();
  }, [bdm.bdm_code, reloadKey]);

  const normalizedQuery = searchInput.trim();

  useEffect(() => {
    setVisibleLimit(SUGGESTION_PAGE_SIZE);
  }, [filter, normalizedQuery]);

  const plannedCodes = useMemo(
    () => new Set((data?.plan ?? []).map((item) => item.outlet.outlet_code)),
    [data],
  );

  const filteredSuggestions = useMemo(() => {
    const items = data?.suggestions ?? [];
    return items.filter((item) => {
      if (filter === "reactivation" && !item.is_reactivation) return false;
      if (
        filter !== "all" &&
        filter !== "reactivation" &&
        !item.reasons.some((reason) => reason.rule_code === filter)
      ) {
        return false;
      }
      if (normalizedQuery && !suggestionMatches(item, normalizedQuery)) return false;
      return true;
    });
  }, [data, filter, normalizedQuery]);

  const manualMatches = useMemo(() => {
    if (!data || !manualQuery.trim()) return [];
    return data.available_outlets.filter((outlet) =>
      pickerMatches(outlet, manualQuery.trim()),
    );
  }, [data, manualQuery]);

  const isAuthError = error instanceof ApiError && error.status === 401;
  const businessDate = data?.business_date ?? bootstrap.business_date;
  const territory = bdm.territory ?? bdm.territory_raw;

  async function runMutation(
    key: string,
    action: () => Promise<MyDayResponse>,
    onSuccess?: (next: MyDayResponse) => void,
  ) {
    if (pending) return;
    setPending(key);
    setActionError(null);
    try {
      const next = await action();
      setData(next);
      onSuccess?.(next);
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.detail : "Could not save this change. Please try again.",
      );
    } finally {
      setPending(null);
    }
  }

  function movePlan(index: number, delta: number) {
    if (!data) return;
    const target = index + delta;
    if (target < 0 || target >= data.plan.length) return;
    const codes = data.plan.map((item) => item.outlet.outlet_code);
    const moved = codes[index];
    codes[index] = codes[target];
    codes[target] = moved;
    void runMutation("plan-order", () => api.reorderMyDayPlan(codes));
  }

  function submitRules(event: React.FormEvent) {
    event.preventDefault();
    if (!ruleDraft) return;
    const parsed = parseRuleDraft(ruleDraft);
    if (!parsed) {
      setRuleError("Enter a whole number inside the allowed range for every rule setting.");
      return;
    }
    setRuleError(null);
    void runMutation(
      "rules-save",
      () => api.updateMyDayRules(parsed),
      (next) => setRuleDraft(toRuleDraft(next.rule_info.settings)),
    );
  }

  function resetRules() {
    if (!data) return;
    setRuleError(null);
    void runMutation(
      "rules-reset",
      () => api.updateMyDayRules(data.rule_info.defaults),
      (next) => setRuleDraft(toRuleDraft(next.rule_info.settings)),
    );
  }

  async function refreshMyDayAfterFollowUp() {
    setActionError(null);
    try {
      const next = await api.myDay();
      setData(next);
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.detail
          : "Could not refresh My Day after updating the follow-up.",
      );
    }
  }

  return (
    <div className="page page-my-day">
      <section className="hero-card myday-hero" aria-labelledby="myday-title">
        <div className="hero-topline">
          <span className="eyebrow">My Day · rule-based planning · demo</span>
          <span className="hero-date">{formatShortDate(businessDate)}</span>
        </div>
        <h1 id="myday-title">My Day</h1>
        <p>
          <strong>{bdm.name}</strong> · {territory} territory · {bdm.bdm_code}
        </p>

        <div className="basis-grid" aria-label="Dates and reporting period">
          <div className="basis-item">
            <span className="basis-label">Demo business date (planning clock)</span>
            <strong>{formatShortDate(data?.business_date ?? bootstrap.business_date)}</strong>
            <span className="basis-note">Used for plan date, new visits and follow-up due dates.</span>
          </div>
          <div className="basis-item">
            <span className="basis-label">Billing insights reporting period</span>
            <strong>
              {data
                ? data.reporting_period_label
                : loading
                  ? "Loading reporting period…"
                  : bootstrap.latest_reporting_month
                    ? `Latest month ${formatMonth(bootstrap.latest_reporting_month)}`
                    : "No reporting period"}
            </strong>
            <span className="basis-note">
              Latest dataset reporting month:{" "}
              {formatMonth(data?.latest_reporting_month ?? bootstrap.latest_reporting_month)}.
            </span>
          </div>
        </div>

        <div className="stat-strip" aria-label="My Day summary">
          <div>
            <span className="stat-value">
              {loading && !data ? "…" : formatCount(data?.counts.planned_count ?? 0)}
            </span>
            <span className="stat-label">in today&apos;s plan</span>
          </div>
          <div>
            <span className="stat-value">
              {loading && !data ? "…" : formatCount(data?.counts.suggestion_count ?? 0)}
            </span>
            <span className="stat-label">
              rule suggestions
              {data ? ` · ${formatCount(data.counts.reactivation_suggestion_count)} reactivation` : ""}
            </span>
          </div>
          <div>
            <span className="stat-value">
              {loading && !data ? "…" : formatCount(data?.counts.follow_up_suggestion_count ?? 0)}
            </span>
            <span className="stat-label">with follow-up due</span>
          </div>
          <div>
            <span className="stat-value">
              {loading && !data ? "…" : formatCount(data?.counts.dismissed_count ?? 0)}
            </span>
            <span className="stat-label">dismissed by you</span>
          </div>
        </div>

        {data && (
          <details className="basis-details">
            <summary>Date &amp; reporting period notice</summary>
            <p>{data.business_date_notice}</p>
          </details>
        )}
      </section>

      {error ? (
        isAuthError ? (
          <InlineNotice tone="warn">
            <strong>Demo identity no longer valid.</strong> {(error as ApiError).detail} Go to the BDM tab
            and select a BDM again.
          </InlineNotice>
        ) : (
          <ErrorBlock error={error} onRetry={() => setReloadKey((key) => key + 1)} />
        )
      ) : null}

      {!error && loading && !data && <LoadingBlock label="Building today’s plan and suggestions…" />}

      {actionError && (
        <p className="form-error" role="alert">
          {actionError}
        </p>
      )}

      {!error && data && (
        <>
          <section className="section" aria-labelledby="due-actions-heading">
            <SectionHeading
              title="Follow-up actions due"
              count={data.due_follow_ups.length}
              action={
                <Link to="/follow-ups" className="text-link small">
                  All follow-ups
                </Link>
              }
            />
            <p id="due-actions-heading" className="muted small section-intro">
              Open commitments due on or before the demo business date (overdue and due today) for{" "}
              {bdm.name}. Complete an action with a short outcome or reschedule it with a reason.
              Upcoming commitments are listed on the Follow-ups page.
            </p>
            {data.due_follow_ups.length === 0 ? (
              <EmptyState title="No follow-up actions due today">
                No open commitment is overdue or due on {formatShortDate(data.business_date)}.
              </EmptyState>
            ) : (
              <div className="card-list">
                {data.due_follow_ups.map((item) => (
                  <FollowUpCard
                    key={item.id}
                    item={item}
                    businessDate={data.business_date}
                    onChanged={() => refreshMyDayAfterFollowUp()}
                  />
                ))}
              </div>
            )}
          </section>

          <section className="section" aria-labelledby="plan-heading">
            <SectionHeading
              title="Today’s plan"
              count={data.plan.length}
              action={<span className="muted small">Saved per BDM · {data.business_date}</span>}
            />
            <p id="plan-heading" className="muted small section-intro">
              Your ordered visit plan for the demo business date. Use the arrows to reorder; plan items,
              order and manual additions are stored in the demo database.
            </p>

            {data.plan.length === 0 ? (
              <EmptyState title="Today’s plan is empty">
                Add a suggested outlet below, or search all accessible outlets to add one manually. Plan
                items are saved in the demo database and are not reset on restart.
              </EmptyState>
            ) : (
              <div className="card-list">
                {data.plan.map((item, index) => {
                  const code = item.outlet.outlet_code;
                  const removeKey = `remove:${code}`;
                  return (
                    <article className="card plan-card" key={code}>
                      <div className="outlet-card-top">
                        <div className="outlet-title-block">
                          <div className="outlet-meta-row">
                            <span className="plan-position" aria-label={`Plan stop ${index + 1}`}>
                              {index + 1}
                            </span>
                            <span className="mono outlet-code">{code}</span>
                            <Pill tone={item.outlet.town ? "neutral" : "warn"}>
                              {item.outlet.town ?? `Unmatched town · ${item.outlet.town_raw || "blank"}`}
                            </Pill>
                            {item.outlet.status ? (
                              <Pill tone={statusTone(item.outlet.status)}>{item.outlet.status}</Pill>
                            ) : (
                              <Pill tone="neutral">Status unknown</Pill>
                            )}
                          </div>
                          <h3>
                            <Link to={`/outlets/${code}`}>{item.outlet.display_name}</Link>
                          </h3>
                          <p className="muted small">
                            {item.outlet.outlet_type} · Owner:{" "}
                            {item.outlet.owner_name || "not recorded"}
                          </p>
                        </div>
                        {item.priority_score > 0 && (
                          <div
                            className="score-block"
                            aria-label={`Rule points ${item.priority_score}`}
                          >
                            <span className="score-number score-warn">{item.priority_score}</span>
                            <span className="score-caption">rule pts</span>
                          </div>
                        )}
                      </div>

                      <div className="chip-row">
                        <Pill tone={item.source === "manual" ? "neutral" : "good"}>
                          {item.source === "manual"
                            ? "Added manually by BDM"
                            : "Accepted from suggestion"}
                        </Pill>
                        {item.is_reactivation && <Pill tone="accent">Reactivation</Pill>}
                        {item.outlet.scope_basis !== "territory" && (
                          <Pill tone="accent">{scopeBasisShort(item.outlet.scope_basis)}</Pill>
                        )}
                        {item.outlet.possible_duplicate_of && (
                          <Pill tone="warn">Possible duplicate of {item.outlet.possible_duplicate_of}</Pill>
                        )}
                      </div>

                      <PickerFacts outlet={item.outlet} />

                      {item.reasons.length === 0 ? (
                        <p className="muted small quiet-row">
                          No active suggestion rule triggered for this outlet. It is on the plan because
                          the BDM added it manually.
                        </p>
                      ) : (
                        <>
                          <div className="plan-reason-chips">
                            {item.reasons.map((reason) => (
                              <Pill
                                key={reason.rule_code}
                                tone={reason.category === "reactivation" ? "accent" : "warn"}
                              >
                                {reason.rule_label} · {reason.points} pts
                              </Pill>
                            ))}
                          </div>
                          <details className="inline-details">
                            <summary>Why this outlet is on the plan</summary>
                            <SuggestionReasonList reasons={item.reasons} />
                          </details>
                        </>
                      )}

                      <div className="plan-actions">
                        <button
                          type="button"
                          className="btn btn-secondary btn-small"
                          onClick={() => movePlan(index, -1)}
                          disabled={index === 0 || pending !== null}
                          aria-label={`Move ${item.outlet.display_name} up`}
                        >
                          ↑ Move up
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-small"
                          onClick={() => movePlan(index, 1)}
                          disabled={index === data.plan.length - 1 || pending !== null}
                          aria-label={`Move ${item.outlet.display_name} down`}
                        >
                          ↓ Move down
                        </button>
                        <Link to={`/outlets/${code}`} className="btn btn-secondary btn-small">
                          Open brief
                        </Link>
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          onClick={() =>
                            void runMutation(removeKey, () => api.removeFromMyDayPlan(code))
                          }
                          disabled={pending !== null}
                          aria-label={`Remove ${item.outlet.display_name} from today’s plan`}
                        >
                          {pending === removeKey ? "Removing…" : "Remove"}
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <section className="section" aria-labelledby="suggestions-heading">
            <SectionHeading title="Suggested outlets" count={data.counts.suggestion_count} />
            <p id="suggestions-heading" className="muted small section-intro">
              Transparent rules, not machine learning. Reactivation opportunities are listed before
              follow-up-only outlets so active outlets do not crowd them out. Add an outlet to accept it,
              or dismiss it to override the suggestion.
            </p>

            {data.suggestions.length === 0 ? (
              <EmptyState title="No outlets triggered the current rules">
                All rule-flagged outlets are already in today’s plan or dismissed. You can add any
                accessible outlet manually below, or adjust the rule settings at the bottom of this page.
              </EmptyState>
            ) : (
              <>
                <div className="controls-card suggestion-controls" aria-label="Search and filter suggestions">
                  <div className="search-box">
                    <SearchIcon width={18} height={18} />
                    <input
                      type="search"
                      aria-label="Search suggestions"
                      placeholder="Search outlet, code, town, owner or rule"
                      value={searchInput}
                      onChange={(event) => setSearchInput(event.target.value)}
                      maxLength={100}
                    />
                    {searchInput && (
                      <button
                        type="button"
                        className="icon-button"
                        aria-label="Clear suggestion search"
                        onClick={() => setSearchInput("")}
                      >
                        <CloseIcon width={16} height={16} />
                      </button>
                    )}
                  </div>
                  <div className="filter-row" role="group" aria-label="Suggestion filters">
                    {SUGGESTION_FILTERS.map((option) => (
                      <button
                        key={option.value}
                        type="button"
                        className={`filter-chip ${filter === option.value ? "filter-chip-active" : ""}`}
                        aria-pressed={filter === option.value}
                        onClick={() => setFilter(option.value)}
                      >
                        {option.label}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="list-meta">
                  <p className="muted small">
                    Showing {formatCount(Math.min(visibleLimit, filteredSuggestions.length))} of{" "}
                    {formatCount(filteredSuggestions.length)} suggestion
                    {filteredSuggestions.length === 1 ? "" : "s"}
                    {filter !== "all" || normalizedQuery ? " matching your filters" : ""}
                    {normalizedQuery ? ` for “${normalizedQuery}”` : ""} ·{" "}
                    {formatCount(data.counts.suggestion_count)} total
                  </p>
                  {(filter !== "all" || normalizedQuery) && (
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => {
                        setFilter("all");
                        setSearchInput("");
                      }}
                    >
                      Clear filters
                    </button>
                  )}
                </div>

                {filteredSuggestions.length === 0 ? (
                  <EmptyState title="No suggestions match these filters">
                    Try clearing the search or choosing another filter. Dismissed suggestions are in
                    the dismissed section below.
                  </EmptyState>
                ) : (
                  <>
                    <div className="card-list">
                      {filteredSuggestions.slice(0, visibleLimit).map((item) => {
                        const code = item.outlet.outlet_code;
                        const addKey = `add:${code}`;
                        const dismissKey = `dismiss:${code}`;
                        return (
                          <article className="card suggestion-card" key={code}>
                            <div className="outlet-card-top">
                              <div className="outlet-title-block">
                                <div className="outlet-meta-row">
                                  <span className="mono outlet-code">{code}</span>
                                  <Pill tone={item.outlet.town ? "neutral" : "warn"}>
                                    {item.outlet.town ??
                                      `Unmatched town · ${item.outlet.town_raw || "blank"}`}
                                  </Pill>
                                  {item.outlet.status ? (
                                    <Pill tone={statusTone(item.outlet.status)}>
                                      {item.outlet.status}
                                    </Pill>
                                  ) : (
                                    <Pill tone="neutral">Status unknown</Pill>
                                  )}
                                </div>
                                <h3>
                                  <Link to={`/outlets/${code}`}>{item.outlet.display_name}</Link>
                                </h3>
                                <p className="muted small">
                                  {item.outlet.outlet_type} · Owner:{" "}
                                  {item.outlet.owner_name || "not recorded"}
                                </p>
                              </div>
                              <div
                                className="score-block"
                                aria-label={`Rule points ${item.priority_score}`}
                              >
                                <span className="score-number score-warn">{item.priority_score}</span>
                                <span className="score-caption">rule pts</span>
                              </div>
                            </div>

                            <div className="chip-row">
                              {item.is_reactivation && <Pill tone="accent">Reactivation</Pill>}
                              {item.has_follow_up && (
                                <Pill tone="warn">
                                  {item.outlet.open_follow_ups > 0
                                    ? `${item.outlet.open_follow_ups} open follow-up${
                                        item.outlet.open_follow_ups === 1 ? "" : "s"
                                      }`
                                    : "Follow-up due"}
                                </Pill>
                              )}
                              {item.outlet.scope_basis !== "territory" && (
                                <Pill tone="accent">
                                  {scopeBasisShort(item.outlet.scope_basis)}
                                </Pill>
                              )}
                              {item.outlet.possible_duplicate_of && (
                                <Pill tone="warn">
                                  Possible duplicate of {item.outlet.possible_duplicate_of}
                                </Pill>
                              )}
                            </div>

                            <PickerFacts outlet={item.outlet} />

                            <SuggestionReasonList reasons={item.reasons} />

                            <div className="card-actions">
                              <button
                                type="button"
                                className="btn btn-primary btn-small"
                                onClick={() => void runMutation(addKey, () => api.addToMyDayPlan(code))}
                                disabled={pending !== null}
                                aria-label={`Add ${item.outlet.display_name} to today’s plan`}
                              >
                                <PlusIcon width={16} height={16} />
                                {pending === addKey ? "Adding…" : "Add to plan"}
                              </button>
                              <Link to={`/outlets/${code}`} className="btn btn-secondary btn-small">
                                Open brief
                              </Link>
                              <button
                                type="button"
                                className="btn btn-ghost btn-small"
                                onClick={() =>
                                  void runMutation(dismissKey, () =>
                                    api.dismissMyDaySuggestion(code),
                                  )
                                }
                                disabled={pending !== null}
                                aria-label={`Dismiss suggestion for ${item.outlet.display_name}`}
                              >
                                {pending === dismissKey ? "Dismissing…" : "Dismiss"}
                              </button>
                            </div>
                          </article>
                        );
                      })}
                    </div>

                    {visibleLimit < filteredSuggestions.length && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-block"
                        onClick={() => setVisibleLimit((limit) => limit + SUGGESTION_PAGE_SIZE)}
                      >
                        Show {Math.min(SUGGESTION_PAGE_SIZE, filteredSuggestions.length - visibleLimit)}{" "}
                        more suggestion
                        {filteredSuggestions.length - visibleLimit === 1 ? "" : "s"} (
                        {formatCount(filteredSuggestions.length - visibleLimit)} remaining)
                      </button>
                    )}
                  </>
                )}
              </>
            )}
          </section>

          <section className="section" aria-labelledby="manual-add-heading">
            <SectionHeading title="Add another outlet" />
            <div className="card manual-add-card">
              <p id="manual-add-heading" className="muted small card-intro">
                Search all {formatCount(data.counts.accessible_outlets)} outlets you can access for{" "}
                {bdm.name} ({formatCount(data.counts.territory_outlets)} territory +{" "}
                {formatCount(data.counts.linked_outlets)} linked by visit history or follow-up). Use this
                to override suggestions and add any outlet to today’s plan.
              </p>
              <div className="search-box">
                <SearchIcon width={18} height={18} />
                <input
                  type="search"
                  aria-label="Search accessible outlets to add"
                  placeholder="Search name, code, town, owner or type"
                  value={manualQuery}
                  onChange={(event) => setManualQuery(event.target.value)}
                  maxLength={100}
                />
                {manualQuery && (
                  <button
                    type="button"
                    className="icon-button"
                    aria-label="Clear outlet search"
                    onClick={() => setManualQuery("")}
                  >
                    <CloseIcon width={16} height={16} />
                  </button>
                )}
              </div>

              {!manualQuery.trim() ? (
                <p className="muted small manual-hint">
                  Start typing to search {formatCount(data.available_outlets.length - data.plan.length)}{" "}
                  accessible outlet
                  {data.available_outlets.length - data.plan.length === 1 ? "" : "s"} not currently in
                  today’s plan.
                </p>
              ) : manualMatches.length === 0 ? (
                <p className="muted small manual-hint">
                  No accessible outlet matches “{manualQuery.trim()}”.
                </p>
              ) : (
                <>
                  <div className="manual-list">
                    {manualMatches.slice(0, MANUAL_RESULT_LIMIT).map((outlet) => {
                      const code = outlet.outlet_code;
                      const inPlan = plannedCodes.has(code);
                      const addKey = `manual-add:${code}`;
                      return (
                        <div className="manual-row" key={code}>
                          <div className="manual-row-main">
                            <div className="outlet-meta-row">
                              <span className="mono outlet-code">{code}</span>
                              <Pill tone={outlet.town ? "neutral" : "warn"}>
                                {outlet.town ?? `Unmatched town · ${outlet.town_raw || "blank"}`}
                              </Pill>
                              {outlet.status ? (
                                <Pill tone={statusTone(outlet.status)}>{outlet.status}</Pill>
                              ) : (
                                <Pill tone="neutral">Status unknown</Pill>
                              )}
                              {outlet.scope_basis !== "territory" && (
                                <Pill tone="accent">{scopeBasisShort(outlet.scope_basis)}</Pill>
                              )}
                            </div>
                            <strong className="manual-name">{outlet.display_name}</strong>
                            <p className="muted small">
                              {outlet.outlet_type} · Owner: {outlet.owner_name || "not recorded"} ·{" "}
                              {outlet.recorded_billing.has_recorded_billing
                                ? `Recorded billing ${formatInr(
                                    outlet.recorded_billing.total_value,
                                  )} (${formatCount(outlet.recorded_billing.total_units)} units)`
                                : "No recorded billing"}
                            </p>
                          </div>
                          <div className="manual-row-actions">
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              disabled={inPlan || pending !== null}
                              onClick={() =>
                                void runMutation(addKey, () => api.addToMyDayPlan(code))
                              }
                            >
                              {inPlan
                                ? "In plan"
                                : pending === addKey
                                  ? "Adding…"
                                  : "Add to plan"}
                            </button>
                            <Link to={`/outlets/${code}`} className="btn btn-secondary btn-small">
                              Brief
                            </Link>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  <p className="muted small manual-hint">
                    Showing {formatCount(Math.min(MANUAL_RESULT_LIMIT, manualMatches.length))} of{" "}
                    {formatCount(manualMatches.length)} match
                    {manualMatches.length === 1 ? "" : "es"}
                    {manualMatches.length > MANUAL_RESULT_LIMIT ? " — refine the search to narrow it." : "."}
                  </p>
                </>
              )}
            </div>
          </section>

          {data.dismissed_suggestions.length > 0 && (
            <section className="section" aria-labelledby="dismissed-heading">
              <SectionHeading
                title="Dismissed by you"
                count={data.dismissed_suggestions.length}
              />
              <details className="card dismissed-card">
                <summary id="dismissed-heading">
                  <span>Dismissed suggestions</span>
                  <span className="count-badge">{data.dismissed_suggestions.length}</span>
                </summary>
                <p className="muted small card-intro">
                  Your judgment overrides the rules. Restore an outlet to put it back into suggestions
                  when it still meets an active rule.
                </p>
                <div className="dismissed-list">
                  {data.dismissed_suggestions.map((item) => {
                    const code = item.outlet.outlet_code;
                    const restoreKey = `restore:${code}`;
                    return (
                      <div className="dismissed-row" key={code}>
                        <div className="dismissed-main">
                          <span className="mono outlet-code">{code}</span>
                          <strong>{item.outlet.display_name}</strong>
                          <p className="muted small">
                            {item.outlet.outlet_type} ·{" "}
                            {item.outlet.town ?? "Unmatched town"} · Dismissed{" "}
                            {formatTimestamp(item.dismissed_at)} (system clock)
                          </p>
                          {item.dismiss_note && (
                            <p className="small">Note: “{item.dismiss_note}”</p>
                          )}
                          <p className="muted small">
                            Rules still triggered:{" "}
                            {item.reasons.map((reason) => reason.rule_label).join(", ") || "none"}
                          </p>
                        </div>
                        <div className="manual-row-actions">
                          <button
                            type="button"
                            className="btn btn-secondary btn-small"
                            onClick={() =>
                              void runMutation(restoreKey, () =>
                                api.restoreMyDaySuggestion(code),
                              )
                            }
                            disabled={pending !== null}
                            aria-label={`Restore suggestion for ${item.outlet.display_name}`}
                          >
                            {pending === restoreKey ? "Restoring…" : "Restore"}
                          </button>
                          <Link to={`/outlets/${code}`} className="btn btn-ghost btn-small">
                            Brief
                          </Link>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </details>
            </section>
          )}

          <section className="section" aria-labelledby="rules-heading">
            <SectionHeading
              title="Rules & settings"
              action={<span className="muted small">Transparent · configurable · not ML</span>}
            />
            <details className="card rules-card">
              <summary id="rules-heading">
                <span>How suggestions are produced & adjustable thresholds</span>
                <span className="rules-summary-hint">View / edit</span>
              </summary>
              <div className="rules-body">
                <p className="muted small card-intro">{data.rule_info.settings_note}</p>

                <form className="rule-form" onSubmit={submitRules} noValidate>
                  <h3>Your rule settings</h3>
                  <div className="rule-form-grid">
                    {RULE_FIELDS.map((field) => (
                      <div className="form-row" key={field.key}>
                        <label className="form-label" htmlFor={`rule-${field.key}`}>
                          {field.label}
                        </label>
                        <input
                          id={`rule-${field.key}`}
                          className="input"
                          type="number"
                          inputMode="numeric"
                          min={field.min}
                          max={field.max}
                          step={1}
                          value={ruleDraft ? ruleDraft[field.key] : ""}
                          onChange={(event) =>
                            setRuleDraft((current) =>
                              current
                                ? { ...current, [field.key]: event.target.value }
                                : current,
                            )
                          }
                          disabled={!ruleDraft || pending !== null}
                        />
                        <span className="muted small">{field.hint}</span>
                      </div>
                    ))}
                  </div>
                  {ruleError && (
                    <p className="form-error" role="alert">
                      {ruleError}
                    </p>
                  )}
                  <div className="button-row">
                    <button
                      type="submit"
                      className="btn btn-primary btn-small"
                      disabled={!ruleDraft || pending !== null}
                    >
                      {pending === "rules-save" ? "Saving…" : "Save & recalculate suggestions"}
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-small"
                      onClick={resetRules}
                      disabled={!ruleDraft || pending !== null}
                    >
                      {pending === "rules-reset" ? "Resetting…" : "Restore default values"}
                    </button>
                  </div>
                </form>

                <div className="rule-window-summary">
                  <p className="small">
                    <strong>Recent billing window now:</strong>{" "}
                    {data.rule_info.recent_window_months.length > 0
                      ? `${formatMonth(data.rule_info.recent_window_months[0])} – ${formatMonth(
                          data.rule_info.recent_window_months[data.rule_info.recent_window_months.length - 1],
                        )} (${data.rule_info.recent_months_effective} month${
                          data.rule_info.recent_months_effective === 1 ? "" : "s"
                        })`
                      : "No reporting months available"}
                  </p>
                  <p className="small">
                    <strong>Earlier months:</strong>{" "}
                    {data.rule_info.prior_window_months.length > 0
                      ? `${formatMonth(data.rule_info.prior_window_months[0])} – ${formatMonth(
                          data.rule_info.prior_window_months[data.rule_info.prior_window_months.length - 1],
                        )} (${data.rule_info.prior_window_months.length} month${
                          data.rule_info.prior_window_months.length === 1 ? "" : "s"
                        })`
                      : "None"}
                  </p>
                </div>

                <div className="rule-defs">
                  {data.rule_info.definitions.map((definition) => (
                    <div className="rule-def" key={definition.code}>
                      <div className="rule-def-head">
                        <h3>{definition.label}</h3>
                        <Pill tone={definition.category === "reactivation" ? "accent" : "info"}>
                          {definition.category === "reactivation" ? "Reactivation" : "Follow-up"}
                        </Pill>
                      </div>
                      <p className="small">{definition.summary}</p>
                      <p className="small">
                        <strong>Current rule:</strong> {definition.effective_rule}
                      </p>
                      <p className="muted small">Points: {definition.points}</p>
                      <p className="muted small">{definition.data_note}</p>
                    </div>
                  ))}
                </div>

                <p className="muted small rules-notice">{data.planning_notice}</p>
              </div>
            </details>
          </section>
        </>
      )}
    </div>
  );
}
