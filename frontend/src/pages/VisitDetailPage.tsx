import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import type { WorkflowVisitResponse } from "../types";
import { formatShortDate, formatTimestamp } from "../utils";
import { FollowUpCard } from "../components/FollowUpCard";
import { VisitEvidenceList } from "../components/VisitEvidenceList";
import { ConversationDetailCard } from "../components/ConversationDetailCard";
import { EvidencePhotoCards } from "../components/EvidencePhotos";
import {
  EmptyState,
  ErrorBlock,
  InlineNotice,
  LoadingBlock,
  Pill,
  SectionHeading,
} from "../components/States";

export function VisitDetailPage() {
  const { visitId } = useParams();
  const numericId = Number(visitId);
  const [data, setData] = useState<WorkflowVisitResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!Number.isInteger(numericId) || numericId <= 0) {
      setError(new Error("Visit id is not valid."));
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .visitDetail(numericId, controller.signal)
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
  }, [numericId, reloadKey]);

  const reload = useCallback(() => {
    setReloadKey((key) => key + 1);
  }, []);

  if (error) {
    return (
      <div className="page page-visit-detail">
        <Link to="/follow-ups" className="back-link">
          ← Back to follow-ups
        </Link>
        <ErrorBlock error={error} onRetry={reload} title="Could not load this visit" />
      </div>
    );
  }

  if (loading && !data) {
    return (
      <div className="page page-visit-detail">
        <LoadingBlock label="Loading visit details…" />
      </div>
    );
  }

  if (!data) return null;
  const { summary } = data;

  return (
    <div className="page page-visit-detail">
      <Link to="/follow-ups" className="back-link">
        ← Back to follow-ups
      </Link>

      <section className="hero-card hero-compact">
        <span className="eyebrow">Structured visit record · demo</span>
        <h1>
          {summary.outlet_display_name} <span className="mono hero-code">{summary.outlet_code}</span>
        </h1>
        <p>
          Visit {summary.visit_ref} · {formatShortDate(summary.visit_date)} · Owner:{" "}
          {summary.owner_name || "not recorded"} · {summary.outlet_type}
          {summary.town ? ` · ${summary.town}` : ""}
        </p>
        <div className="chip-row">
          <Pill tone={summary.outcome === "conversation_completed" ? "good" : "warn"}>
            {summary.outcome_label}
          </Pill>
          <Pill tone="neutral">Demo app record · not verified attendance</Pill>
        </div>
      </section>

      <InlineNotice tone="demo">
        <strong>Structured demo visit.</strong> This record was entered in the guided workflow and is
        self-reported. It is separate from imported historical visits. Evidence signals are listed
        separately below and none is proof of a conversation on its own.
      </InlineNotice>

      <div className="button-row">
        <Link to={`/outlets/${summary.outlet_code}`} className="btn btn-secondary btn-small">
          Open outlet brief
        </Link>
        <Link to="/follow-ups" className="btn btn-ghost btn-small">
          All follow-ups
        </Link>
      </div>

      <SectionHeading title="What was agreed" />
      <article className="card visit-detail-card">
        <dl className="workflow-summary-grid">
          <div>
            <dt>Outcome</dt>
            <dd>{summary.outcome_label}</dd>
          </div>
          <div>
            <dt>Blocker</dt>
            <dd>{summary.blocker ?? <span className="muted">Not recorded</span>}</dd>
          </div>
          <div>
            <dt>Order interest (not a fulfilled order)</dt>
            <dd>{summary.order_interest_label ?? <span className="muted">Not recorded</span>}</dd>
          </div>
          <div>
            <dt>Collection discussion (not verified payment)</dt>
            <dd>
              {summary.collection_discussion_label ?? (
                <span className="muted">Not recorded</span>
              )}
            </dd>
          </div>
          {summary.collection_note && (
            <div className="workflow-summary-wide">
              <dt>Collection discussion note</dt>
              <dd>{summary.collection_note}</dd>
            </div>
          )}
          <div className="workflow-summary-wide">
            <dt>Agreed action</dt>
            <dd>{summary.agreed_action ?? <span className="muted">Not recorded</span>}</dd>
          </div>
          <div>
            <dt>Responsible person</dt>
            <dd>{summary.responsible_person ?? <span className="muted">Not recorded</span>}</dd>
          </div>
          <div>
            <dt>Follow-up date</dt>
            <dd>
              {summary.follow_up_date ? (
                formatShortDate(summary.follow_up_date)
              ) : (
                <span className="muted">Not recorded</span>
              )}
            </dd>
          </div>
          {summary.outcome_note && (
            <div className="workflow-summary-wide">
              <dt>Visit / conversation note</dt>
              <dd>{summary.outcome_note}</dd>
            </div>
          )}
          <div>
            <dt>Shopkeeper acknowledgement</dt>
            <dd>
              {summary.acknowledgement_label}
              {summary.acknowledgement_ref ? ` · ${summary.acknowledgement_ref}` : ""}
              {summary.acknowledgement_note ? ` — ${summary.acknowledgement_note}` : ""}
              <span className="workflow-field-note">
                {" "}
                Separate signal only; simulated provider is not a real independent acknowledgement.
              </span>
            </dd>
          </div>
          <div>
            <dt>Manager review</dt>
            <dd>
              {summary.review_status_label}
              {summary.review_note ? ` — ${summary.review_note}` : ""}
            </dd>
          </div>
          {summary.missing_photo_reason && (
            <div className="workflow-summary-wide">
              <dt>Missing photo reason</dt>
              <dd>{summary.missing_photo_reason}</dd>
            </div>
          )}
          {summary.missing_location_reason && (
            <div className="workflow-summary-wide">
              <dt>Missing location reason</dt>
              <dd>{summary.missing_location_reason}</dd>
            </div>
          )}
        </dl>
        <p className="muted small">
          Recorded {formatTimestamp(data.visit.created_at)} (system clock). Visit date is the demo
          business date when saved.
        </p>
      </article>

      {summary.photos.length > 0 ? (
        <section className="section" aria-label="Camera photo evidence">
          <EvidencePhotoCards photos={summary.photos} heading="Camera photo evidence" />
        </section>
      ) : (
        <p className="muted small">
          No camera photo evidence attached.
          {summary.missing_photo_reason ? ` Recorded reason: ${summary.missing_photo_reason}` : ""}
        </p>
      )}

      <section className="section" aria-label="Evidence">
        <VisitEvidenceList evidence={summary.evidence} limitations={summary.limitations} />
      </section>

      <section className="section" aria-label="Conversation recording and AI context">
        {summary.conversation ? (
          <ConversationDetailCard
            detail={summary.conversation}
            viewer="bdm"
            heading="Conversation recording & AI context (supporting only)"
          />
        ) : (
          <p className="muted small">
            No conversation recording, transcript or AI analysis is attached to this visit.
          </p>
        )}
      </section>

      <SectionHeading
        title="Follow-ups created from this visit"
        count={summary.created_follow_ups.length}
      />
      {summary.created_follow_ups.length === 0 ? (
        <EmptyState title="No follow-ups created from this visit">
          This outcome did not produce a follow-up commitment.
        </EmptyState>
      ) : (
        <div className="card-list">
          {summary.created_follow_ups.map((item) => (
            <FollowUpCard
              key={item.id}
              item={item}
              businessDate={data.summary.visit_date}
              onChanged={reload}
            />
          ))}
        </div>
      )}

      {summary.completed_follow_ups.length > 0 && (
        <>
          <SectionHeading
            title="Follow-ups completed during this visit"
            count={summary.completed_follow_ups.length}
          />
          <div className="card-list">
            {summary.completed_follow_ups.map((item) => (
              <FollowUpCard
                key={item.id}
                item={item}
                businessDate={summary.visit_date}
                onChanged={reload}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
