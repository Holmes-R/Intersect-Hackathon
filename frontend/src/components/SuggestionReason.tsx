import type { SuggestionReason } from "../types";
import { Pill } from "./States";

export function SuggestionReasonBlock({ reason }: { reason: SuggestionReason }) {
  const categoryLabel = reason.category === "reactivation" ? "Reactivation" : "Follow-up";
  return (
    <div className="rule-reason">
      <div className="rule-reason-head">
        <strong>{reason.rule_label}</strong>
        <span className={`reason-points`}>{reason.points} pts</span>
      </div>
      <div className="rule-reason-tags">
        <Pill tone={reason.category === "reactivation" ? "accent" : "info"}>{categoryLabel}</Pill>
        <span className="muted small">Rule: {reason.rule_code}</span>
      </div>
      <p className="rule-explanation">{reason.explanation}</p>
      <div className="evidence-head">Supporting values</div>
      <dl className="evidence-grid" aria-label={`Supporting values for ${reason.rule_label}`}>
        {reason.supporting_values.map((entry) => (
          <div key={`${reason.rule_code}-${entry.label}`}>
            <dt>{entry.label}</dt>
            <dd>{entry.value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export function SuggestionReasonList({
  reasons,
  className = "",
}: {
  reasons: SuggestionReason[];
  className?: string;
}) {
  if (reasons.length === 0) return null;
  return (
    <div className={`rule-reason-list ${className}`.trim()}>
      {reasons.map((reason) => (
        <SuggestionReasonBlock key={`${reason.rule_code}-${reason.rule_label}`} reason={reason} />
      ))}
    </div>
  );
}
