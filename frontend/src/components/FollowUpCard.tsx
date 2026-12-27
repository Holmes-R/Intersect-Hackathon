import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import type { CommitmentItem } from "../types";
import { dueStateLabel, formatShortDate, formatTimestamp } from "../utils";

type Mode = "idle" | "complete" | "reschedule";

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

export function FollowUpCard({
  item,
  businessDate,
  onChanged,
  showOutletLink = true,
}: {
  item: CommitmentItem;
  businessDate: string;
  onChanged: (updated: CommitmentItem) => void | Promise<void>;
  showOutletLink?: boolean;
}) {
  const [mode, setMode] = useState<Mode>("idle");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [newDate, setNewDate] = useState(
    item.due_date < businessDate ? businessDate : item.due_date,
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isOpen = item.status === "open";

  async function submitComplete() {
    const outcome = note.trim();
    if (!outcome) {
      setError("Record a short outcome before marking this follow-up complete.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateFollowUp(item.id, {
        action: "complete",
        completion_note: outcome,
      });
      await onChanged(updated);
      setMode("idle");
      setNote("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not complete the follow-up.");
    } finally {
      setSaving(false);
    }
  }

  async function submitReschedule() {
    if (!newDate) {
      setError("Choose a new due date.");
      return;
    }
    if (newDate < businessDate) {
      setError(
        `New due date cannot be before the demo business date (${formatShortDate(businessDate)}).`,
      );
      return;
    }
    if (!reason.trim()) {
      setError("Record a short reason for rescheduling this follow-up.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateFollowUp(item.id, {
        action: "reschedule",
        due_date: newDate,
        reschedule_reason: reason.trim(),
      });
      await onChanged(updated);
      setMode("idle");
      setReason("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reschedule the follow-up.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <article className={`card followup-card ${isOpen ? "" : "followup-done"}`}>
      <div className="followup-head">
        <div>
          <span className="mono small muted">{item.commitment_ref}</span>
          <h3>{item.description}</h3>
        </div>
        <span className={`pill pill-${dueTone(item)}`}>
          {isOpen ? dueStateLabel(item.due_state, item.days_until_due) : "Completed"}
        </span>
      </div>

      <p className="followup-meta">
        {showOutletLink ? (
          <Link to={`/outlets/${item.outlet_code}`} className="text-link">
            {item.outlet_display_name}
          </Link>
        ) : (
          <span>{item.outlet_display_name}</span>
        )}
        <span className="muted"> · {item.outlet_code}</span>
      </p>
      <p className="muted small">
        Due {formatShortDate(item.due_date)}
        {item.responsible_person ? ` · Responsible: ${item.responsible_person}` : ""}
        {item.source_visit_ref ? " · Originating visit:" : ""}{" "}
        {item.source_visit_ref &&
          (item.source_visit_id ? (
            <Link to={`/visits/${item.source_visit_id}`} className="text-link">
              {item.source_visit_ref}
            </Link>
          ) : (
            item.source_visit_ref
          ))}
      </p>
      {item.rescheduled_at && item.previous_due_date && (
        <p className="followup-reschedule small">
          Rescheduled from {formatShortDate(item.previous_due_date)}
          {item.reschedule_reason ? ` — “${item.reschedule_reason}”` : ""} (
          {formatTimestamp(item.rescheduled_at)}, system clock)
        </p>
      )}
      <p className="muted small">
        Saved {formatTimestamp(item.created_at)} (system clock)
      </p>
      {item.status === "done" && (
        <p className="small completed-note">
          Completed {formatTimestamp(item.completed_at)} (system clock)
          {item.completion_note ? ` — Outcome: ${item.completion_note}` : ""}
        </p>
      )}

      {isOpen && mode === "idle" && (
        <div className="button-row">
          <button
            type="button"
            className="btn btn-primary btn-small"
            onClick={() => {
              setError(null);
              setMode("complete");
            }}
          >
            Mark complete
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => {
              setError(null);
              setNewDate(item.due_date < businessDate ? businessDate : item.due_date);
              setMode("reschedule");
            }}
          >
            Reschedule
          </button>
        </div>
      )}

      {isOpen && mode === "complete" && (
        <form
          className="inline-form"
          onSubmit={(event) => {
            event.preventDefault();
            void submitComplete();
          }}
        >
          <label className="form-label" htmlFor={`complete-note-${item.id}`}>
            Completion outcome <span className="required">Required</span>
          </label>
          <input
            id={`complete-note-${item.id}`}
            className="input"
            type="text"
            maxLength={500}
            required
            placeholder="e.g. Price list shared; owner confirmed"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            disabled={saving}
          />
          <p className="muted small">Stored as the self-reported outcome of this action.</p>
          <div className="button-row">
            <button type="submit" className="btn btn-primary btn-small" disabled={saving}>
              {saving ? "Saving…" : "Confirm complete"}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={() => setMode("idle")}
              disabled={saving}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {isOpen && mode === "reschedule" && (
        <form
          className="inline-form"
          onSubmit={(event) => {
            event.preventDefault();
            void submitReschedule();
          }}
        >
          <label className="form-label" htmlFor={`reschedule-date-${item.id}`}>
            New due date <span className="required">Required</span>
          </label>
          <input
            id={`reschedule-date-${item.id}`}
            className="input"
            type="date"
            min={businessDate}
            value={newDate}
            onChange={(event) => setNewDate(event.target.value)}
            disabled={saving}
            required
          />
          <label className="form-label" htmlFor={`reschedule-reason-${item.id}`}>
            Reason for rescheduling <span className="required">Required</span>
          </label>
          <input
            id={`reschedule-reason-${item.id}`}
            className="input"
            type="text"
            maxLength={500}
            required
            placeholder="e.g. Owner asked to move the visit to Monday"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            disabled={saving}
          />
          <p className="muted small">
            Demo business date is {formatShortDate(businessDate)}. The previous due date, reason and
            timestamp are stored.
          </p>
          <div className="button-row">
            <button type="submit" className="btn btn-primary btn-small" disabled={saving}>
              {saving ? "Saving…" : "Save new date"}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-small"
              onClick={() => setMode("idle")}
              disabled={saving}
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </article>
  );
}
