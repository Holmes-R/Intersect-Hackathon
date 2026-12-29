import { useEffect, useId, useState, type ReactNode } from "react";
import { ApiError, api } from "../api";
import { Help } from "../help/Help";
import type {
  ConversationFieldSuggestionItem,
  ConversationRecordingDetailResponse,
} from "../types";
import { formatShortDate, formatTimestamp } from "../utils";
import { AlertIcon, ChevronRightIcon } from "./Icons";
import { InlineNotice, Pill } from "./States";

function recordingStatusLabel(status: string): string {
  switch (status) {
    case "uploaded":
      return "Uploaded privately";
    case "audio_purged":
      return "Audio purged (retention)";
    default:
      return status.replaceAll("_", " ");
  }
}

function suggestionValue(item: ConversationFieldSuggestionItem): string {
  if (item.status === "accepted") return item.final_value ?? item.suggested_value;
  return item.suggested_value;
}

export function ConversationDetailCard({
  detail,
  viewer = "bdm",
  heading = "Conversation details",
}: {
  detail: ConversationRecordingDetailResponse;
  viewer?: "bdm" | "manager";
  heading?: string;
}) {
  const { recording, consent, transcript, analysis } = detail;
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [audioLoading, setAudioLoading] = useState(false);
  const [audioError, setAudioError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const sectionId = useId();
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const audioOpen = expanded.has("recording");

  function section(key: string, label: string, content: ReactNode) {
    const open = expanded.has(key);
    const panelId = `${sectionId}-${key}`;
    return (
      <div className="conversation-toggle-section">
        <button type="button" className="conversation-toggle-button"
          aria-expanded={open} aria-controls={panelId}
          onClick={() => setExpanded(current => {
            const next = new Set(current);
            if (next.has(key)) next.delete(key);
            else next.add(key);
            return next;
          })}>
          <span>{label}</span>
          <ChevronRightIcon width={16} height={16} aria-hidden="true" />
        </button>
        <div id={panelId} hidden={!open} className="conversation-toggle-content">
          {content}
        </div>
      </div>
    );
  }

  useEffect(() => {
    if (!audioOpen || !recording.audio_available) {
      setAudioUrl(null);
      return;
    }
    const controller = new AbortController();
    let createdUrl: string | null = null;
    setAudioLoading(true);
    setAudioError(null);
    api
      .conversationAudio(recording.audio_endpoint, {
        manager: viewer === "manager",
        signal: controller.signal,
      })
      .then((blob) => {
        if (controller.signal.aborted) return;
        createdUrl = URL.createObjectURL(blob);
        setAudioUrl(createdUrl);
        setAudioLoading(false);
      })
      .catch((error) => {
        if ((error as { name?: string }).name === "AbortError") return;
        setAudioError(
          error instanceof ApiError
            ? error.detail
            : "Could not load the conversation audio recording.",
        );
        setAudioLoading(false);
      });
    return () => {
      controller.abort();
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [audioOpen, recording.audio_available, recording.audio_endpoint, reloadKey, viewer]);

  const acceptedSuggestions = analysis?.suggestions.filter((item) => item.status === "accepted") ?? [];
  const pendingSuggestions = analysis?.suggestions.filter((item) => item.status === "pending") ?? [];
  const rejectedSuggestions = analysis?.suggestions.filter((item) => item.status === "rejected") ?? [];
  const acceptedRecommendations =
    analysis?.follow_up_recommendations.filter((item) => item.status === "accepted") ?? [];
  const pendingRecommendations =
    analysis?.follow_up_recommendations.filter((item) => item.status === "pending") ?? [];
  const rejectedRecommendations =
    analysis?.follow_up_recommendations.filter((item) => item.status === "rejected") ?? [];

  return (
    <article className="card conversation-detail-card">
      <div className="conversation-detail-head">
        <div>
          <h3>{heading} <Help topic="conversation-ai.saved-context" label="saved conversation" /></h3>
          <p className="muted small">
            Demo data · not proof of visit
            {transcript?.is_mock ? " · Mock transcript" : ""}
            {analysis?.stale ? " · Analysis out of date" : ""}
          </p>
          <p className="muted small">
            {recording.audio_available ? `${Math.round(recording.duration_seconds)}s audio` : "Audio unavailable"}
            {analysis ? ` · ${analysis.insights.length} insight${analysis.insights.length === 1 ? "" : "s"} · ${acceptedRecommendations.length} accepted follow-up${acceptedRecommendations.length === 1 ? "" : "s"}` : ""}
          </p>
        </div>
      </div>

      {section("recording", "Recording & consent", <>
          <dl className="conversation-meta-grid">
            <div>
              <dt>Recording / consent</dt>
              <dd>{recording.recording_ref} · {consent.consent_ref}</dd>
            </div>
            <div>
              <dt>Captured on device</dt>
              <dd>{formatTimestamp(recording.captured_at_client)}</dd>
            </div>
            <div>
              <dt>Received by server</dt>
              <dd>{formatTimestamp(recording.received_at_server)}</dd>
            </div>
            <div>
              <dt>Duration</dt>
              <dd>{Math.round(recording.duration_seconds)}s</dd>
            </div>
            <div>
              <dt>File</dt>
              <dd>
                {recording.mime_type} · {(recording.size_bytes / 1024).toFixed(1)} KB
              </dd>
            </div>
            <div>
              <dt>Consent</dt>
              <dd>
                {consent.consent_method} · {formatTimestamp(consent.consented_at_client)}
                {consent.note ? ` — ${consent.note}` : ""}
              </dd>
            </div>
            <div>
              <dt>Recording status</dt>
              <dd>
                {recordingStatusLabel(recording.status)}
                {recording.audio_purged_at
                  ? ` · purged ${formatTimestamp(recording.audio_purged_at)}`
                  : ""}
              </dd>
            </div>
          </dl>

          <div className="conversation-playback">
            <strong className="small">Private audio playback</strong>
            {audioLoading && (
              <p className="muted small" role="status">
                Loading recording audio…
              </p>
            )}
            {audioError && (
              <p className="form-error" role="alert">
                <AlertIcon width={15} height={15} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                {audioError}
                <button
                  type="button"
                  className="btn btn-ghost btn-small"
                  style={{ marginLeft: 8 }}
                  onClick={() => setReloadKey((key) => key + 1)}
                >
                  Retry audio
                </button>
              </p>
            )}
            {audioUrl && (
              <audio controls src={audioUrl} className="recorder-audio" preload="metadata">
                Your browser does not support audio playback.
              </audio>
            )}
            {!recording.audio_available && (
              <p className="muted small">
                Audio bytes are not available (deleted or purged by the configured retention policy).
                Transcript and analysis context, when present, remain labelled below.
              </p>
            )}
            <p className="muted small">{recording.limitation}</p>
          </div>

      </>)}

      {transcript ? <>
        {section("transcript", "Transcript", <>
              <div className="workflow-subcard-head">
                <div className="chip-row">
                  <Pill tone="neutral">{transcript.language_label}</Pill>
                  {transcript.is_mock && <Pill tone="warn">Demo / mock provider</Pill>}
                  {transcript.pii_redacted && <Pill tone="info">PII masked</Pill>}
                  {(transcript.is_edited || transcript.translation_edited) && (
                    <Pill tone="good">Edited by BDM</Pill>
                  )}
                </div>
              </div>
              <p className="muted small">{transcript.notice}</p>
              <div className="conversation-quote-block">
                <span className="muted small">
                  Transcript{transcript.is_edited ? " (BDM-reviewed)" : " (AI-generated)"}
                </span>
                <p className="small">{transcript.transcript}</p>
              </div>
              <p className="muted small">
                Transcription provider: {transcript.provider_label}
              </p>
        </>)}
        {section("translation", "English translation", <>
              <div className="conversation-quote-block">
                <span className="muted small">
                  English translation{transcript.translation_edited ? " (BDM-reviewed)" : " (AI-generated)"}
                </span>
                <p className="small">{transcript.translation || <span className="muted">Not provided</span>}</p>
              </div>
        </>)}
      </> : <p className="muted small">No transcript attached.</p>}

      {analysis ? <>
        {section("analysis", "AI conversation analysis", <>
              <div className="workflow-subcard-head">
                <strong>AI conversation analysis</strong>
                <div className="chip-row">
                  {analysis.is_mock && <Pill tone="warn">Rule-based demo AI</Pill>}
                  {analysis.stale && <Pill tone="bad">Stale — transcript changed</Pill>}
                  <Pill tone="neutral">{analysis.insights.length} insight(s)</Pill>
                </div>
              </div>
              <p className="muted small">
                {analysis.provider_label}{analysis.limitation && analysis.limitation !== analysis.provider_label ? `. ${analysis.limitation}` : ""}
              </p>
              {analysis.stale && (
                <InlineNotice tone="warn">
                  The transcript was edited after this analysis was extracted; these insights and suggestions
                  may be outdated.
                </InlineNotice>
              )}
        </>)}
        {section("summary", "AI summary", <div className="ai-summary-box">
          <p className="small">{analysis.summary}</p>
        </div>)}
        {section("insights", `AI-extracted insights (${analysis.insights.length})`, <>
              {analysis.insights.length === 0 ? <p className="muted small">No insights extracted.</p> : (
                <>
                  <ul className="insight-list">
                    {analysis.insights.map((insight) => (
                      <li key={insight.id} className="insight-item">
                        <div className="insight-head">
                          <Pill tone="info">{insight.category_label}</Pill>
                          {insight.topic && <span className="muted small">Topic: {insight.topic}</span>}
                        </div>
                        <p className="small">{insight.text}</p>
                        <blockquote className="excerpt-quote">
                          <span className="muted small">Cited transcript excerpt</span>
                          <p>{insight.excerpt}</p>
                        </blockquote>
                      </li>
                    ))}
                  </ul>
                </>
              )}
        </>)}
        {section("fields", `BDM-reviewed field suggestions (${analysis.suggestions.length})`, <>
              {analysis.suggestions.length === 0 && <p className="muted small">No field suggestions.</p>}
              {acceptedSuggestions.length > 0 && (
                <div className="ai-applied-list">
                  <strong className="small">Accepted by BDM</strong>
                  <ul className="plain-list">
                    {acceptedSuggestions.map((item) => (
                      <li key={item.id} className="small">
                        <Pill tone="good">Accepted</Pill> <strong>{item.field_label}:</strong>{" "}
                        {suggestionValue(item)}
                        {item.reviewed_at ? ` · reviewed ${formatTimestamp(item.reviewed_at)}` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {pendingSuggestions.length > 0 && (
                <div className="ai-applied-list">
                  <strong className="small">Pending BDM review (not applied)</strong>
                  <ul className="plain-list">
                    {pendingSuggestions.map((item) => (
                      <li key={item.id} className="small">
                        <Pill tone="warn">Pending</Pill> <strong>{item.field_label}:</strong>{" "}
                        <span className="muted">{item.suggested_value}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {rejectedSuggestions.length > 0 && (
                <div className="ai-applied-list">
                  <strong className="small">Rejected by BDM</strong>
                  <ul className="plain-list">
                    {rejectedSuggestions.map((item) => (
                      <li key={item.id} className="small">
                        <Pill tone="bad">Rejected</Pill> <strong>{item.field_label}:</strong>{" "}
                        <span className="muted">{item.suggested_value}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

        </>)}
        {section("followups", `Follow-up recommendations (${analysis.follow_up_recommendations.length})`, <>
              {analysis.follow_up_recommendations.length === 0 && <p className="muted small">No follow-up recommendations.</p>}
              {acceptedRecommendations.length > 0 && (
                <div className="ai-applied-list">
                  <strong className="small">Accepted — persistent follow-ups</strong>
                  <ul className="plain-list">
                    {acceptedRecommendations.map((item) => (
                      <li key={item.id} className="small">
                        <Pill tone="good">Accepted</Pill> <strong>{item.title}:</strong>{" "}
                        {item.final_action ?? item.suggested_action} · due{" "}
                        {formatShortDate(item.final_due_date ?? item.suggested_due_date)} ·{" "}
                        {item.final_responsible ?? item.suggested_responsible}
                        {item.commitment_id ? ` · follow-up #${item.commitment_id}` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {pendingRecommendations.length > 0 && (
                <div className="ai-applied-list">
                  <strong className="small">Pending BDM review (no follow-up created)</strong>
                  <ul className="plain-list">
                    {pendingRecommendations.map((item) => (
                      <li key={item.id} className="small">
                        <Pill tone="warn">Pending</Pill> <strong>{item.title}:</strong>{" "}
                        {item.suggested_action} · suggested due {formatShortDate(item.suggested_due_date)}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {rejectedRecommendations.length > 0 && (
                <div className="ai-applied-list">
                  <strong className="small">Rejected by BDM</strong>
                  <ul className="plain-list">
                    {rejectedRecommendations.map((item) => (
                      <li key={item.id} className="small">
                        <Pill tone="bad">Rejected</Pill> <strong>{item.title}:</strong>{" "}
                        <span className="muted">{item.suggested_action}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
        </>)}
      </> : <p className="muted small">No AI analysis attached.</p>}

      {detail.limitations.length > 0 && section("limitations", "Evidence & recording limitations",
        <div className="workflow-limitations">
          <ul>
            {detail.limitations.map((line, index) => <li key={index}>{line}</li>)}
          </ul>
        </div>
      )}
    </article>
  );
}
