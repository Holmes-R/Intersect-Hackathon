import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api";
import type {
  CollectionDiscussion,
  ConversationFieldSuggestionItem,
  ConversationFollowUpRecommendationItem,
  ConversationRecordingDetailResponse,
  FieldSuggestionField,
  OrderInterest,
  WorkflowContext,
  WorkflowOutcome,
  WorkflowStep,
} from "../types";
import { formatShortDate, formatTimestamp } from "../utils";
import type { WorkflowDraft } from "./VisitWorkflow";
import { AlertIcon, ShieldIcon } from "./Icons";
import { InlineNotice, Pill } from "./States";

type MicState = "idle" | "requesting" | "recording" | "paused" | "stopped" | "error";

const LANGUAGE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "ta-en", label: "Tanglish / mixed Tamil + English" },
  { value: "ta", label: "Tamil" },
  { value: "en", label: "English" },
  { value: "", label: "Not specified (auto)" },
];

const MAX_RECORDING_SECONDS = 600;

function makeRecordingId(): string {
  const random =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  return `rec-${random}`;
}

function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function pickAudioMimeType(): string {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return "";
  }
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4",
    "audio/mp4;codecs=mp4a.40.2",
  ];
  return candidates.find((candidate) => MediaRecorder.isTypeSupported(candidate)) ?? "";
}

function extensionForMime(baseMime: string): string {
  switch (baseMime) {
    case "audio/ogg":
      return "ogg";
    case "audio/mp4":
    case "audio/m4a":
    case "audio/x-m4a":
      return "m4a";
    case "audio/mpeg":
      return "mp3";
    case "audio/wav":
    case "audio/x-wav":
      return "wav";
    case "audio/aac":
      return "aac";
    default:
      return "webm";
  }
}

function suggestionTone(status: string): "good" | "warn" | "bad" | "neutral" {
  if (status === "accepted") return "good";
  if (status === "rejected") return "bad";
  return "warn";
}

export function ConversationWorkflow({
  draft,
  updateDraft,
  workflow,
  businessDate,
  goToStep,
  setStepError,
}: {
  draft: WorkflowDraft;
  updateDraft: (patch: Partial<WorkflowDraft>) => void;
  workflow: WorkflowContext;
  businessDate: string;
  goToStep: (step: WorkflowStep) => void;
  setStepError: (message: string | null) => void;
}) {
  const [detail, setDetail] = useState<ConversationRecordingDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const detailRef = useRef<ConversationRecordingDetailResponse | null>(null);
  detailRef.current = detail;
  const draftRef = useRef(draft);
  draftRef.current = draft;

  // ---- Consent step ----
  const [consentChecked, setConsentChecked] = useState(false);
  const [consentMethod, setConsentMethod] = useState<"verbal" | "written">("verbal");
  const [consentNote, setConsentNote] = useState("");
  const [consentBusy, setConsentBusy] = useState(false);
  const [consentError, setConsentError] = useState<string | null>(null);
  const [consentMessage, setConsentMessage] = useState<string | null>(null);

  // ---- Recording state ----
  const [micState, setMicState] = useState<MicState>("idle");
  const micStateRef = useRef<MicState>("idle");
  const updateMicState = useCallback((next: MicState) => {
    micStateRef.current = next;
    setMicState(next);
  }, []);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [recordingBlob, setRecordingBlob] = useState<Blob | null>(null);
  const [localAudioUrl, setLocalAudioUrl] = useState<string | null>(null);
  const [serverAudioUrl, setServerAudioUrl] = useState<string | null>(null);
  const [playbackError, setPlaybackError] = useState<string | null>(null);
  const [recordError, setRecordError] = useState<string | null>(null);
  const [recordMessage, setRecordMessage] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const rafRef = useRef<number | null>(null);
  const elapsedMsRef = useRef(0);
  const segmentStartRef = useRef<number | null>(null);
  const capturedAtRef = useRef<string>("");
  const recordingKeyRef = useRef<string>("");
  const localAudioUrlRef = useRef<string | null>(null);
  const finalizingRef = useRef(false);
  const waveformCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const previousRequestIdRef = useRef(draft.client_request_id);

  // ---- Transcription / editing state ----
  const [transcribeBusy, setTranscribeBusy] = useState(false);
  const [transcribeError, setTranscribeError] = useState<string | null>(null);
  const [transcribeMessage, setTranscribeMessage] = useState<string | null>(null);
  const [transcriptText, setTranscriptText] = useState("");
  const [translationText, setTranslationText] = useState("");
  const [transcriptDirty, setTranscriptDirty] = useState(false);
  const [transcriptSaving, setTranscriptSaving] = useState(false);
  const [transcriptSaveError, setTranscriptSaveError] = useState<string | null>(null);
  const [transcriptSaveMessage, setTranscriptSaveMessage] = useState<string | null>(null);

  // ---- Analysis / review state ----
  const [analyzeBusy, setAnalyzeBusy] = useState(false);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);
  const [analyzeMessage, setAnalyzeMessage] = useState<string | null>(null);
  const [suggestionEdits, setSuggestionEdits] = useState<Record<number, string>>({});
  const [recommendationEdits, setRecommendationEdits] = useState<
    Record<number, { action?: string; responsible?: string; due_date?: string }>
  >({});
  const [suggestionBusyId, setSuggestionBusyId] = useState<number | null>(null);
  const [suggestionError, setSuggestionError] = useState<string | null>(null);
  const [suggestionMessage, setSuggestionMessage] = useState<string | null>(null);
  const [recommendationBusyId, setRecommendationBusyId] = useState<number | null>(null);
  const [recommendationError, setRecommendationError] = useState<string | null>(null);
  const [recommendationMessage, setRecommendationMessage] = useState<string | null>(null);

  const drawBaselineWaveform = useCallback(() => {
    const canvas = waveformCanvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#cbd5e1";
    ctx.fillRect(0, canvas.height / 2 - 1, canvas.width, 2);
  }, []);

  const cancelWaveformAnimation = useCallback(() => {
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
  }, []);

  const startWaveformAnimation = useCallback(() => {
    cancelWaveformAnimation();
    const draw = () => {
      const canvas = waveformCanvasRef.current;
      const analyser = analyserRef.current;
      const ctx = canvas?.getContext("2d");
      if (!canvas || !ctx) return;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (!analyser) {
        drawBaselineWaveform();
      } else {
        const data = new Uint8Array(analyser.frequencyBinCount);
        analyser.getByteFrequencyData(data);
        const bars = 48;
        const step = Math.max(1, Math.floor(data.length / bars));
        const barWidth = canvas.width / bars;
        ctx.fillStyle = "#0f766e";
        for (let index = 0; index < bars; index += 1) {
          const value = data[index * step] / 255;
          const barHeight = Math.max(3, value * canvas.height * 0.9);
          const x = index * barWidth + 1;
          const y = (canvas.height - barHeight) / 2;
          ctx.fillRect(x, y, Math.max(1, barWidth - 2), barHeight);
        }
      }
      rafRef.current = window.requestAnimationFrame(draw);
    };
    rafRef.current = window.requestAnimationFrame(draw);
  }, [cancelWaveformAnimation, drawBaselineWaveform]);

  const stopTracksAndAudio = useCallback(() => {
    cancelWaveformAnimation();
    analyserRef.current = null;
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => undefined);
      audioCtxRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch {
          // ignore track stop failures
        }
      });
      mediaStreamRef.current = null;
    }
  }, [cancelWaveformAnimation]);

  const abortActiveRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (recorder) {
      recorder.ondataavailable = null;
      recorder.onstop = null;
      recorder.onerror = null;
      try {
        if (recorder.state !== "inactive") recorder.stop();
      } catch {
        // ignore stop failures during abort
      }
      mediaRecorderRef.current = null;
    }
    chunksRef.current = [];
    segmentStartRef.current = null;
    stopTracksAndAudio();
    updateMicState("idle");
  }, [stopTracksAndAudio, updateMicState]);

  const revokeLocalAudioUrl = useCallback(() => {
    if (localAudioUrlRef.current) {
      URL.revokeObjectURL(localAudioUrlRef.current);
      localAudioUrlRef.current = null;
    }
    setLocalAudioUrl(null);
  }, []);

  const clearConversationState = useCallback(() => {
    abortActiveRecording();
    revokeLocalAudioUrl();
    setServerAudioUrl(null);
    setRecordingBlob(null);
    setRecordingSeconds(0);
    setRecordError(null);
    setRecordMessage(null);
    setUploadError(null);
    setDeleteError(null);
    setPlaybackError(null);
    setUploading(false);
    setDeleting(false);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(false);
    setTranscriptText("");
    setTranslationText("");
    setTranscriptDirty(false);
    setTranscribeError(null);
    setTranscribeMessage(null);
    setTranscriptSaveError(null);
    setTranscriptSaveMessage(null);
    setAnalyzeError(null);
    setAnalyzeMessage(null);
    setSuggestionEdits({});
    setRecommendationEdits({});
    setSuggestionError(null);
    setSuggestionMessage(null);
    setRecommendationError(null);
    setRecommendationMessage(null);
  }, [abortActiveRecording, revokeLocalAudioUrl]);

  // Cleanup on unmount: stop microphone and release object URLs.
  useEffect(() => {
    return () => {
      abortActiveRecording();
      if (localAudioUrlRef.current) {
        URL.revokeObjectURL(localAudioUrlRef.current);
        localAudioUrlRef.current = null;
      }
    };
  }, [abortActiveRecording]);

  // Reset conversation UI when the visit draft is discarded / replaced.
  useEffect(() => {
    if (previousRequestIdRef.current === draft.client_request_id) return;
    previousRequestIdRef.current = draft.client_request_id;
    clearConversationState();
    setConsentChecked(false);
    setConsentMethod("verbal");
    setConsentNote("");
    setConsentError(null);
    setConsentBusy(false);
  }, [clearConversationState, draft.client_request_id]);

  // Restore a recording detail after refresh when the draft already has a recording id.
  useEffect(() => {
    const recordingId = draft.recording_id;
    if (!recordingId) return;
    if (detailRef.current?.recording.id === recordingId) return;
    let cancelled = false;
    setDetailLoading(true);
    setDetailError(null);
    api
      .conversationDetail(recordingId)
      .then((response) => {
        if (cancelled) return;
        setDetail(response);
        setDetailLoading(false);
      })
      .catch((error) => {
        if (cancelled) return;
        setDetailError(
          error instanceof ApiError
            ? error.detail
            : "Could not load the saved conversation recording from the API.",
        );
        setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [draft.recording_id]);

  // Fetch the private recording audio for playback (restored drafts or after upload).
  useEffect(() => {
    const recordingId = draft.recording_id;
    if (!recordingId) {
      setServerAudioUrl(null);
      return;
    }
    let cancelled = false;
    let createdUrl: string | null = null;
    setPlaybackError(null);
    api
      .conversationAudio(`/api/conversations/recordings/${recordingId}/audio`)
      .then((blob) => {
        if (cancelled) return;
        createdUrl = URL.createObjectURL(blob);
        setServerAudioUrl(createdUrl);
      })
      .catch((error) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 404) {
          setPlaybackError("Recording audio was purged or is not available.");
        }
      });
    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [draft.recording_id]);

  // Sync editable transcript fields when a transcript is returned or updated.
  useEffect(() => {
    const transcript = detail?.transcript;
    if (!transcript) return;
    setTranscriptText(transcript.transcript);
    setTranslationText(transcript.translation);
    setTranscriptDirty(false);
  }, [detail?.transcript?.updated_at, detail?.transcript?.recording_id]);

  // Reset per-analysis edit state whenever a new analysis is produced.
  useEffect(() => {
    setSuggestionEdits({});
    setRecommendationEdits({});
    setSuggestionError(null);
    setRecommendationError(null);
    setSuggestionMessage(null);
    setRecommendationMessage(null);
  }, [detail?.analysis?.id]);

  // Session timer for the recording step.
  useEffect(() => {
    if (micState !== "recording" && micState !== "paused") return;
    const timer = window.setInterval(() => {
      const running = segmentStartRef.current ? Date.now() - segmentStartRef.current : 0;
      const totalSeconds = (elapsedMsRef.current + running) / 1000;
      setRecordingSeconds(totalSeconds);
      if (micStateRef.current === "recording" && totalSeconds >= MAX_RECORDING_SECONDS) {
        const recorder = mediaRecorderRef.current;
        if (recorder && recorder.state === "recording") {
          if (segmentStartRef.current) {
            elapsedMsRef.current += Date.now() - segmentStartRef.current;
            segmentStartRef.current = null;
          }
          setRecordMessage("Recording reached the 10-minute client limit and stopped automatically.");
          recorder.stop();
        }
      }
    }, 200);
    return () => window.clearInterval(timer);
  }, [micState]);

  // Draw idle waveform whenever the record canvas mounts.
  useEffect(() => {
    if (draft.step !== "record") return;
    if (micStateRef.current !== "recording") drawBaselineWaveform();
  }, [draft.step, drawBaselineWaveform]);

  const uploadBlob = useCallback(
    async (blob: Blob, duration: number, capturedAt: string, recordingKey: string) => {
      const consentId = draftRef.current.consent_id;
      if (!consentId) {
        setUploadError(
          "Explicit consent must be recorded before a conversation recording can be stored.",
        );
        return;
      }
      setUploading(true);
      setUploadError(null);
      setStepError(null);
      try {
        const baseType = (blob.type || "audio/webm").split(";")[0].trim().toLowerCase();
        const extension = extensionForMime(baseType);
        const form = new FormData();
        form.append("consent_id", String(consentId));
        form.append("client_recording_id", recordingKey);
        form.append("duration_seconds", duration.toFixed(2));
        form.append("captured_at", capturedAt);
        form.append("language_hint", draftRef.current.language_hint || "");
        form.append("file", blob, `conversation.${extension}`);
        const response = await api.uploadConversationRecording(form);
        setDetail(response);
        detailRef.current = response;
        updateDraft({
          recording_id: response.recording.id,
          recording_ref: response.recording.recording_ref,
          recording_uploaded: true,
          recording_duration: response.recording.duration_seconds,
          recording_captured_at: response.recording.captured_at_client,
        });
        setRecordMessage(
          response.message ||
            `Recording ${response.recording.recording_ref} uploaded privately. Audio is stored on the local server only.`,
        );
        updateMicState("stopped");
      } catch (error) {
        setUploadError(
          error instanceof ApiError
            ? error.detail
            : "Could not upload the recording to the API. The audio is still on this screen; retry when connected.",
        );
      } finally {
        setUploading(false);
      }
    },
    [setStepError, updateDraft, updateMicState],
  );

  const finalizeRecording = useCallback(() => {
    if (finalizingRef.current) return;
    finalizingRef.current = true;
    const recorder = mediaRecorderRef.current;
    const duration = Math.max(0.1, elapsedMsRef.current / 1000);
    const mimeType = recorder?.mimeType || "audio/webm";
    const chunks = chunksRef.current;
    chunksRef.current = [];
    mediaRecorderRef.current = null;
    stopTracksAndAudio();
    drawBaselineWaveform();
    const blob = new Blob(chunks, { type: mimeType });
    if (blob.size === 0) {
      setRecordError(
        "No audio data was captured. Check the microphone and try recording again, or continue with manual notes.",
      );
      updateMicState("error");
      finalizingRef.current = false;
      return;
    }
    revokeLocalAudioUrl();
    const url = URL.createObjectURL(blob);
    localAudioUrlRef.current = url;
    setLocalAudioUrl(url);
    setRecordingBlob(blob);
    const capturedAt = capturedAtRef.current || new Date().toISOString();
    let recordingKey = recordingKeyRef.current;
    if (!recordingKey) {
      recordingKey = makeRecordingId();
      recordingKeyRef.current = recordingKey;
    }
    updateMicState("stopped");
    setRecordingSeconds(duration);
    updateDraft({
      recording_client_id: recordingKey,
      recording_duration: duration,
      recording_captured_at: capturedAt,
      recording_uploaded: false,
      recording_ref: "",
    });
    finalizingRef.current = false;
    void uploadBlob(blob, duration, capturedAt, recordingKey);
  }, [
    drawBaselineWaveform,
    revokeLocalAudioUrl,
    stopTracksAndAudio,
    updateDraft,
    updateMicState,
    uploadBlob,
  ]);

  const startRecording = useCallback(async () => {
    if (!draft.consent_id) {
      setRecordError("Obtain and record explicit consent before starting the microphone.");
      return;
    }
    setRecordError(null);
    setRecordMessage(null);
    setUploadError(null);
    setDeleteError(null);
    setStepError(null);
    if (
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== "function" ||
      typeof MediaRecorder === "undefined"
    ) {
      updateMicState("error");
      setRecordError(
        "Live microphone recording is not available in this browser or context (it needs HTTPS or localhost). Continue with manual notes below.",
      );
      return;
    }
    updateMicState("requesting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      mediaStreamRef.current = stream;
      const mimeType = pickAudioMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      chunksRef.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        setRecordError(
          "The recorder reported an error. If audio was captured it is kept below; otherwise record again or continue manually.",
        );
        const current = mediaRecorderRef.current;
        if (current && current.state !== "inactive") {
          try {
            current.stop();
          } catch {
            // handled onstop
          }
        }
      };
      recorder.onstop = () => {
        finalizeRecording();
      };
      const track = stream.getAudioTracks()[0];
      if (track) {
        track.addEventListener("ended", () => {
          const current = mediaRecorderRef.current;
          if (current && (current.state === "recording" || current.state === "paused")) {
            if (segmentStartRef.current) {
              elapsedMsRef.current += Date.now() - segmentStartRef.current;
              segmentStartRef.current = null;
            }
            setRecordError(
              "Microphone was interrupted (the audio track ended). The partial recording was kept; review it or delete and record again.",
            );
            try {
              current.stop();
            } catch {
              // ignore stop error; treat as stopped
            }
          }
        });
      }
      try {
        const AudioCtor =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (AudioCtor) {
          const audioContext = new AudioCtor();
          audioCtxRef.current = audioContext;
          const source = audioContext.createMediaStreamSource(stream);
          const analyser = audioContext.createAnalyser();
          analyser.fftSize = 128;
          source.connect(analyser);
          analyserRef.current = analyser;
          void audioContext.resume().catch(() => undefined);
        }
      } catch {
        analyserRef.current = null;
      }
      capturedAtRef.current = new Date().toISOString();
      recordingKeyRef.current = makeRecordingId();
      elapsedMsRef.current = 0;
      segmentStartRef.current = Date.now();
      setRecordingSeconds(0);
      setRecordingBlob(null);
      recorder.start(250);
      updateMicState("recording");
      setRecordMessage("Recording in progress. Pause or stop at any time.");
      startWaveformAnimation();
    } catch (error) {
      stopTracksAndAudio();
      const name = (error as { name?: string }).name;
      updateMicState("error");
      setRecordError(
        name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError"
          ? "Microphone permission was denied or blocked. Allow microphone access in the browser to record, or continue with manual notes below."
          : name === "NotFoundError" || name === "DevicesNotFoundError"
            ? "No microphone was found on this device. Continue with manual notes below."
            : name === "NotReadableError" || name === "TrackStartError"
              ? "The microphone is already in use or unavailable. Close other apps using it, try again, or continue with manual notes."
              : "Live microphone recording could not start in this browser. Continue with manual notes below.",
      );
    }
  }, [draft.consent_id, setStepError, startWaveformAnimation, stopTracksAndAudio, updateMicState]);

  const pauseRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (!recorder || recorder.state !== "recording") return;
    try {
      recorder.pause();
    } catch {
      return;
    }
    if (segmentStartRef.current) {
      elapsedMsRef.current += Date.now() - segmentStartRef.current;
      segmentStartRef.current = null;
    }
    cancelWaveformAnimation();
    setRecordingSeconds(elapsedMsRef.current / 1000);
    updateMicState("paused");
    setRecordMessage("Recording paused.");
  }, [cancelWaveformAnimation, updateMicState]);

  const resumeRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (!recorder || recorder.state !== "paused") return;
    try {
      recorder.resume();
    } catch {
      return;
    }
    segmentStartRef.current = Date.now();
    updateMicState("recording");
    setRecordMessage("Recording resumed.");
    startWaveformAnimation();
  }, [startWaveformAnimation, updateMicState]);

  const stopRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current;
    if (!recorder || (recorder.state !== "recording" && recorder.state !== "paused")) return;
    if (segmentStartRef.current) {
      elapsedMsRef.current += Date.now() - segmentStartRef.current;
      segmentStartRef.current = null;
    }
    setRecordingSeconds(elapsedMsRef.current / 1000);
    try {
      recorder.stop();
    } catch {
      finalizeRecording();
    }
  }, [finalizeRecording]);

  const submitConsent = useCallback(async () => {
    if (!consentChecked) {
      setConsentError("Confirm that you informed the participant and obtained explicit consent.");
      return;
    }
    setConsentBusy(true);
    setConsentError(null);
    setStepError(null);
    try {
      const response = await api.createConversationConsent({
        outlet_code: draft.outlet_code,
        client_request_id: draft.client_request_id,
        consent_given: true,
        consent_method: consentMethod,
        consented_at_client: new Date().toISOString(),
        note: consentNote.trim() || null,
      });
      updateDraft({
        consent_id: response.id,
        consent_ref: response.consent_ref,
        consent_method: response.consent_method === "written" ? "written" : "verbal",
        consent_note: consentNote.trim(),
        consent_at: response.consented_at_client,
        conversation_mode: "recording",
        step: "record",
      });
      setConsentMessage(response.message);
      setStepError(null);
    } catch (error) {
      setConsentError(
        error instanceof ApiError
          ? error.detail
          : "Could not record consent. Check the API connection and try again.",
      );
    } finally {
      setConsentBusy(false);
    }
  }, [consentChecked, consentMethod, consentNote, draft.client_request_id, draft.outlet_code, setStepError, updateDraft]);

  const skipRecordingToManual = useCallback(async () => {
    abortActiveRecording();
    revokeLocalAudioUrl();
    setRecordError(null);
    const recordingId = draftRef.current.recording_id;
    if (recordingId) {
      const confirmed = window.confirm(
        "Skip AI recording and delete this uploaded recording, transcript and AI analysis? BDM-confirmed visit fields are kept.",
      );
      if (!confirmed) return;
      setDeleting(true);
      setDeleteError(null);
      try {
        await api.deleteConversationRecording(recordingId);
      } catch (error) {
        const message =
          error instanceof ApiError
            ? error.detail
            : "Could not delete the uploaded recording. Check the API connection and try again.";
        setDeleteError(message);
        setStepError(message);
        setDeleting(false);
        return;
      }
      setDetail(null);
      detailRef.current = null;
      setRecordingBlob(null);
      setTranscriptText("");
      setTranslationText("");
      setTranscriptDirty(false);
      setSuggestionEdits({});
      setRecommendationEdits({});
      setDeleting(false);
    }
    updateDraft({
      conversation_mode: "manual",
      step: "review",
      recording_id: null,
      recording_ref: "",
      recording_client_id: "",
      recording_uploaded: false,
      recording_duration: 0,
      recording_captured_at: "",
    });
    setStepError(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [abortActiveRecording, revokeLocalAudioUrl, setStepError, updateDraft]);

  const retryUpload = useCallback(() => {
    if (!recordingBlob) return;
    const duration = Math.max(0.1, draftRef.current.recording_duration || recordingSeconds);
    const capturedAt = draftRef.current.recording_captured_at || capturedAtRef.current || new Date().toISOString();
    const key = draftRef.current.recording_client_id || recordingKeyRef.current || makeRecordingId();
    recordingKeyRef.current = key;
    void uploadBlob(recordingBlob, duration, capturedAt, key);
  }, [recordingBlob, recordingSeconds, uploadBlob]);

  const deleteRecording = useCallback(async () => {
    if (["requesting", "recording", "paused"].includes(micStateRef.current)) return;
    const recordingId = draftRef.current.recording_id;
    const hasLocal = Boolean(recordingBlob || localAudioUrlRef.current);
    if (!recordingId && !hasLocal) return;
    const confirmed = window.confirm(
      recordingId
        ? "Delete this recording, its transcript and AI analysis? BDM-confirmed visit fields and follow-ups are kept."
        : "Discard this recorded audio?",
    );
    if (!confirmed) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      if (recordingId) {
        await api.deleteConversationRecording(recordingId);
      }
    } catch (error) {
      setDeleteError(
        error instanceof ApiError
          ? error.detail
          : "Could not delete the recording. Check the API connection and try again.",
      );
      setDeleting(false);
      return;
    }
    revokeLocalAudioUrl();
    setRecordingBlob(null);
    setRecordMessage("Recording deleted.");
    setUploadError(null);
    updateMicState("idle");
    setRecordingSeconds(0);
    setDetail(null);
    detailRef.current = null;
    setTranscriptText("");
    setTranslationText("");
    setTranscriptDirty(false);
    setAnalyzeMessage(null);
    setSuggestionEdits({});
    setRecommendationEdits({});
    updateDraft({
      recording_id: null,
      recording_ref: "",
      recording_client_id: "",
      recording_uploaded: false,
      recording_duration: 0,
      recording_captured_at: "",
    });
    setDeleting(false);
  }, [revokeLocalAudioUrl, updateDraft, updateMicState]);

  const runTranscribe = useCallback(
    async (force = false) => {
      const recordingId = draftRef.current.recording_id;
      if (!recordingId) {
        setTranscribeError("Upload a recording before transcribing.");
        return;
      }
      setTranscribeBusy(true);
      setTranscribeError(null);
      setTranscribeMessage(null);
      setStepError(null);
      try {
        const response = await api.transcribeConversation(recordingId, force);
        setDetail((previous) =>
          previous
            ? {
                ...previous,
                recording: response.recording,
                transcript: response.transcript,
                analysis: force ? null : previous.analysis,
              }
            : previous,
        );
        setTranscriptText(response.transcript.transcript);
        setTranslationText(response.transcript.translation);
        setTranscriptDirty(false);
        setTranscribeMessage(response.message);
      } catch (error) {
        setTranscribeError(
          error instanceof ApiError
            ? error.detail
            : "Transcription failed. Check the API connection and retry, or continue with manual notes.",
        );
      } finally {
        setTranscribeBusy(false);
      }
    },
    [setStepError],
  );

  const saveTranscriptEdits = useCallback(async (): Promise<boolean> => {
    const recordingId = draftRef.current.recording_id;
    if (!recordingId) {
      setTranscriptSaveError("Recording is not uploaded yet.");
      return false;
    }
    if (!transcriptText.trim()) {
      setTranscriptSaveError("Transcript cannot be blank.");
      return false;
    }
    const previousText = detailRef.current?.transcript?.transcript ?? "";
    const transcriptChanged = previousText !== transcriptText.trim();
    setTranscriptSaving(true);
    setTranscriptSaveError(null);
    setTranscriptSaveMessage(null);
    try {
      const response = await api.updateConversationTranscript(recordingId, {
        transcript: transcriptText,
        translation: translationText,
      });
      setDetail((previous) =>
        previous
          ? {
              ...previous,
              recording: response.recording,
              transcript: response.transcript,
              analysis:
                transcriptChanged && previous.analysis
                  ? { ...previous.analysis, stale: true }
                  : previous.analysis,
            }
          : previous,
      );
      setTranscriptText(response.transcript.transcript);
      setTranslationText(response.transcript.translation);
      setTranscriptDirty(false);
      setTranscriptSaveMessage(response.message);
      return true;
    } catch (error) {
      setTranscriptSaveError(
        error instanceof ApiError
          ? error.detail
          : "Could not save transcript edits. Check the API connection and retry.",
      );
      return false;
    } finally {
      setTranscriptSaving(false);
    }
  }, [transcriptText, translationText]);

  const runAnalyze = useCallback(async () => {
    const recordingId = draftRef.current.recording_id;
    if (!recordingId) {
      setAnalyzeError("Upload and transcribe a recording before extracting insights.");
      return;
    }
    setAnalyzeBusy(true);
    setAnalyzeError(null);
    setAnalyzeMessage(null);
    setStepError(null);
    try {
      const response = await api.analyzeConversation(recordingId);
      setDetail((previous) =>
        previous
          ? {
              ...previous,
              recording: response.recording,
              transcript: response.transcript,
              analysis: response.analysis,
            }
          : previous,
      );
      setAnalyzeMessage(response.message);
    } catch (error) {
      setAnalyzeError(
        error instanceof ApiError
          ? error.detail
          : "Could not extract insights. Check the API connection and retry, or continue with manual notes.",
      );
    } finally {
      setAnalyzeBusy(false);
    }
  }, [setStepError]);

  const applySuggestion = useCallback(
    (field: FieldSuggestionField, value: string) => {
      switch (field) {
        case "outcome":
          updateDraft({ outcome: value as WorkflowOutcome });
          break;
        case "outcome_note":
          updateDraft({ outcome_note: value });
          break;
        case "blocker":
          updateDraft({ blocker: value });
          break;
        case "order_interest":
          updateDraft({ order_interest: value as OrderInterest });
          break;
        case "collection_discussion":
          updateDraft({ collection_discussion: value as CollectionDiscussion });
          break;
        case "collection_note":
          updateDraft({ collection_note: value });
          break;
        case "agreed_action":
          updateDraft({ agreed_action: value });
          break;
        case "responsible_person":
          updateDraft({ responsible_person: value });
          break;
        case "follow_up_date":
          updateDraft({ follow_up_date: value });
          break;
        default:
          break;
      }
    },
    [updateDraft],
  );

  const reviewSuggestion = useCallback(
    async (suggestion: ConversationFieldSuggestionItem, status: "accepted" | "rejected") => {
      setSuggestionBusyId(suggestion.id);
      setSuggestionError(null);
      setSuggestionMessage(null);
      setStepError(null);
      const value = (
        suggestionEdits[suggestion.id] ??
        suggestion.final_value ??
        suggestion.suggested_value
      ).trim();
      if (status === "accepted" && !value) {
        setSuggestionError("Enter or edit a value before accepting this suggestion.");
        setSuggestionBusyId(null);
        return;
      }
      try {
        const updated = await api.reviewConversationSuggestion(suggestion.id, {
          status,
          ...(status === "accepted" ? { final_value: value } : {}),
        });
        setDetail((previous) =>
          previous?.analysis
            ? {
                ...previous,
                analysis: {
                  ...previous.analysis,
                  suggestions: previous.analysis.suggestions.map((item) =>
                    item.id === updated.id ? updated : item,
                  ),
                },
              }
            : previous,
        );
        if (status === "accepted") {
          applySuggestion(updated.field_name, updated.final_value ?? updated.suggested_value);
          setSuggestionMessage(
            `Accepted “${updated.field_label}” and applied your value to the BDM-confirmed fields below (you can still edit them).`,
          );
        } else {
          setSuggestionMessage(`Rejected AI suggestion for “${updated.field_label}”.`);
        }
      } catch (error) {
        setSuggestionError(
          error instanceof ApiError
            ? error.detail
            : "Could not save this suggestion review. Check the API connection and retry.",
        );
      } finally {
        setSuggestionBusyId(null);
      }
    },
    [applySuggestion, setStepError, suggestionEdits],
  );

  const reviewRecommendation = useCallback(
    async (recommendation: ConversationFollowUpRecommendationItem, status: "accepted" | "rejected") => {
      setRecommendationBusyId(recommendation.id);
      setRecommendationError(null);
      setRecommendationMessage(null);
      setStepError(null);
      const edit = recommendationEdits[recommendation.id] ?? {};
      const action = (edit.action ?? recommendation.final_action ?? recommendation.suggested_action).trim();
      const responsible =
        (edit.responsible ?? recommendation.final_responsible ?? recommendation.suggested_responsible ?? "BDM").trim() ||
        "BDM";
      const dueDate = edit.due_date ?? recommendation.final_due_date ?? recommendation.suggested_due_date;
      if (status === "accepted") {
        if (!action) {
          setRecommendationError("Enter the follow-up action before accepting.");
          setRecommendationBusyId(null);
          return;
        }
        if (!dueDate) {
          setRecommendationError("Choose a follow-up date before accepting.");
          setRecommendationBusyId(null);
          return;
        }
        if (dueDate < businessDate) {
          setRecommendationError(
            `Follow-up date cannot be before the demo business date (${formatShortDate(businessDate)}).`,
          );
          setRecommendationBusyId(null);
          return;
        }
      }
      try {
        const updated = await api.reviewConversationRecommendation(recommendation.id, {
          status,
          ...(status === "accepted"
            ? {
                final_action: action,
                final_responsible: responsible,
                final_due_date: dueDate,
              }
            : {}),
        });
        setDetail((previous) =>
          previous?.analysis
            ? {
                ...previous,
                analysis: {
                  ...previous.analysis,
                  follow_up_recommendations: previous.analysis.follow_up_recommendations.map((item) =>
                    item.id === updated.id ? updated : item,
                  ),
                },
              }
            : previous,
        );
        if (status === "accepted") {
          updateDraft({
            agreed_action: updated.final_action ?? action,
            responsible_person: updated.final_responsible ?? responsible,
            follow_up_date: updated.final_due_date ?? dueDate,
          });
          setRecommendationMessage(
            `Accepted “${updated.title}” — a persistent follow-up was created/updated (ID ${
              updated.commitment_id ?? "saved"
            }), applied to the editable follow-up fields, and will attach when this visit is saved.`,
          );
        } else {
          setRecommendationMessage(`Rejected follow-up recommendation “${updated.title}”.`);
        }
      } catch (error) {
        setRecommendationError(
          error instanceof ApiError
            ? error.detail
            : "Could not save this follow-up recommendation decision. Check the API connection and retry.",
        );
      } finally {
        setRecommendationBusyId(null);
      }
    },
    [businessDate, recommendationEdits, setStepError, updateDraft],
  );

  const handleTranscribeNext = useCallback(async () => {
    if (transcriptDirty) {
      const saved = await saveTranscriptEdits();
      if (!saved) return;
    }
    if (!detailRef.current?.transcript) {
      setTranscriptSaveError("Generate or enter a transcript before continuing.");
      return;
    }
    goToStep("insights");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [goToStep, saveTranscriptEdits, transcriptDirty]);

  const analysis = detail?.analysis ?? null;
  const transcript = detail?.transcript ?? null;
  const recording = detail?.recording ?? null;
  const effectiveAudioUrl = localAudioUrl ?? serverAudioUrl;
  const isCaptureActive =
    micState === "requesting" || micState === "recording" || micState === "paused";
  const uploadedRecordingId = recording?.id ?? draft.recording_id;
  const hasUploadedRecording = Boolean(
    uploadedRecordingId && (draft.recording_uploaded || recording),
  );
  const micStatusLabel =
    micState === "requesting"
      ? "Requesting microphone permission…"
      : micState === "recording"
        ? "Microphone active — recording"
        : micState === "paused"
          ? "Recording paused"
          : micState === "stopped"
            ? "Recording stopped"
            : micState === "error"
              ? "Microphone unavailable"
              : "Microphone idle";

  if (draft.step === "confirm") return null;

  if (draft.step === "consent") {
    return (
      <div className="workflow-panel conversation-panel">
        <div className="workflow-identity workflow-identity-compact">
          <span className="basis-label">Obtain explicit consent before recording</span>
          <strong>
            Consent for {draft.outlet_code}
          </strong>
          <span className="small">
            Recording is optional. You can continue with manual visit notes at any time without recording.
          </span>
        </div>
        <InlineNotice tone="demo">
          {workflow.recording_notice ||
            "Conversation audio is optional and recorded only after explicit consent. Audio is stored privately on the local server and is never sent to an external service by this demo."}
        </InlineNotice>
        {draft.consent_id ? (
          <div className="conversation-consent-recorded">
            <Pill tone="good">Consent already recorded</Pill>
            <p className="small">
              <strong>{draft.consent_ref}</strong> · {draft.consent_method} consent recorded{" "}
              {draft.consent_at ? formatTimestamp(draft.consent_at) : ""}
              {draft.consent_note ? ` — ${draft.consent_note}` : ""}
            </p>
            <p className="muted small">
              Consent is stored before any recording is created. Recording remains optional and can be
              deleted at any time.
            </p>
            {consentMessage && (
              <p className="small" role="status">
                {consentMessage}
              </p>
            )}
            <div className="button-row">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setStepError(null);
                  goToStep("confirm");
                }}
              >
                Back
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  updateDraft({ conversation_mode: "recording", step: "record" });
                  setStepError(null);
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
              >
                Continue to recording
              </button>
            </div>
            <div className="button-row">
              <button type="button" className="btn btn-secondary btn-small" onClick={() => void skipRecordingToManual()}>
                Skip recording — enter visit notes manually
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="workflow-subcard conversation-consent-card">
              <div className="workflow-subcard-head">
                <strong>Consent confirmation</strong>
                <Pill tone="warn">Required before any recording</Pill>
              </div>
              <p className="muted small">
                Consent version: <span className="mono">{workflow.recording_consent_version || "demo-consent-v1"}</span>
              </p>
              <label className="conversation-checkbox">
                <input
                  type="checkbox"
                  checked={consentChecked}
                  onChange={(event) => setConsentChecked(event.target.checked)}
                  disabled={consentBusy}
                />
                <span>
                  {workflow.recording_consent_text ||
                    "I confirm that I informed the shopkeeper/participant that this conversation will be recorded on this device for visit follow-up and manager review, and that they gave explicit consent before recording started. Recording can be stopped or deleted at any time."}
                </span>
              </label>
              <div className="form-grid-two">
                <div className="form-row">
                  <label className="form-label" htmlFor="conversation-consent-method">
                    How was consent given?
                  </label>
                  <select
                    id="conversation-consent-method"
                    className="input"
                    value={consentMethod}
                    onChange={(event) => setConsentMethod(event.target.value as "verbal" | "written")}
                    disabled={consentBusy}
                  >
                    <option value="verbal">Verbal consent (confirmed by BDM)</option>
                    <option value="written">Written consent</option>
                  </select>
                </div>
                <div className="form-row">
                  <label className="form-label" htmlFor="conversation-consent-note">
                    Consent note <span className="muted">(optional)</span>
                  </label>
                  <input
                    id="conversation-consent-note"
                    className="input"
                    type="text"
                    maxLength={300}
                    placeholder="e.g. Owner consented after purpose and retention explained"
                    value={consentNote}
                    onChange={(event) => setConsentNote(event.target.value)}
                    disabled={consentBusy}
                  />
                </div>
              </div>
              <p className="muted small">
                Audio retention: audio bytes are removed after {workflow.recording_retention_days || 180} day(s)
                by the configured retention policy; transcripts and AI analysis remain labelled supporting context
                unless the recording is deleted. Phone numbers and email addresses are masked where PII redaction
                is enabled. This local demo stores audio on the server and does not send recordings externally.
              </p>
              {consentError && (
                <p className="form-error" role="alert">
                  <AlertIcon width={15} height={15} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                  {consentError}
                </p>
              )}
              <div className="button-row">
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    setStepError(null);
                    goToStep("confirm");
                  }}
                  disabled={consentBusy}
                >
                  Back
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => void submitConsent()}
                  disabled={consentBusy || !consentChecked}
                >
                  {consentBusy ? "Recording consent…" : "Record explicit consent & continue"}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-small"
                  onClick={() => void skipRecordingToManual()}
                  disabled={consentBusy}
                >
                  Skip recording — enter notes manually
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    );
  }

  if (draft.step === "record") {
    return (
      <div className="workflow-panel conversation-panel">
        <div className="workflow-identity workflow-identity-compact">
          <span className="basis-label">Record conversation (live device microphone)</span>
          <strong>
            {draft.outlet_code} · Consent {draft.consent_ref || (draft.consent_id ? `#${draft.consent_id}` : "not recorded")}
          </strong>
          <span className="small">
            Consent is recorded before the microphone can start. Audio stays on this device until you stop, then
            is uploaded privately to the local API.
          </span>
        </div>
        {!draft.consent_id && (
          <InlineNotice tone="warn">
            <strong>Consent required.</strong> Return to the consent step and record explicit consent before any
            recording. You can also continue with manual visit notes.
            <div className="button-row">
              <button type="button" className="btn btn-secondary btn-small" onClick={() => goToStep("consent")}>
                Back to consent
              </button>
              <button type="button" className="btn btn-ghost btn-small" onClick={() => void skipRecordingToManual()}>
                Continue with manual notes
              </button>
            </div>
          </InlineNotice>
        )}
        {detailLoading && (
          <p className="muted small" role="status">
            Loading the uploaded recording…
          </p>
        )}
        {detailError && (
          <div className="form-error" role="alert">
            {detailError}
          </div>
        )}
        <div className="workflow-subcard conversation-recorder-card">
          <div className="workflow-subcard-head">
            <strong>Microphone recording</strong>
            <Pill
              tone={
                micState === "recording"
                  ? "bad"
                  : micState === "paused"
                    ? "warn"
                    : micState === "stopped"
                      ? "good"
                      : micState === "error"
                        ? "bad"
                        : "neutral"
              }
            >
              {micStatusLabel}
            </Pill>
          </div>
          <div className="recorder-controls-row">
            <div className="recorder-timer" aria-live="off">
              <span className="recorder-timer-value">{formatDuration(recordingSeconds)}</span>
              <span className="muted small">duration · auto-stops at 10:00</span>
            </div>
            <div className="form-row recorder-language">
              <label className="form-label" htmlFor="conversation-language-hint">
                Expected language
              </label>
              <select
                id="conversation-language-hint"
                className="input"
                value={draft.language_hint}
                onChange={(event) => updateDraft({ language_hint: event.target.value })}
                disabled={isCaptureActive || uploading || Boolean(hasUploadedRecording)}
              >
                {LANGUAGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <canvas
            ref={waveformCanvasRef}
            className="recorder-waveform"
            width={480}
            height={64}
            aria-label="Live microphone waveform"
          />
          <p className="muted small">
            Waveform shows microphone input level on this device. It is a recording indicator, not proof of who
            spoke or that a conversation occurred.
          </p>

          {draft.consent_id && (
            <div className="button-row recorder-buttons">
              {!isCaptureActive && !hasUploadedRecording && !recordingBlob && (
                <button type="button" className="btn btn-primary" onClick={() => void startRecording()}>
                  Start recording
                </button>
              )}
              {micState === "requesting" && (
                <button type="button" className="btn btn-primary" disabled>
                  Requesting microphone…
                </button>
              )}
              {micState === "recording" && (
                <>
                  <button type="button" className="btn btn-secondary" onClick={pauseRecording}>
                    Pause
                  </button>
                  <button type="button" className="btn btn-primary" onClick={stopRecording}>
                    Stop recording
                  </button>
                </>
              )}
              {micState === "paused" && (
                <>
                  <button type="button" className="btn btn-primary" onClick={resumeRecording}>
                    Resume
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={stopRecording}>
                    Stop recording
                  </button>
                </>
              )}
              {recordingBlob && !uploading && uploadError && (
                <>
                  <button type="button" className="btn btn-primary" onClick={retryUpload}>
                    Retry upload
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => void deleteRecording()}>
                    Delete recording
                  </button>
                </>
              )}
              {uploading && (
                <span className="muted small" role="status">
                  <span className="spinner spinner-inline" aria-hidden="true" /> Uploading recording privately…
                </span>
              )}
              {hasUploadedRecording && !uploading && (
                <>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => {
                      setStepError(null);
                      goToStep("transcribe");
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                  >
                    Continue to transcription
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    onClick={() => void deleteRecording()}
                    disabled={deleting}
                  >
                    {deleting ? "Deleting…" : "Delete recording"}
                  </button>
                </>
              )}
            </div>
          )}

          {recordError && (
            <p className="form-error" role="alert">
              <AlertIcon width={15} height={15} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              {recordError}
            </p>
          )}
          {uploadError && (
            <p className="form-error" role="alert">
              <strong>Upload failed.</strong> {uploadError}
            </p>
          )}
          {deleteError && (
            <p className="form-error" role="alert">
              {deleteError}
            </p>
          )}
          {recordMessage && (
            <p className="muted small" role="status">
              {recordMessage}
            </p>
          )}
          {playbackError && (
            <p className="muted small">{playbackError}</p>
          )}
          {(effectiveAudioUrl || recordingBlob) && (
            <div className="conversation-playback">
              <strong className="small">Playback after stop</strong>
              {effectiveAudioUrl ? (
                <audio controls src={effectiveAudioUrl} className="recorder-audio" preload="metadata">
                  Your browser does not support audio playback.
                </audio>
              ) : (
                <p className="muted small">Playback will be available after the upload retry.</p>
              )}
              <p className="muted small">
                {recording
                  ? `Uploaded ${formatTimestamp(recording.received_at_server)} · ${recording.mime_type} · ${(recording.size_bytes / 1024).toFixed(1)} KB · status ${recording.status.replaceAll("_", " ")}`
                  : "Recording is on this screen only until upload succeeds."}
                {recording?.audio_purged_at ? " Audio was purged by the retention policy." : ""}
              </p>
            </div>
          )}
          {micState === "error" && (
            <p className="muted small">
              Microphone unavailable? You can continue without recording and enter visit notes manually. Recording
              is optional.
            </p>
          )}
        </div>

        <div className="button-row">
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              setStepError(null);
              if (isCaptureActive) return;
              goToStep("consent");
            }}
            disabled={isCaptureActive || uploading}
          >
            Back
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => void skipRecordingToManual()}
            disabled={isCaptureActive || uploading}
          >
            Skip AI recording — enter notes manually
          </button>
        </div>
        <p className="muted small">
          <ShieldIcon width={14} height={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
          Recordings are stored privately under the server conversation audio directory and are only readable by
          the owning demo BDM identity or the authorised manager demo view. This local demo never sends audio to an
          external service.
        </p>
      </div>
    );
  }

  if (draft.step === "transcribe") {
    return (
      <div className="workflow-panel conversation-panel">
        <div className="workflow-identity workflow-identity-compact">
          <span className="basis-label">Transcribe conversation</span>
          <strong>
            {draft.recording_ref || recording?.recording_ref || "Conversation recording"} ·{" "}
            {draft.consent_ref || "consent recorded"}
          </strong>
          <span className="small">
            AI transcription for Tamil, English and mixed Tanglish. Output is editable; review before extracting
            insights.
          </span>
        </div>
        {!draft.recording_id && !detail ? (
          <InlineNotice tone="warn">
            <strong>No recording uploaded.</strong> Upload a consented recording first, or continue with manual
            visit notes.
            <div className="button-row">
              <button type="button" className="btn btn-secondary btn-small" onClick={() => goToStep("record")}>
                Back to recording
              </button>
              <button type="button" className="btn btn-ghost btn-small" onClick={() => void skipRecordingToManual()}>
                Continue with manual notes
              </button>
            </div>
          </InlineNotice>
        ) : (
          <>
            <InlineNotice tone="info">
              <strong>Transcription provider:</strong>{" "}
              {workflow.transcription_provider_label || "Deterministic local demo transcriber — not real speech recognition"}.
              <br />
              In this local demo configuration the transcription provider does not perform real speech
              recognition; it returns a deterministic sample mapped to the uploaded audio. AI output may be wrong
              and must be reviewed and edited.
            </InlineNotice>
            {detailLoading && (
              <p className="muted small" role="status">
                Loading recording details…
              </p>
            )}
            {detailError && (
              <div className="form-error" role="alert">
                {detailError}
                <div className="button-row">
                  <button type="button" className="btn btn-secondary btn-small" onClick={() => goToStep("record")}>
                    Back to recording
                  </button>
                </div>
              </div>
            )}
            {transcribeError && (
              <div className="form-error" role="alert">
                <strong>Transcription failed.</strong> {transcribeError}
                <div className="button-row">
                  <button type="button" className="btn btn-primary btn-small" onClick={() => void runTranscribe(false)}>
                    Retry transcription
                  </button>
                  <button type="button" className="btn btn-ghost btn-small" onClick={() => void skipRecordingToManual()}>
                    Continue with manual notes
                  </button>
                </div>
              </div>
            )}
            {!transcript && !transcribeBusy && (
              <div className="button-row">
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => void runTranscribe(false)}
                  disabled={!draft.recording_id}
                >
                  Transcribe recording
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-small"
                  onClick={() => void skipRecordingToManual()}
                >
                  Skip AI transcription — enter notes manually
                </button>
              </div>
            )}
            {transcribeBusy && (
              <p className="muted small" role="status">
                <span className="spinner spinner-inline" aria-hidden="true" /> Transcribing recording with the
                configured local provider…
              </p>
            )}
            {transcribeMessage && (
              <p className="muted small" role="status">
                {transcribeMessage}
              </p>
            )}
            {transcript && (
              <div className="workflow-subcard conversation-transcript-card">
                <div className="workflow-subcard-head">
                  <strong>Editable transcript &amp; English translation</strong>
                  <div className="chip-row">
                    <Pill tone={transcript.is_mock ? "warn" : "info"}>
                      {transcript.is_mock ? "Demo / mock AI provider" : "Configured AI provider"}
                    </Pill>
                    <Pill tone="neutral">{transcript.language_label}</Pill>
                    {transcript.pii_redacted && <Pill tone="info">PII masked</Pill>}
                    {(transcript.is_edited || transcript.translation_edited) && (
                      <Pill tone="good">Edited by BDM</Pill>
                    )}
                  </div>
                </div>
                <p className="muted small">{transcript.notice}</p>
                <div className="form-row">
                  <label className="form-label" htmlFor="conversation-transcript">
                    Transcript <span className="required">Review &amp; edit</span>
                  </label>
                  <textarea
                    id="conversation-transcript"
                    className="input textarea transcript-textarea"
                    rows={9}
                    maxLength={20000}
                    value={transcriptText}
                    onChange={(event) => {
                      setTranscriptText(event.target.value);
                      setTranscriptDirty(true);
                      setTranscriptSaveError(null);
                    }}
                    disabled={transcriptSaving || transcribeBusy}
                  />
                  <span className="muted small">
                    Original provider output is kept separately for audit; your edits are stored as the reviewed
                    transcript.
                  </span>
                </div>
                <div className="form-row">
                  <label className="form-label" htmlFor="conversation-translation">
                    English translation <span className="muted">(editable)</span>
                  </label>
                  <textarea
                    id="conversation-translation"
                    className="input textarea transcript-textarea"
                    rows={8}
                    maxLength={20000}
                    value={translationText}
                    onChange={(event) => {
                      setTranslationText(event.target.value);
                      setTranscriptDirty(true);
                      setTranscriptSaveError(null);
                    }}
                    disabled={transcriptSaving || transcribeBusy}
                  />
                </div>
                {transcriptSaveError && (
                  <p className="form-error" role="alert">
                    {transcriptSaveError}
                  </p>
                )}
                {transcriptSaveMessage && (
                  <p className="muted small" role="status">
                    {transcriptSaveMessage}
                  </p>
                )}
                <div className="button-row">
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => void saveTranscriptEdits()}
                    disabled={transcriptSaving || transcribeBusy || !transcriptDirty}
                  >
                    {transcriptSaving ? "Saving transcript…" : "Save transcript & translation edits"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    onClick={() => {
                      if (
                        window.confirm(
                          "Re-run transcription? This replaces the transcript and clears existing AI insights/suggestions for this recording.",
                        )
                      ) {
                        void runTranscribe(true);
                      }
                    }}
                    disabled={transcribeBusy || transcriptSaving}
                  >
                    {transcribeBusy ? "Transcribing…" : "Re-transcribe (replaces edits)"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    onClick={() => void skipRecordingToManual()}
                    disabled={transcribeBusy || transcriptSaving}
                  >
                    Skip AI &amp; enter notes manually
                  </button>
                </div>
              </div>
            )}
            <div className="button-row">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setStepError(null);
                  goToStep("record");
                }}
                disabled={transcriptSaving || transcribeBusy}
              >
                Back
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleTranscribeNext()}
                disabled={!transcript || transcriptSaving || transcribeBusy}
              >
                {transcriptDirty ? "Save edits & continue to insights" : "Next: extract business insights"}
              </button>
            </div>
          </>
        )}
      </div>
    );
  }

  if (draft.step === "insights") {
    return (
      <div className="workflow-panel conversation-panel">
        <div className="workflow-identity workflow-identity-compact">
          <span className="basis-label">Extract business insights</span>
          <strong>
            {draft.recording_ref || recording?.recording_ref || "Conversation"} ·{" "}
            {transcript ? `Transcript reviewed (${transcript.language_label})` : "No transcript yet"}
          </strong>
          <span className="small">
            AI extracts only from the transcript and cites a real excerpt for every insight. Missing information is
            not invented.
          </span>
        </div>
        <InlineNotice tone="demo">
          <strong>AI intelligence provider:</strong>{" "}
          {workflow.intelligence_provider_label || "Deterministic local rule-based demo analysis — not a production LLM"}.
          <br />
          {workflow.conversation_limitations?.slice(0, 3).join(" ") ||
            "AI outputs are labelled suggestions only and are not proof of attendance, a sale, a payment or authenticity."}
        </InlineNotice>
        {!transcript ? (
          <InlineNotice tone="warn">
            <strong>Transcript required.</strong> Generate and review a transcript before extracting insights.
            <div className="button-row">
              <button type="button" className="btn btn-secondary btn-small" onClick={() => goToStep("transcribe")}>
                Back to transcription
              </button>
              <button type="button" className="btn btn-ghost btn-small" onClick={() => void skipRecordingToManual()}>
                Continue with manual notes
              </button>
            </div>
          </InlineNotice>
        ) : (
          <>
            {!analysis && !analyzeBusy && (
              <div className="button-row">
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => void runAnalyze()}
                  disabled={!draft.recording_id}
                >
                  Extract business insights from transcript
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-small"
                  onClick={() => void skipRecordingToManual()}
                >
                  Skip AI insights — enter notes manually
                </button>
              </div>
            )}
            {analyzeBusy && (
              <p className="muted small" role="status">
                <span className="spinner spinner-inline" aria-hidden="true" /> Extracting grounded insights from
                the reviewed transcript…
              </p>
            )}
            {analyzeError && (
              <div className="form-error" role="alert">
                <strong>Insight extraction failed.</strong> {analyzeError}
                <div className="button-row">
                  <button type="button" className="btn btn-primary btn-small" onClick={() => void runAnalyze()}>
                    Retry extraction
                  </button>
                  <button type="button" className="btn btn-ghost btn-small" onClick={() => void skipRecordingToManual()}>
                    Continue with manual notes
                  </button>
                </div>
              </div>
            )}
            {analyzeMessage && (
              <p className="muted small" role="status">
                {analyzeMessage}
              </p>
            )}
            {analysis && (
              <div className="workflow-subcard conversation-analysis-card">
                <div className="workflow-subcard-head">
                  <strong>AI-generated conversation insights</strong>
                  <div className="chip-row">
                    <Pill tone={analysis.is_mock ? "warn" : "info"}>
                      {analysis.is_mock ? "Demo rule-based AI" : "Configured AI provider"}
                    </Pill>
                    {analysis.stale && <Pill tone="bad">Stale — transcript changed</Pill>}
                    <Pill tone="neutral">{analysis.insights.length} insight(s)</Pill>
                  </div>
                </div>
                <p className="muted small">{analysis.provider_label}. {analysis.limitation}</p>
                {analysis.stale && (
                  <InlineNotice tone="warn">
                    The transcript changed after this analysis was extracted, so these insights and
                    suggestions may be outdated. Re-extract insights before reviewing them.
                  </InlineNotice>
                )}
                <div className="ai-summary-box">
                  <span className="workflow-tag">AI summary — suggestion only, not BDM-confirmed</span>
                  <p className="small">{analysis.summary}</p>
                </div>
                {analysis.insights.length === 0 ? (
                  <p className="muted small">
                    No grounded business insights were detected in the transcript. Do not infer facts that are not
                    in the transcript; continue with manual notes.
                  </p>
                ) : (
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
                )}
                <div className="button-row">
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => void runAnalyze()}
                    disabled={analyzeBusy}
                  >
                    {analyzeBusy ? "Re-extracting…" : "Re-extract insights"}
                  </button>
                </div>
              </div>
            )}
            <div className="button-row">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setStepError(null);
                  goToStep("transcribe");
                }}
                disabled={analyzeBusy}
              >
                Back
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  setStepError(null);
                  goToStep("review");
                  window.scrollTo({ top: 0, behavior: "smooth" });
                }}
                disabled={analyzeBusy || !analysis || analysis.stale}
              >
                Next: review &amp; edit suggestions
              </button>
            </div>
            {analysis?.stale && (
              <p className="muted small">
                Re-extract insights for the edited transcript to unlock review and edit.
              </p>
            )}
          </>
        )}
      </div>
    );
  }

  if (draft.step === "review") {
    return (
      <div className="conversation-review-panel">
        {!draft.recording_id && draft.conversation_mode !== "recording" ? (
          <InlineNotice tone="info">
            <strong>Manual visit notes.</strong> No recording, transcript or AI suggestions are attached to this
            visit. Complete the BDM-confirmed fields below.
          </InlineNotice>
        ) : (
          <>
            {detailLoading && (
              <p className="muted small" role="status">
                Loading AI suggestions for this recording…
              </p>
            )}
            {detailError && (
              <div className="form-error" role="alert">
                {detailError}
              </div>
            )}
            {!detail && !detailLoading && draft.recording_id && (
              <InlineNotice tone="info">
                Recording {draft.recording_ref || `#${draft.recording_id}`} is attached. Transcript and AI
                suggestions are not loaded yet.
                <div className="button-row">
                  <button type="button" className="btn btn-secondary btn-small" onClick={() => goToStep("transcribe")}>
                    Go to transcription
                  </button>
                </div>
              </InlineNotice>
            )}
            {detail && !analysis && (
              <InlineNotice tone="info">
                No AI insights have been extracted for this recording yet. You can fill the visit fields manually
                below, or extract insights first.
                <div className="button-row">
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => void runAnalyze()}
                    disabled={!transcript || analyzeBusy}
                  >
                    {analyzeBusy ? "Extracting…" : "Extract insights now"}
                  </button>
                  {!transcript && (
                    <button type="button" className="btn btn-ghost btn-small" onClick={() => goToStep("transcribe")}>
                      Go to transcription
                    </button>
                  )}
                </div>
                {analyzeError && (
                  <p className="form-error" role="alert">
                    {analyzeError}
                  </p>
                )}
              </InlineNotice>
            )}
            {analysis && analysis.stale && (
              <InlineNotice tone="warn">
                <strong>AI analysis is stale.</strong> The transcript changed after these suggestions were
                extracted. Re-extract insights before applying them to visit fields.
                <div className="button-row">
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => void runAnalyze()}
                    disabled={analyzeBusy}
                  >
                    {analyzeBusy ? "Re-extracting…" : "Re-extract insights"}
                  </button>
                </div>
              </InlineNotice>
            )}
            {analyzeError && analysis && (
              <p className="form-error" role="alert">
                {analyzeError}
              </p>
            )}
            {analysis && !analysis.stale && (
              <div className="workflow-subcard conversation-review-card">
                <div className="workflow-subcard-head">
                  <strong>AI field suggestions &amp; follow-up recommendations — review before saving</strong>
                  <div className="chip-row">
                    <Pill tone="warn">AI suggestions — not BDM-confirmed</Pill>
                    <Pill tone="neutral">{analysis.suggestions.length} field suggestion(s)</Pill>
                    <Pill tone="neutral">{analysis.follow_up_recommendations.length} follow-up suggestion(s)</Pill>
                  </div>
                </div>
                <p className="muted small">
                  Every suggestion cites a transcript excerpt. Nothing is applied or saved as confirmed until you
                  accept/edit it. Accepted field suggestions are applied to the editable fields below, where you
                  remain responsible for the final BDM-confirmed values.
                </p>
                {suggestionError && (
                  <p className="form-error" role="alert">
                    {suggestionError}
                  </p>
                )}
                {suggestionMessage && (
                  <p className="muted small" role="status">
                    {suggestionMessage}
                  </p>
                )}
                {analysis.suggestions.length === 0 ? (
                  <p className="muted small">
                    No grounded field suggestions were extracted. Fill the fields manually below.
                  </p>
                ) : (
                  <div className="suggestion-list">
                    {analysis.suggestions.map((suggestion) => {
                      const busy = suggestionBusyId === suggestion.id;
                      const inputValue =
                        suggestionEdits[suggestion.id] ?? suggestion.final_value ?? suggestion.suggested_value;
                      const inputId = `suggestion-${suggestion.id}`;
                      return (
                        <div
                          key={suggestion.id}
                          className={`suggestion-card suggestion-${suggestion.status}`}
                        >
                          <div className="suggestion-head">
                            <strong>{suggestion.field_label}</strong>
                            <div className="chip-row">
                              <Pill tone={suggestionTone(suggestion.status)}>
                                {suggestion.status === "pending"
                                  ? "Pending BDM review"
                                  : suggestion.status === "accepted"
                                    ? "Accepted by BDM"
                                    : "Rejected by BDM"}
                              </Pill>
                              {suggestion.reviewed_at && (
                                <span className="muted small">{formatTimestamp(suggestion.reviewed_at)}</span>
                              )}
                            </div>
                          </div>
                          <blockquote className="excerpt-quote">
                            <span className="muted small">Cited transcript excerpt</span>
                            <p>{suggestion.excerpt}</p>
                          </blockquote>
                          <p className="muted small">{suggestion.rationale}</p>
                          <div className="form-row">
                            <label className="form-label" htmlFor={inputId}>
                              Review / edit value before accepting
                            </label>
                            {suggestion.field_name === "outcome" ? (
                              <select
                                id={inputId}
                                className="input"
                                value={inputValue}
                                onChange={(event) =>
                                  setSuggestionEdits((current) => ({
                                    ...current,
                                    [suggestion.id]: event.target.value,
                                  }))
                                }
                                disabled={busy}
                              >
                                {workflow.outcomes.map((option) => (
                                  <option key={option.value} value={option.value}>
                                    {option.label}
                                  </option>
                                ))}
                              </select>
                            ) : suggestion.field_name === "order_interest" ? (
                              <select
                                id={inputId}
                                className="input"
                                value={inputValue}
                                onChange={(event) =>
                                  setSuggestionEdits((current) => ({
                                    ...current,
                                    [suggestion.id]: event.target.value,
                                  }))
                                }
                                disabled={busy}
                              >
                                {workflow.order_interest_options.map((option) => (
                                  <option key={option.value} value={option.value}>
                                    {option.label}
                                  </option>
                                ))}
                              </select>
                            ) : suggestion.field_name === "collection_discussion" ? (
                              <select
                                id={inputId}
                                className="input"
                                value={inputValue}
                                onChange={(event) =>
                                  setSuggestionEdits((current) => ({
                                    ...current,
                                    [suggestion.id]: event.target.value,
                                  }))
                                }
                                disabled={busy}
                              >
                                {workflow.collection_discussion_options.map((option) => (
                                  <option key={option.value} value={option.value}>
                                    {option.label}
                                  </option>
                                ))}
                              </select>
                            ) : suggestion.field_name === "follow_up_date" ? (
                              <input
                                id={inputId}
                                className="input"
                                type="date"
                                min={businessDate}
                                value={inputValue}
                                onChange={(event) =>
                                  setSuggestionEdits((current) => ({
                                    ...current,
                                    [suggestion.id]: event.target.value,
                                  }))
                                }
                                disabled={busy}
                              />
                            ) : suggestion.field_name === "outcome_note" ||
                              suggestion.field_name === "collection_note" ? (
                              <textarea
                                id={inputId}
                                className="input textarea"
                                rows={2}
                                maxLength={1000}
                                value={inputValue}
                                onChange={(event) =>
                                  setSuggestionEdits((current) => ({
                                    ...current,
                                    [suggestion.id]: event.target.value,
                                  }))
                                }
                                disabled={busy}
                              />
                            ) : (
                              <input
                                id={inputId}
                                className="input"
                                type="text"
                                maxLength={300}
                                value={inputValue}
                                onChange={(event) =>
                                  setSuggestionEdits((current) => ({
                                    ...current,
                                    [suggestion.id]: event.target.value,
                                  }))
                                }
                                disabled={busy}
                              />
                            )}
                          </div>
                          <div className="button-row">
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              onClick={() => void reviewSuggestion(suggestion, "accepted")}
                              disabled={busy}
                            >
                              {busy
                                ? "Saving…"
                                : suggestion.status === "accepted"
                                  ? "Update accepted value"
                                  : "Accept suggestion"}
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost btn-small"
                              onClick={() => void reviewSuggestion(suggestion, "rejected")}
                              disabled={busy || suggestion.status === "rejected"}
                            >
                              Reject
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                <h4 className="workflow-subhead">AI follow-up recommendations</h4>
                <p className="muted small">
                  Accepting a recommendation creates or updates a persistent follow-up commitment that is attached
                  to this visit when you save. You can reject or edit it first. A follow-up is a planned action, not
                  proof that anything was paid or sold.
                </p>
                {recommendationError && (
                  <p className="form-error" role="alert">
                    {recommendationError}
                  </p>
                )}
                {recommendationMessage && (
                  <p className="muted small" role="status">
                    {recommendationMessage}
                  </p>
                )}
                {analysis.follow_up_recommendations.length === 0 ? (
                  <p className="muted small">
                    No grounded follow-up recommendations were extracted. You can still add a follow-up manually
                    below.
                  </p>
                ) : (
                  <div className="recommendation-list">
                    {analysis.follow_up_recommendations.map((recommendation) => {
                      const busy = recommendationBusyId === recommendation.id;
                      const edit = recommendationEdits[recommendation.id] ?? {};
                      const actionValue =
                        edit.action ??
                        recommendation.final_action ??
                        recommendation.suggested_action;
                      const responsibleValue =
                        edit.responsible ??
                        recommendation.final_responsible ??
                        recommendation.suggested_responsible;
                      const dueValue =
                        edit.due_date ?? recommendation.final_due_date ?? recommendation.suggested_due_date;
                      return (
                        <div
                          key={recommendation.id}
                          className={`suggestion-card suggestion-${recommendation.status}`}
                        >
                          <div className="suggestion-head">
                            <div>
                              <span className="workflow-tag">{recommendation.kind_label}</span>
                              <strong className="block-title">{recommendation.title}</strong>
                            </div>
                            <Pill tone={suggestionTone(recommendation.status)}>
                              {recommendation.status === "pending"
                                ? "Pending BDM review"
                                : recommendation.status === "accepted"
                                  ? recommendation.commitment_id
                                    ? `Accepted · follow-up #${recommendation.commitment_id}`
                                    : "Accepted"
                                  : "Rejected by BDM"}
                            </Pill>
                          </div>
                          <p className="small">{recommendation.detail}</p>
                          <blockquote className="excerpt-quote">
                            <span className="muted small">Cited transcript excerpt</span>
                            <p>{recommendation.excerpt}</p>
                          </blockquote>
                          <p className="muted small">{recommendation.rationale}</p>
                          <div className="form-row">
                            <label className="form-label" htmlFor={`rec-action-${recommendation.id}`}>
                              Follow-up action
                            </label>
                            <input
                              id={`rec-action-${recommendation.id}`}
                              className="input"
                              type="text"
                              maxLength={300}
                              value={actionValue}
                              onChange={(event) =>
                                setRecommendationEdits((current) => ({
                                  ...current,
                                  [recommendation.id]: {
                                    ...current[recommendation.id],
                                    action: event.target.value,
                                  },
                                }))
                              }
                              disabled={busy}
                            />
                          </div>
                          <div className="form-grid-two">
                            <div className="form-row">
                              <label className="form-label" htmlFor={`rec-owner-${recommendation.id}`}>
                                Responsible person
                              </label>
                              <input
                                id={`rec-owner-${recommendation.id}`}
                                className="input"
                                type="text"
                                maxLength={120}
                                value={responsibleValue}
                                onChange={(event) =>
                                  setRecommendationEdits((current) => ({
                                    ...current,
                                    [recommendation.id]: {
                                      ...current[recommendation.id],
                                      responsible: event.target.value,
                                    },
                                  }))
                                }
                                disabled={busy}
                              />
                            </div>
                            <div className="form-row">
                              <label className="form-label" htmlFor={`rec-due-${recommendation.id}`}>
                                Follow-up date
                              </label>
                              <input
                                id={`rec-due-${recommendation.id}`}
                                className="input"
                                type="date"
                                min={businessDate}
                                value={dueValue}
                                onChange={(event) =>
                                  setRecommendationEdits((current) => ({
                                    ...current,
                                    [recommendation.id]: {
                                      ...current[recommendation.id],
                                      due_date: event.target.value,
                                    },
                                  }))
                                }
                                disabled={busy}
                              />
                            </div>
                          </div>
                          <div className="button-row">
                            <button
                              type="button"
                              className="btn btn-primary btn-small"
                              onClick={() => void reviewRecommendation(recommendation, "accepted")}
                              disabled={busy}
                            >
                              {busy
                                ? "Saving…"
                                : recommendation.status === "accepted"
                                  ? "Update follow-up"
                                  : "Accept & create follow-up"}
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost btn-small"
                              onClick={() => void reviewRecommendation(recommendation, "rejected")}
                              disabled={busy || recommendation.status === "rejected"}
                            >
                              Reject
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>
    );
  }

  if (draft.step === "follow_up") {
    const acceptedSuggestions =
      analysis?.suggestions.filter((item) => item.status === "accepted") ?? [];
    const acceptedRecommendations =
      analysis?.follow_up_recommendations.filter((item) => item.status === "accepted") ?? [];
    if (!draft.recording_id && draft.conversation_mode !== "recording") {
      return (
        <div className="conversation-save-summary">
          <p className="muted small">
            Conversation recorded manually without audio, transcript or AI analysis.
          </p>
        </div>
      );
    }
    return (
      <div className="conversation-save-summary">
        <div className="workflow-subcard-head">
          <strong>Conversation summary attached to this visit</strong>
          <div className="chip-row">
            {draft.recording_id ? (
              <Pill tone="info">Recording {draft.recording_ref || `#${draft.recording_id}`}</Pill>
            ) : (
              <Pill tone="neutral">No recording</Pill>
            )}
            {transcript && (
              <Pill tone="neutral">
                {transcript.is_edited ? "Transcript edited by BDM" : "Transcript AI-generated"}
              </Pill>
            )}
            {acceptedRecommendations.length > 0 && (
              <Pill tone="good">{acceptedRecommendations.length} accepted follow-up(s)</Pill>
            )}
          </div>
        </div>
        <p className="muted small">
          AI transcript, insights and suggestions are supporting context only — not proof of attendance, a sale,
          a payment or authenticity. Visit fields and follow-ups saved from this screen are BDM-confirmed values.
        </p>
        {acceptedSuggestions.length > 0 && (
          <div className="ai-applied-list">
            <strong className="small">AI field suggestions accepted by BDM (applied to fields below)</strong>
            <ul className="plain-list">
              {acceptedSuggestions.map((item) => (
                <li key={item.id} className="small">
                  <strong>{item.field_label}:</strong> {item.final_value ?? item.suggested_value}
                </li>
              ))}
            </ul>
          </div>
        )}
        {acceptedRecommendations.length > 0 && (
          <div className="ai-applied-list">
            <strong className="small">Persistent follow-ups from accepted recommendations</strong>
            <ul className="plain-list">
              {acceptedRecommendations.map((item) => (
                <li key={item.id} className="small">
                  <strong>{item.final_action ?? item.suggested_action}</strong> ·{" "}
                  {item.final_due_date ?? item.suggested_due_date}
                  {item.final_responsible ? ` · ${item.final_responsible}` : ""}
                  {item.commitment_id ? ` · follow-up #${item.commitment_id}` : ""} — attached when you save
                </li>
              ))}
            </ul>
          </div>
        )}
        {!detail && draft.recording_id && detailLoading && (
          <p className="muted small" role="status">
            Loading attached conversation summary…
          </p>
        )}
      </div>
    );
  }

  return null;
}
