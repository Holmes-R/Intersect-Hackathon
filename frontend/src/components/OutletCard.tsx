import { useState } from "react";
import { Link } from "react-router-dom";
import type { CommitmentItem, OutletListItem } from "../types";
import { dueStateLabel, formatCount, formatInr, formatShortDate, scopeBasisShort, sourceLabel } from "../utils";
import { ChevronRightIcon } from "./Icons";
import { Pill } from "./States";

function scoreTone(score: number): "bad" | "warn" | "info" | "neutral" {
  if (score >= 60) return "bad";
  if (score >= 35) return "warn";
  if (score > 0) return "info";
  return "neutral";
}

export function OutletCard({ item }: { item: OutletListItem }) {
  const [showAllReasons, setShowAllReasons] = useState(false);
  const billing = item.recorded_billing;
  const reasons = showAllReasons ? item.priority_reasons : item.priority_reasons.slice(0, 2);
  const hiddenReasons = item.priority_reasons.length - reasons.length;

  return (
    <article className="card outlet-card">
      <div className="outlet-card-top">
        <div className="outlet-title-block">
          <div className="outlet-meta-row">
            <span className="mono outlet-code">{item.outlet_code}</span>
            <Pill tone={item.town ? "neutral" : "warn"}>
              {item.town ?? `Unmatched town · ${item.town_raw || "blank"}`}
            </Pill>
            {item.status ? (
              <Pill tone={item.status === "Active" ? "good" : item.status === "Dormant" ? "warn" : "bad"}>
                {item.status}
              </Pill>
            ) : (
              <Pill tone="neutral">Status unknown</Pill>
            )}
          </div>
          <h3>
            <Link to={`/outlets/${item.outlet_code}`}>{item.display_name}</Link>
          </h3>
          <p className="muted small">
            {item.outlet_type} · Owner: {item.owner_name || "not recorded"}
          </p>
        </div>
        <div className="score-block" aria-label={`Priority score ${item.priority_score}`}>
          <span className={`score-number score-${scoreTone(item.priority_score)}`}>{item.priority_score}</span>
          <span className="score-caption">priority</span>
        </div>
      </div>

      <div className="chip-row">
        {item.scope_basis !== "territory" && (
          <Pill tone="accent">{scopeBasisShort(item.scope_basis)}</Pill>
        )}
        {item.open_follow_ups > 0 && (
          <Pill tone={item.overdue_follow_ups > 0 ? "bad" : "warn"}>
            {item.overdue_follow_ups > 0
              ? `${item.overdue_follow_ups} overdue follow-up${item.overdue_follow_ups === 1 ? "" : "s"}`
              : `${item.open_follow_ups} open follow-up${item.open_follow_ups === 1 ? "" : "s"}`}
          </Pill>
        )}
        {item.possible_duplicate_of && (
          <Pill tone="warn">Possible duplicate of {item.possible_duplicate_of}</Pill>
        )}
      </div>

      <dl className="mini-stats">
        <div>
          <dt>Recorded billing</dt>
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
              <span className="muted">No recorded billing</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Last recorded visit</dt>
          <dd>
            {item.last_recorded_visit_date ? (
              <>
                {formatShortDate(item.last_recorded_visit_date)}
                <span className="muted"> · {sourceLabel(item.last_visit_source)}</span>
              </>
            ) : (
              <span className="muted">None recorded</span>
            )}
          </dd>
        </div>
      </dl>

      {item.priority_reasons.length > 0 && (
        <div className="reason-list">
          {reasons.map((reason) => (
            <div className="reason" key={reason.code}>
              <span className="reason-points">+{reason.points}</span>
              <div>
                <strong>{reason.label}</strong>
                <p>{reason.detail}</p>
              </div>
            </div>
          ))}
          {hiddenReasons > 0 && (
            <button
              type="button"
              className="link-button"
              onClick={() => setShowAllReasons(true)}
            >
              Show {hiddenReasons} more reason{hiddenReasons === 1 ? "" : "s"}
            </button>
          )}
          {showAllReasons && item.priority_reasons.length > 2 && (
            <button
              type="button"
              className="link-button"
              onClick={() => setShowAllReasons(false)}
            >
              Show fewer reasons
            </button>
          )}
        </div>
      )}

      {item.priority_reasons.length === 0 && (
        <p className="muted small quiet-row">
          No active priority signals. Recently visited with no billing or follow-up flags.
        </p>
      )}

      <Link to={`/outlets/${item.outlet_code}`} className="card-footer-link">
        Open outlet brief <ChevronRightIcon width={16} height={16} />
      </Link>
    </article>
  );
}

export function FollowUpSummary({ item }: { item: CommitmentItem }) {
  return (
    <div className="followup-mini">
      <div>
        <strong>{item.description}</strong>
        <p className="muted small">
          Due {formatShortDate(item.due_date)} · {dueStateLabel(item.due_state, item.days_until_due)}
        </p>
      </div>
    </div>
  );
}
