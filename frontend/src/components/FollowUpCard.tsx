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
  const [newDate, setNewDate] = useState(item.due_date < businessDate ? businessDate : item.due_date);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isOpen = item.status === "open";

  async function submitComplete() {
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateFollowUp(item.id, {
        action: "complete",
        completion_note: note.trim() || undefined,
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
      setError(`New due date cannot be before the demo business date (${formatShortDate(businessDate)}).`);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateFollowUp(item.id, {
        action: "reschedule",
        due_date: newDate,
      });
      await onChanged(updated);
      setMode("idle");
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
        {item.source_visit_ref ? ` · from visit ${item.source_visit_ref}` : ""}
        {" · "}saved {formatTimestamp(item.created_at)} (system clock)
      </p>
      {item.status === "done" && (
        <p className="small completed-note">
          Completed {formatTimestamp(item.completed_at)} (system clock)
          {item.completion_note ? ` — ${item.completion_note}` : ""}
        </p>
      )}

      {isOpen && mode === "idle" && (
        <div className="button-row">
          <button type="button" className="btn btn-primary btn-small" onClick={() => setMode("complete")}>
            Mark complete
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => {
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
            Completion note <span className="muted">(optional)</span>
          </label>
          <input
            id={`complete-note-${item.id}`}
            className="input"
            type="text"
            maxLength={500}
            placeholder="e.g. Price list shared, owner confirmed"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            disabled={saving}
          />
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
            New due date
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
          <p className="muted small">Demo business date is {formatShortDate(businessDate)}.</p>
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
