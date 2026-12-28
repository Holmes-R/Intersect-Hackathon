import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import type {
  AcknowledgementSummaryRequest,
  BdmSummary,
  CollectionDiscussion,
  EvidenceCategory,
  LocationEvidence,
  LocationStatus,
  OrderInterest,
  OtpActionResponse,
  OutletBriefResponse,
  QrSource,
  VisitEvidenceItem,
  WorkflowOutcome,
  WorkflowStep,
  WorkflowVisitCreateRequest,
  WorkflowVisitResponse,
} from "../types";
import { formatShortDate, formatTimestamp } from "../utils";
import { AlertIcon, ShieldIcon } from "./Icons";
import { ConversationDetailCard } from "./ConversationDetailCard";
import { ConversationWorkflow } from "./ConversationWorkflow";
import { EvidencePhotoCards } from "./EvidencePhotos";
import { InlineNotice, Pill } from "./States";

export interface WorkflowDraft {
  version: 1;
  outlet_code: string;
  client_request_id: string;
  step: WorkflowStep;
  outcome: WorkflowOutcome | "";
  outcome_note: string;
  blocker: string;
  order_interest: OrderInterest | "";
  collection_discussion: CollectionDiscussion | "";
  collection_note: string;
  agreed_action: string;
  responsible_person: string;
  follow_up_date: string;
  completed_commitment_ids: number[];
  confirmation_method: "qr" | "manual" | "";
  confirmation_qr_payload: string;
  qr_source: QrSource | "";
  qr_confirmed: boolean;
  manual_reason: string;
  location_status: LocationStatus;
  location: LocationEvidence | null;
  photos: VisitEvidenceItem[];
  missing_photo_reason: string;
  missing_location_reason: string;
  otp_challenge_ref: string;
  otp_status: string;
  otp_label: string;
  otp_message: string;
  otp_expires_at: string;
  otp_resend_available_at: string;
  otp_attempts_remaining: number | null;
  otp_contact_masked: string;
  otp_contact_status: string;
  otp_verified: boolean;
  otp_summary_key: string;
  conversation_mode: "recording" | "manual" | "";
  language_hint: string;
  consent_id: number | null;
  consent_ref: string;
  consent_method: "verbal" | "written" | "";
  consent_note: string;
  consent_at: string;
  recording_id: number | null;
  recording_ref: string;
  recording_client_id: string;
  recording_duration: number;
  recording_uploaded: boolean;
  recording_captured_at: string;
}

interface PhotoLocationReading {
  status: LocationStatus;
  latitude?: number;
  longitude?: number;
  accuracy_m?: number;
  captured_at?: string;
}

interface PendingCapture {
  client_capture_id: string;
  blob: Blob;
  dataUrl: string;
  category: EvidenceCategory;
  captured_at_client: string;
  location: PhotoLocationReading;
  uploading: boolean;
  upload_error: string | null;
}

interface DetectedBarcode {
  rawValue: string;
}

interface BarcodeDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedBarcode[]>;
}

type BarcodeDetectorCtor = new (options?: { formats?: string[] }) => BarcodeDetectorLike;

function makeRequestId(): string {
  const random =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  return `wf-${random}`;
}

function draftStorageKey(bdmCode: string, outletCode: string): string {
  return `visit-companion.workflow-draft.v1:${bdmCode}:${outletCode}`;
}

function makeInitialDraft(outletCode: string, suggestedDate: string): WorkflowDraft {
  return {
    version: 1,
    outlet_code: outletCode,
    client_request_id: makeRequestId(),
    step: "confirm",
    outcome: "",
    outcome_note: "",
    blocker: "",
    order_interest: "",
    collection_discussion: "",
    collection_note: "",
    agreed_action: "",
    responsible_person: "",
    follow_up_date: suggestedDate,
    completed_commitment_ids: [],
    confirmation_method: "",
    confirmation_qr_payload: "",
    qr_source: "",
    qr_confirmed: false,
    manual_reason: "",
    location_status: "not_requested",
    location: null,
    photos: [],
    missing_photo_reason: "",
    missing_location_reason: "",
    otp_challenge_ref: "",
    otp_status: "",
    otp_label: "",
    otp_message: "",
    otp_expires_at: "",
    otp_resend_available_at: "",
    otp_attempts_remaining: null,
    otp_contact_masked: "",
    otp_contact_status: "",
    otp_verified: false,
    otp_summary_key: "",
    conversation_mode: "",
    language_hint: "ta-en",
    consent_id: null,
    consent_ref: "",
    consent_method: "",
    consent_note: "",
    consent_at: "",
    recording_id: null,
    recording_ref: "",
    recording_client_id: "",
    recording_duration: 0,
    recording_uploaded: false,
    recording_captured_at: "",
  };
}

function currentSummaryKey(draft: WorkflowDraft): string {
  return JSON.stringify({
    outcome: draft.outcome,
    outcome_note: draft.outcome_note.trim(),
    blocker: draft.blocker.trim(),
    order_interest: draft.order_interest,
    collection_discussion: draft.collection_discussion,
    collection_note: draft.collection_note.trim(),
    agreed_action: draft.agreed_action.trim(),
    responsible_person: draft.responsible_person.trim(),
    follow_up_date: draft.follow_up_date,
  });
}

function summaryRequestFromDraft(
  draft: WorkflowDraft,
  outletCode: string,
): AcknowledgementSummaryRequest {
  return {
    outlet_code: outletCode,
    client_request_id: draft.client_request_id,
    outcome: "conversation_completed",
    outcome_note: draft.outcome_note.trim() || null,
    blocker: draft.blocker.trim() || null,
    order_interest: (draft.order_interest || null) as OrderInterest | null,
    collection_discussion: (draft.collection_discussion || null) as CollectionDiscussion | null,
    collection_note: draft.collection_note.trim() || null,
    agreed_action: draft.agreed_action.trim() || null,
    responsible_person: draft.responsible_person.trim() || null,
    follow_up_date: draft.follow_up_date || null,
  };
}

function loadDraft(storageKey: string, outletCode: string, suggestedDate: string): WorkflowDraft | null {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<WorkflowDraft> | null;
    if (!parsed || parsed.version !== 1 || parsed.outlet_code !== outletCode) return null;
    const base = makeInitialDraft(outletCode, suggestedDate);
    const restored: WorkflowDraft = { ...base, ...parsed };
    restored.version = 1;
    restored.outlet_code = outletCode;
    restored.client_request_id =
      typeof parsed.client_request_id === "string" && parsed.client_request_id.length >= 8
        ? parsed.client_request_id
        : base.client_request_id;
    if (!Array.isArray(restored.completed_commitment_ids)) restored.completed_commitment_ids = [];
    if (!Array.isArray(restored.photos)) restored.photos = [];
    if (typeof restored.otp_verified !== "boolean") restored.otp_verified = false;
    if (typeof restored.recording_uploaded !== "boolean") restored.recording_uploaded = false;
    if (typeof restored.recording_id !== "number") restored.recording_id = null;
    if (typeof restored.consent_id !== "number") restored.consent_id = null;
    if (typeof restored.recording_duration !== "number") restored.recording_duration = 0;
    if (!["recording", "manual", ""].includes(restored.conversation_mode)) {
      restored.conversation_mode = "";
    }
    const rawStep = (parsed as { step?: string }).step;
    const allowedSteps = [
      "confirm",
      "consent",
      "record",
      "transcribe",
      "insights",
      "review",
      "follow_up",
    ];
    if (rawStep === "conversation") {
      // Earlier drafts had a single conversation step; keep their notes in the review step.
      restored.step = "review";
    } else if (rawStep && allowedSteps.includes(rawStep)) {
      restored.step = rawStep as WorkflowStep;
    } else {
      restored.step = "confirm";
    }
    return restored;
  } catch {
    return null;
  }
}

function evidenceForDraft(draft: WorkflowDraft): Array<{ label: string; detail: string; tone: "good" | "warn" | "neutral" | "info" }> {
  const rows: Array<{ label: string; detail: string; tone: "good" | "warn" | "neutral" | "info" }> = [];
  if (draft.confirmation_method === "qr" && draft.qr_confirmed) {
    rows.push({
      label:
        draft.qr_source === "camera_scan"
          ? "Camera QR scan matched outlet label"
          : draft.qr_source === "manual_entry"
            ? "Entered QR label payload matched outlet"
            : "Demo QR label payload matched outlet (not a camera scan)",
      detail: `Payload ${draft.confirmation_qr_payload}. Static label matching is not proof of a conversation or physical presence.`,
      tone: "info",
    });
  } else if (draft.confirmation_method === "manual" && draft.manual_reason.trim()) {
    rows.push({
      label: "Outlet confirmed manually by BDM",
      detail: `${draft.manual_reason.trim()} — self-reported, not independent verification.`,
      tone: "warn",
    });
  }
  if (draft.photos.length > 0) {
    const flagged = draft.photos.filter(
      (photo) => photo.duplicate_status !== "none" || photo.proximity_status === "outside_threshold",
    );
    rows.push({
      label:
        flagged.length > 0
          ? "Photo evidence available — review flag present"
          : "Photo evidence available",
      detail: `${draft.photos.length} live-camera photo(s) attached: ${draft.photos
        .map((photo) => `${photo.evidence_ref} (${photo.category === "bdm_photo" ? "BDM signage photo" : "Shop evidence"})`)
        .join(", ")}. ${
        flagged.length > 0
          ? "Duplicate or location review flags are for manager review, not proof of fraud."
          : "Server hashing found no duplicate/similar match so far."
      }`,
      tone: flagged.length > 0 ? "warn" : "good",
    });
    for (const photo of draft.photos) {
      rows.push({
        label: `Photo ${photo.evidence_ref} · ${photo.category === "bdm_photo" ? "BDM photo with outlet signage" : "Shop evidence"}`,
        detail: `Client capture ${formatTimestamp(photo.captured_at_client)} · server receipt ${formatTimestamp(
          photo.received_at_server,
        )} · ${
          photo.location_status === "captured"
            ? `${photo.latitude?.toFixed(5)}, ${photo.longitude?.toFixed(5)} (±${photo.accuracy_m?.toFixed(0)} m); approx proximity ${photo.proximity_status.replaceAll("_", " ")}${photo.distance_m !== null ? ` (${photo.distance_m.toFixed(1)} m)` : ""}`
            : `location ${photo.location_status.replaceAll("_", " ")}`
        } · duplicate ${photo.duplicate_status.replaceAll("_", " ")}`,
        tone:
          photo.duplicate_status !== "none" || photo.proximity_status === "outside_threshold"
            ? "warn"
            : "info",
      });
    }
  } else {
    rows.push({
      label: "No photo evidence attached yet",
      detail: draft.missing_photo_reason.trim()
        ? `No live-camera photo attached. Reason recorded: ${draft.missing_photo_reason.trim()}`
        : "Photos are optional. Use live camera capture only; record a reason below if no photo is attached.",
      tone: "neutral",
    });
  }
  switch (draft.location_status) {
    case "captured":
      rows.push({
        label: "Browser location captured (single reading)",
        detail: draft.location
          ? `${draft.location.latitude.toFixed(5)}, ${draft.location.longitude.toFixed(5)} (±${draft.location.accuracy_m.toFixed(0)} m) at ${draft.location.captured_at}. Optional, not matched to outlet coordinates, not proof of a visit or conversation. No continuous tracking.`
          : "Captured location missing.",
        tone: "info",
      });
      break;
    case "denied":
      rows.push({
        label: "Browser location not captured — permission denied",
        detail: "Visit can continue without location; no location evidence is stored.",
        tone: "neutral",
      });
      break;
    case "unavailable":
      rows.push({
        label: "Browser location not captured — unavailable or timed out",
        detail: "Visit can continue without location; no location evidence is stored.",
        tone: "neutral",
      });
      break;
    default:
      rows.push({
        label: "Browser location not requested",
        detail: "Optional single reading only; location is not required.",
        tone: "neutral",
      });
  }
  return rows;
}

export function VisitWorkflow({
  data,
  bdm,
  onSaved,
}: {
  data: OutletBriefResponse;
  bdm: BdmSummary;
  onSaved: () => void;
}) {
  const workflow = data.workflow;
  const outlet = data.outlet;
  const storageKey = draftStorageKey(bdm.bdm_code, outlet.outlet_code);
  const suggestedDate = workflow?.suggested_follow_up_date ?? data.business_date;

  const [restoredFromDraft] = useState(() =>
    Boolean(loadDraft(storageKey, outlet.outlet_code, suggestedDate)),
  );
  const [draft, setDraft] = useState<WorkflowDraft>(() => {
    const restored = loadDraft(storageKey, outlet.outlet_code, suggestedDate);
    return restored ?? makeInitialDraft(outlet.outlet_code, suggestedDate);
  });
  const [touched, setTouched] = useState(restoredFromDraft);
  const [restoredNotice, setRestoredNotice] = useState(restoredFromDraft);
  const [stepError, setStepError] = useState<string | null>(null);
  const [qrInput, setQrInput] = useState("");
  const [qrBusy, setQrBusy] = useState(false);
  const [qrError, setQrError] = useState<string | null>(null);
  const [qrMessage, setQrMessage] = useState<string | null>(null);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraBusy, setCameraBusy] = useState(false);
  const [cameraMessage, setCameraMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedResponse, setSavedResponse] = useState<WorkflowVisitResponse | null>(null);

  const [photoCategory, setPhotoCategory] = useState<EvidenceCategory>("bdm_photo");
  const [facingMode, setFacingMode] = useState<"environment" | "user">("environment");
  const [evidenceCameraActive, setEvidenceCameraActive] = useState(false);
  const [evidenceCameraBusy, setEvidenceCameraBusy] = useState(false);
  const [evidenceCameraError, setEvidenceCameraError] = useState<string | null>(null);
  const [pendingCapture, setPendingCapture] = useState<PendingCapture | null>(null);
  const [photoMessage, setPhotoMessage] = useState<string | null>(null);
  const [otpInput, setOtpInput] = useState("");
  const [otpBusy, setOtpBusy] = useState(false);
  const [otpError, setOtpError] = useState<string | null>(null);
  const [nowTick, setNowTick] = useState(() => Date.now());

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const scanTimerRef = useRef<number | null>(null);
  const savingRef = useRef(false);
  const evidenceVideoRef = useRef<HTMLVideoElement | null>(null);
  const evidenceStreamRef = useRef<MediaStream | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const captureSessionRef = useRef<{ token: string; expiresAt: number } | null>(null);
  const pendingCaptureRef = useRef<PendingCapture | null>(null);

  pendingCaptureRef.current = pendingCapture;

  const updateDraft = useCallback((patch: Partial<WorkflowDraft>) => {
    setTouched(true);
    setDraft((current) => ({ ...current, ...patch }));
  }, []);

  useEffect(() => {
    if (!touched || savedResponse) return;
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(draft));
    } catch {
      // Storage may be unavailable in private modes; the on-screen draft still works.
    }
  }, [draft, storageKey, touched, savedResponse]);

  const stopCamera = useCallback(() => {
    if (scanTimerRef.current !== null) {
      window.clearInterval(scanTimerRef.current);
      scanTimerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setCameraActive(false);
  }, []);

  useEffect(() => stopCamera, [stopCamera]);

  const stopEvidenceCamera = useCallback(() => {
    if (evidenceStreamRef.current) {
      evidenceStreamRef.current.getTracks().forEach((track) => track.stop());
      evidenceStreamRef.current = null;
    }
    if (evidenceVideoRef.current) {
      evidenceVideoRef.current.srcObject = null;
    }
    setEvidenceCameraActive(false);
  }, []);

  useEffect(() => {
    return () => {
      stopEvidenceCamera();
      const pending = pendingCaptureRef.current;
      if (pending) URL.revokeObjectURL(pending.dataUrl);
    };
  }, [stopEvidenceCamera]);

  // After Retake, the live <video> element mounts on the next render. Attach the
  // already-started stream once the preview element is available.
  useEffect(() => {
    const video = evidenceVideoRef.current;
    const stream = evidenceStreamRef.current;
    if (!evidenceCameraActive || pendingCapture || !video || !stream) return;
    if (video.srcObject !== stream) {
      video.srcObject = stream;
      void video.play().catch(() => undefined);
    }
  }, [evidenceCameraActive, pendingCapture]);

  useEffect(() => {
    if (!draft.otp_resend_available_at) return;
    const timer = window.setInterval(() => setNowTick(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [draft.otp_resend_available_at]);

  const newClientCaptureId = useCallback(() => {
    const random =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
    return `cap-${random}`;
  }, []);

  const discardPendingCapture = useCallback(() => {
    setPendingCapture((current) => {
      if (current) URL.revokeObjectURL(current.dataUrl);
      return null;
    });
  }, []);

  const startEvidenceCamera = useCallback(
    async (modeOverride?: "environment" | "user") => {
      const mode = modeOverride ?? facingMode;
      setEvidenceCameraError(null);
      setPhotoMessage(null);
      if (
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== "function"
      ) {
        setEvidenceCameraError(
          "Live camera capture is not available in this browser or context (it needs HTTPS or localhost with camera permission). You can continue and save without a photo and record a reason below.",
        );
        return;
      }
      setEvidenceCameraBusy(true);
      stopEvidenceCamera();
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video:
            mode === "user"
              ? { facingMode: "user" }
              : { facingMode: { ideal: "environment" } },
          audio: false,
        });
        evidenceStreamRef.current = stream;
        setEvidenceCameraActive(true);
        const video = evidenceVideoRef.current;
        if (video) {
          video.srcObject = stream;
          await video.play().catch(() => undefined);
        }
      } catch (error) {
        const name = (error as { name?: string }).name;
        setEvidenceCameraError(
          name === "NotAllowedError" || name === "PermissionDeniedError"
            ? "Camera permission was denied or blocked. You can still record the visit without a photo and note the reason below."
            : name === "NotFoundError" || name === "DevicesNotFoundError"
              ? "No usable camera was found on this device. You can still record the visit without a photo and note the reason below."
              : "Live camera could not start in this browser or device. You can still record the visit without a photo and note the reason below.",
        );
        stopEvidenceCamera();
      } finally {
        setEvidenceCameraBusy(false);
      }
    },
    [facingMode, stopEvidenceCamera],
  );

  const switchFacingMode = useCallback(
    (mode: "environment" | "user") => {
      setFacingMode(mode);
      if (evidenceCameraActive) {
        void startEvidenceCamera(mode);
      }
    },
    [evidenceCameraActive, startEvidenceCamera],
  );

  const readLocationForCapture = useCallback((): Promise<PhotoLocationReading> => {
    return new Promise((resolve) => {
      if (!("geolocation" in navigator)) {
        resolve({ status: "unavailable" });
        return;
      }
      let settled = false;
      const finish = (reading: PhotoLocationReading) => {
        if (settled) return;
        settled = true;
        resolve(reading);
      };
      const timer = window.setTimeout(() => finish({ status: "unavailable" }), 7000);
      navigator.geolocation.getCurrentPosition(
        (position) => {
          window.clearTimeout(timer);
          finish({
            status: "captured",
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
            accuracy_m: position.coords.accuracy,
            captured_at: new Date(position.timestamp || Date.now()).toISOString(),
          });
        },
        (error) => {
          window.clearTimeout(timer);
          finish({
            status: error.code === error.PERMISSION_DENIED ? "denied" : "unavailable",
          });
        },
        { enableHighAccuracy: true, timeout: 6500, maximumAge: 0 },
      );
    });
  }, []);

  const captureLivePhoto = useCallback(async () => {
    setEvidenceCameraError(null);
    setPhotoMessage(null);
    const video = evidenceVideoRef.current;
    if (!video || video.readyState < 2 || video.videoWidth === 0 || video.videoHeight === 0) {
      setEvidenceCameraError("Camera preview is not ready yet. Wait for the live preview and try again.");
      return;
    }
    const maxEdge = 1280;
    const scale = Math.min(1, maxEdge / Math.max(video.videoWidth, video.videoHeight));
    const width = Math.max(1, Math.round(video.videoWidth * scale));
    const height = Math.max(1, Math.round(video.videoHeight * scale));
    const canvas = captureCanvasRef.current ?? document.createElement("canvas");
    captureCanvasRef.current = canvas;
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) {
      setEvidenceCameraError("Could not capture the camera frame in this browser.");
      return;
    }
    context.drawImage(video, 0, 0, width, height);
    const capturedAtClient = new Date().toISOString();
    const blobPromise = new Promise<Blob | null>((resolve) =>
      canvas.toBlob((blob) => resolve(blob), "image/jpeg", 0.88),
    );
    const locationPromise = readLocationForCapture();
    setEvidenceCameraBusy(true);
    try {
      const [blob, location] = await Promise.all([blobPromise, locationPromise]);
      if (!blob) {
        setEvidenceCameraError("Could not encode the captured frame. Please try again.");
        return;
      }
      stopEvidenceCamera();
      const dataUrl = URL.createObjectURL(blob);
      setPendingCapture((current) => {
        if (current) URL.revokeObjectURL(current.dataUrl);
        return {
          client_capture_id: newClientCaptureId(),
          blob,
          dataUrl,
          category: photoCategory,
          captured_at_client: capturedAtClient,
          location,
          uploading: false,
          upload_error: null,
        };
      });
    } catch {
      setEvidenceCameraError("Could not capture the photo. Please try again or continue without a photo.");
    } finally {
      setEvidenceCameraBusy(false);
    }
  }, [newClientCaptureId, photoCategory, readLocationForCapture, stopEvidenceCamera]);

  const retakeLivePhoto = useCallback(() => {
    discardPendingCapture();
    void startEvidenceCamera(facingMode);
  }, [discardPendingCapture, facingMode, startEvidenceCamera]);

  const getCaptureToken = useCallback(async () => {
    const cached = captureSessionRef.current;
    if (cached && cached.expiresAt > Date.now() + 5000) return cached.token;
    const session = await api.createCaptureSession({
      outlet_code: outlet.outlet_code,
      client_request_id: draft.client_request_id,
    });
    captureSessionRef.current = {
      token: session.session_token,
      expiresAt: new Date(session.expires_at).getTime(),
    };
    return session.session_token;
  }, [draft.client_request_id, outlet.outlet_code]);

  const attachPendingPhoto = useCallback(async () => {
    const pending = pendingCaptureRef.current;
    if (!pending || pending.uploading) return;
    setEvidenceCameraError(null);
    setPendingCapture({ ...pending, uploading: true, upload_error: null });
    try {
      const token = await getCaptureToken();
      const form = new FormData();
      form.append("capture_token", token);
      form.append("client_capture_id", pending.client_capture_id);
      form.append("category", pending.category);
      form.append("captured_at", pending.captured_at_client);
      form.append("location_status", pending.location.status);
      if (pending.location.status === "captured") {
        form.append("latitude", String(pending.location.latitude));
        form.append("longitude", String(pending.location.longitude));
        form.append("accuracy_m", String(pending.location.accuracy_m));
        form.append("location_captured_at", pending.location.captured_at ?? "");
      }
      form.append("file", pending.blob, "live-capture.jpg");
      const response = await api.uploadEvidence(form);
      const evidence = response.evidence;
      updateDraft({ photos: [...draft.photos, evidence] });
      setPhotoMessage(response.message);
      discardPendingCapture();
    } catch (error) {
      captureSessionRef.current = null;
      const message =
        error instanceof ApiError
          ? error.detail
          : "Could not upload this photo. It is still on this screen; retry when the API is available, or remove it and continue without a photo.";
      setPendingCapture((current) =>
        current ? { ...current, uploading: false, upload_error: message } : current,
      );
    }
  }, [discardPendingCapture, draft.photos, getCaptureToken, updateDraft]);

  const validateQr = useCallback(
    async (payload: string, source: QrSource) => {
      const cleaned = payload.trim();
      setQrError(null);
      setQrMessage(null);
      if (!cleaned) {
        setQrError("Enter or scan an outlet label payload first.");
        return;
      }
      setQrBusy(true);
      try {
        const response = await api.validateQr({
          outlet_code: outlet.outlet_code,
          qr_payload: cleaned,
        });
        updateDraft({
          confirmation_method: "qr",
          confirmation_qr_payload: cleaned,
          qr_source: source,
          qr_confirmed: true,
        });
        setQrMessage(response.message);
        setStepError(null);
      } catch (error) {
        updateDraft({ confirmation_method: "qr", qr_confirmed: false });
        setQrError(
          error instanceof ApiError
            ? error.detail
            : "Could not validate this QR label. Check the payload and try again.",
        );
      } finally {
        setQrBusy(false);
      }
    },
    [outlet.outlet_code, updateDraft],
  );

  const startCamera = useCallback(async () => {
    setCameraMessage(null);
    setQrError(null);
    const Detector = (
      window as unknown as { BarcodeDetector?: BarcodeDetectorCtor }
    ).BarcodeDetector;
    if (
      !Detector ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== "function"
    ) {
      setCameraMessage(
        "Camera QR scanning is not available in this browser or context. Use the clearly labelled demo alternative below or manual confirmation.",
      );
      return;
    }
    setCameraBusy(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      streamRef.current = stream;
      setCameraActive(true);
      const video = videoRef.current;
      if (video) {
        video.srcObject = stream;
        await video.play().catch(() => undefined);
      }
      const detector = new Detector({ formats: ["qr_code"] });
      let scanning = true;
      scanTimerRef.current = window.setInterval(async () => {
        if (!scanning || !videoRef.current || videoRef.current.readyState < 2) return;
        try {
          const codes = await detector.detect(videoRef.current);
          const raw = codes.find((item) => item.rawValue)?.rawValue;
          if (raw) {
            scanning = false;
            stopCamera();
            await validateQr(raw, "camera_scan");
          }
        } catch {
          // Ignore transient decode failures while the video warms up.
        }
      }, 450);
    } catch (error) {
      const name = (error as { name?: string }).name;
      setCameraMessage(
        name === "NotAllowedError" || name === "PermissionDeniedError"
          ? "Camera permission was denied or blocked. Use the clearly labelled demo alternative below or manual confirmation."
          : "Camera could not start in this browser or device. Use the clearly labelled demo alternative below or manual confirmation.",
      );
      stopCamera();
    } finally {
      setCameraBusy(false);
    }
  }, [stopCamera, validateQr]);

  const captureLocation = useCallback(() => {
    setStepError(null);
    if (!("geolocation" in navigator)) {
      updateDraft({ location_status: "unavailable", location: null });
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        updateDraft({
          location_status: "captured",
          location: {
            latitude: position.coords.latitude,
            longitude: position.coords.longitude,
            accuracy_m: position.coords.accuracy,
            captured_at: new Date(position.timestamp).toISOString(),
          },
        });
      },
      (error) => {
        updateDraft({
          location_status: error.code === error.PERMISSION_DENIED ? "denied" : "unavailable",
          location: null,
        });
      },
      { enableHighAccuracy: false, timeout: 8000, maximumAge: 0 },
    );
  }, [updateDraft]);

  const applyOtpResponse = useCallback(
    (response: OtpActionResponse, summaryKey: string) => {
      updateDraft({
        otp_challenge_ref: response.challenge_ref ?? draft.otp_challenge_ref,
        otp_status: response.status,
        otp_label: response.label,
        otp_message: response.message,
        otp_expires_at: response.expires_at ?? "",
        otp_resend_available_at: response.resend_available_at ?? "",
        otp_attempts_remaining: response.attempts_remaining ?? null,
        otp_contact_masked: response.contact_phone_masked ?? "",
        otp_contact_status: response.contact_status,
        otp_verified: response.verified,
        otp_summary_key: summaryKey,
      });
    },
    [draft.otp_challenge_ref, updateDraft],
  );

  const requestOtp = useCallback(
    async (resend: boolean) => {
      if (!draft.outcome || draft.outcome !== "conversation_completed") return;
      setOtpBusy(true);
      setOtpError(null);
      setStepError(null);
      const key = currentSummaryKey(draft);
      try {
        const response = await api.prepareOtp({
          ...summaryRequestFromDraft(draft, outlet.outlet_code),
          resend,
        });
        applyOtpResponse(response, key);
        if (response.verified) setOtpInput("");
      } catch (error) {
        setOtpError(
          error instanceof ApiError
            ? error.detail
            : "Could not request an OTP. Check the API connection and try again; you can still save without acknowledgement.",
        );
      } finally {
        setOtpBusy(false);
      }
    },
    [applyOtpResponse, draft, outlet.outlet_code],
  );

  const verifyOtpCode = useCallback(async () => {
    const ref = draft.otp_challenge_ref;
    if (!ref) {
      setOtpError("Request a shopkeeper OTP first.");
      return;
    }
    if (!/^\d{4}$/.test(otpInput.trim())) {
      setOtpError("Enter the 4-digit code shown in the separate simulated shopkeeper interface.");
      return;
    }
    setOtpBusy(true);
    setOtpError(null);
    setStepError(null);
    const key = currentSummaryKey(draft);
    try {
      const response = await api.verifyOtp({
        ...summaryRequestFromDraft(draft, outlet.outlet_code),
        challenge_ref: ref,
        otp: otpInput.trim(),
      });
      applyOtpResponse(response, key);
      if (response.verified) {
        setOtpInput("");
      }
    } catch (error) {
      setOtpError(
        error instanceof ApiError
          ? error.detail
          : "Could not verify the OTP. Check the API connection and try again; you can still save without acknowledgement.",
      );
    } finally {
      setOtpBusy(false);
    }
  }, [applyOtpResponse, draft, otpInput, outlet.outlet_code]);

  const confirmManual = useCallback(() => {
    updateDraft({
      confirmation_method: "manual",
      qr_confirmed: false,
      confirmation_qr_payload: "",
      qr_source: "",
    });
    setQrError(null);
    setQrMessage(null);
    setStepError(null);
  }, [updateDraft]);

  const chooseQrMethod = useCallback(() => {
    updateDraft({ confirmation_method: "qr", manual_reason: "" });
    setStepError(null);
  }, [updateDraft]);

  const selectOutcome = useCallback(
    (outcome: WorkflowOutcome) => {
      const option = workflow?.outcomes.find((item) => item.value === outcome);
      const needsConversation = Boolean(option?.requires_conversation);
      if (needsConversation) {
        updateDraft({
          outcome,
          follow_up_date: draft.follow_up_date || suggestedDate,
        });
      } else {
        updateDraft({
          outcome,
          outcome_note: draft.outcome_note,
          blocker: "",
          order_interest: "",
          collection_discussion: "",
          collection_note: "",
          agreed_action: "",
          responsible_person: "",
          follow_up_date: "",
        });
      }
      setStepError(null);
    },
    [draft.follow_up_date, draft.outcome_note, suggestedDate, updateDraft, workflow],
  );

  const discardDraft = useCallback(() => {
    try {
      window.localStorage.removeItem(storageKey);
    } catch {
      // ignore storage failures
    }
    stopCamera();
    stopEvidenceCamera();
    discardPendingCapture();
    captureSessionRef.current = null;
    setDraft(makeInitialDraft(outlet.outlet_code, suggestedDate));
    setTouched(false);
    setRestoredNotice(false);
    setStepError(null);
    setQrError(null);
    setQrMessage(null);
    setSaveError(null);
    setCameraMessage(null);
    setQrInput("");
    setEvidenceCameraError(null);
    setPhotoMessage(null);
    setOtpInput("");
    setOtpError(null);
  }, [
    discardPendingCapture,
    outlet.outlet_code,
    stopCamera,
    stopEvidenceCamera,
    storageKey,
    suggestedDate,
  ]);

  const confirmationReady = useMemo(() => {
    if (draft.confirmation_method === "qr") {
      return draft.qr_confirmed && Boolean(draft.confirmation_qr_payload);
    }
    if (draft.confirmation_method === "manual") {
      return draft.manual_reason.trim().length > 0;
    }
    return false;
  }, [draft.confirmation_method, draft.confirmation_qr_payload, draft.manual_reason, draft.qr_confirmed]);

  if (!workflow) {
    return null;
  }

  const openCommitments = data.commitments.filter((item) => item.status === "open");
  const selectedOutcome = workflow.outcomes.find((item) => item.value === draft.outcome);
  const isCompleted = draft.outcome === "conversation_completed";

  function goToConsent() {
    setStepError(null);
    if (draft.confirmation_method === "qr" && !draft.qr_confirmed) {
      setStepError("Validate the outlet QR label before continuing, or confirm manually with a reason.");
      return;
    }
    if (draft.confirmation_method === "manual" && !draft.manual_reason.trim()) {
      setStepError("Add a short reason for manual outlet confirmation before continuing.");
      return;
    }
    if (!confirmationReady) {
      setStepError("Confirm this outlet first using its QR label or manual confirmation with a reason.");
      return;
    }
    stopEvidenceCamera();
    updateDraft({ step: "consent" });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function goToFollowUp() {
    setStepError(null);
    if (!draft.outcome) {
      setStepError("Choose a visit outcome.");
      return;
    }
    if (isCompleted) {
      if (!draft.outcome_note.trim()) {
        setStepError("Add a short note about what was discussed.");
        return;
      }
      if (!draft.blocker.trim()) {
        setStepError("Record the main blocker (or “No clear blocker” if none).");
        return;
      }
      if (!draft.order_interest) {
        setStepError("Record order interest (it is not a fulfilled order).");
        return;
      }
      if (!draft.collection_discussion) {
        setStepError("Record whether collection was discussed (it is not verified payment).");
        return;
      }
    }
    updateDraft({ step: "follow_up" });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function validateFollowUpFields(): string | null {
    const hasAny = Boolean(
      draft.agreed_action.trim() ||
        draft.responsible_person.trim() ||
        (isCompleted && draft.follow_up_date),
    );
    if (isCompleted && !hasAny) {
      return "Agree an action, responsible person and follow-up date for a completed conversation.";
    }
    if (!isCompleted && !hasAny) return null;
    if (!draft.agreed_action.trim()) return "Add the agreed action.";
    if (!draft.responsible_person.trim()) return "Add the responsible person.";
    if (!draft.follow_up_date) return "Choose a follow-up date.";
    if (draft.follow_up_date < data.business_date) {
      return `Follow-up date cannot be before the demo business date (${formatShortDate(data.business_date)}).`;
    }
    return null;
  }

  async function saveVisit() {
    if (savingRef.current) return;
    setStepError(null);
    setSaveError(null);
    const followUpIssue = validateFollowUpFields();
    if (followUpIssue) {
      setStepError(followUpIssue);
      return;
    }
    if (!draft.outcome) {
      setStepError("Choose a visit outcome.");
      return;
    }
    if (!confirmationReady) {
      setStepError("Confirm this outlet before saving.");
      return;
    }
    const followUpPayload =
      draft.agreed_action.trim() && draft.responsible_person.trim() && draft.follow_up_date
        ? {
            agreed_action: draft.agreed_action.trim(),
            responsible_person: draft.responsible_person.trim(),
            follow_up_date: draft.follow_up_date,
          }
        : {};
    const payload: WorkflowVisitCreateRequest = {
      outlet_code: outlet.outlet_code,
      client_request_id: draft.client_request_id,
      outcome: draft.outcome,
      confirmation:
        draft.confirmation_method === "qr"
          ? {
              method: "qr",
              qr_payload: draft.confirmation_qr_payload,
              qr_source:
                draft.qr_source === "camera_scan" ||
                draft.qr_source === "demo_alternative" ||
                draft.qr_source === "manual_entry"
                  ? draft.qr_source
                  : "manual_entry",
            }
          : { method: "manual", manual_reason: draft.manual_reason.trim() },
      location_status: draft.location_status,
      location: draft.location_status === "captured" ? draft.location : null,
      outcome_note: draft.outcome_note.trim() || null,
      completed_commitment_ids: draft.completed_commitment_ids,
      evidence_ids: draft.photos.map((photo) => photo.id),
      otp_challenge_ref:
        isCompleted &&
        draft.otp_challenge_ref &&
        draft.otp_summary_key === currentSummaryKey(draft)
          ? draft.otp_challenge_ref
          : null,
      missing_photo_reason: draft.missing_photo_reason.trim() || null,
      missing_location_reason: draft.missing_location_reason.trim() || null,
      conversation_recording_id: draft.recording_id ?? null,
      ...(isCompleted
        ? {
            blocker: draft.blocker.trim(),
            order_interest: draft.order_interest as OrderInterest,
            collection_discussion: draft.collection_discussion as CollectionDiscussion,
            collection_note: draft.collection_note.trim() || null,
            ...followUpPayload,
          }
        : followUpPayload),
    };
    savingRef.current = true;
    setSaving(true);
    try {
      const response = await api.createWorkflowVisit(payload);
      try {
        window.localStorage.removeItem(storageKey);
      } catch {
        // ignore storage failures
      }
      stopCamera();
      stopEvidenceCamera();
      discardPendingCapture();
      captureSessionRef.current = null;
      setSavedResponse(response);
      setTouched(false);
      setRestoredNotice(false);
      setSaveError(null);
      setStepError(null);
      setPendingCapture(null);
      setEvidenceCameraError(null);
      setPhotoMessage(null);
      setOtpInput("");
      setOtpError(null);
      setDraft(makeInitialDraft(outlet.outlet_code, suggestedDate));
      onSaved();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      // Keep the failed submission and the same client_request_id visible for retry.
      setTouched(true);
      setSaveError(
        error instanceof ApiError
          ? error.detail
          : "Could not reach the API to save this visit. Your draft is still on this device; retry when the connection is available.",
      );
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  function startAnotherVisit() {
    setSavedResponse(null);
    setDraft(makeInitialDraft(outlet.outlet_code, suggestedDate));
    setTouched(false);
    setRestoredNotice(false);
    setStepError(null);
    setSaveError(null);
    setQrError(null);
    setQrMessage(null);
    setCameraMessage(null);
    setQrInput("");
    setEvidenceCameraError(null);
    setPhotoMessage(null);
    setPendingCapture(null);
    setOtpInput("");
    setOtpError(null);
    captureSessionRef.current = null;
  }

  if (savedResponse) {
    const summary = savedResponse.summary;
    return (
      <section className="section" aria-labelledby="workflow-saved-heading" id="visit-workflow">
        <div className="card workflow-summary-card">
          <div className="workflow-summary-head">
            <div>
              <span className="workflow-kicker">Saved visit summary</span>
              <h2 id="workflow-saved-heading">
                Visit saved: {summary.outlet_display_name}{" "}
                <span className="mono muted">{summary.outlet_code}</span>
              </h2>
            </div>
            <Pill tone={savedResponse.idempotent_replay ? "info" : "good"}>
              {savedResponse.idempotent_replay ? "Existing save returned" : "Saved"}
            </Pill>
          </div>
          <p className="workflow-saved-message" role="status">
            {savedResponse.message}
          </p>
          <dl className="workflow-summary-grid">
            <div>
              <dt>Outlet</dt>
              <dd>
                {summary.outlet_display_name} ({summary.outlet_code}) · {summary.outlet_type} ·{" "}
                {summary.town ?? "Unassigned town"} · Owner: {summary.owner_name || "Not recorded"}
              </dd>
            </div>
            <div>
              <dt>Outcome</dt>
              <dd>{summary.outcome_label}</dd>
            </div>
            <div>
              <dt>Shopkeeper acknowledgement</dt>
              <dd>
                {summary.acknowledgement_label}
                {summary.acknowledgement_ref ? ` · ${summary.acknowledgement_ref}` : ""}
                {summary.acknowledgement_note ? ` — ${summary.acknowledgement_note}` : ""}
                <span className="workflow-field-note">
                  {" "}
                  Independent signal only; simulated provider is not a real independent owner acknowledgement.
                </span>
              </dd>
            </div>
            <div>
              <dt>Manager review status</dt>
              <dd>{summary.review_status_label}</dd>
            </div>
            <div>
              <dt>Blocker</dt>
              <dd>{summary.blocker ?? (isCompleted ? "Not recorded" : "Not applicable for this outcome")}</dd>
            </div>
            <div>
              <dt>Order interest</dt>
              <dd>{summary.order_interest_label ?? "Not recorded"}</dd>
            </div>
            <div>
              <dt>Collection discussion</dt>
              <dd>
                {summary.collection_discussion_label ?? "Not recorded"}
                {summary.collection_note ? ` — ${summary.collection_note}` : ""}
                <span className="workflow-field-note"> Not verified payment; no outstanding balance calculated.</span>
              </dd>
            </div>
            <div>
              <dt>Agreed action</dt>
              <dd>{summary.agreed_action ?? "No follow-up agreed"}</dd>
            </div>
            <div>
              <dt>Responsible person</dt>
              <dd>{summary.responsible_person ?? "Not recorded"}</dd>
            </div>
            <div>
              <dt>Follow-up date</dt>
              <dd>
                {summary.follow_up_date ? formatShortDate(summary.follow_up_date) : "No follow-up date"}
                {summary.follow_up ? ` · ${summary.follow_up.commitment_ref} · ${summary.follow_up.due_state}` : ""}
              </dd>
            </div>
            {summary.completed_follow_ups.length > 0 && (
              <div>
                <dt>Resolved follow-ups</dt>
                <dd>{summary.completed_follow_ups.map((item) => item.commitment_ref).join(", ")}</dd>
              </div>
            )}
            {summary.outcome_note && (
              <div className="workflow-summary-wide">
                <dt>Conversation / visit note</dt>
                <dd>{summary.outcome_note}</dd>
              </div>
            )}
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

          {summary.conversation && (
            <ConversationDetailCard
              detail={summary.conversation}
              viewer="bdm"
              heading="Conversation recording & AI context (supporting only)"
            />
          )}

          {summary.photos.length > 0 && (
            <EvidencePhotoCards photos={summary.photos} heading="Attached camera photo evidence" />
          )}
          {summary.photos.length === 0 && (
            <p className="muted small">
              No camera photo was attached to this visit.{" "}
              {summary.missing_photo_reason
                ? `Recorded reason: ${summary.missing_photo_reason}`
                : "The visit can still be recorded; absence is shown separately."}
            </p>
          )}

          <h3 className="workflow-subhead">Captured evidence &amp; limitations</h3>
          <ul className="evidence-list">
            {summary.evidence.map((item, index) => (
              <li key={`${item.signal}-${index}`} className="evidence-item">
                <div className="evidence-head">
                  <strong>{item.label}</strong>
                  <Pill tone={item.signal === "self_reported_record" ? "neutral" : "info"}>
                    {item.status}
                  </Pill>
                </div>
                <p className="small">{item.value}</p>
                <p className="muted small">{item.limitation}</p>
              </li>
            ))}
          </ul>
          <div className="workflow-limitations">
            <strong className="small">What this record does not prove</strong>
            <ul>
              {summary.limitations.map((line, index) => (
                <li key={index}>{line}</li>
              ))}
            </ul>
          </div>
          <div className="button-row">
            <button type="button" className="btn btn-primary" onClick={startAnotherVisit}>
              Start another visit
            </button>
            <Link to="/follow-ups" className="btn btn-secondary">
              View follow-ups
            </Link>
          </div>
          <p className="muted small">
            Saved via selected demo identity {bdm.bdm_code}. Source CSVs were not modified. No offline sync is
            claimed.
          </p>
        </div>
      </section>
    );
  }

  const evidencePreview = evidenceForDraft(draft);
  const summaryKeyNow = currentSummaryKey(draft);
  const otpStale = Boolean(
    draft.otp_challenge_ref && draft.otp_summary_key && draft.otp_summary_key !== summaryKeyNow,
  );
  const otpVerifiedCurrent = Boolean(draft.otp_verified && !otpStale);
  const otpResendSeconds = draft.otp_resend_available_at
    ? Math.max(
        0,
        Math.ceil((new Date(draft.otp_resend_available_at).getTime() - nowTick) / 1000),
      )
    : 0;
  const otpNeedsFreshRequest = Boolean(
    !draft.otp_challenge_ref ||
      otpStale ||
      ["expired", "invalidated", "locked", "contact_unavailable", "not_acknowledged", "already_used"].includes(
        draft.otp_status,
      ),
  );

  return (
    <section className="section" aria-labelledby="workflow-heading" id="visit-workflow">
      <div className="card workflow-card">
        <div className="workflow-head">
          <div>
            <span className="workflow-kicker">Record a visit</span>
            <h2 id="workflow-heading">Your visit</h2>
          </div>
          <Pill tone="accent">7 steps</Pill>
        </div>
        <p className="muted small">Confirm the outlet, add your notes, then review and save. Recording is optional and requires consent.</p>
        <details className="inline-details">
          <summary>Demo limits &amp; draft storage</summary>
          <p className="muted small">
            Self-reported demo workflow on the demo business date {formatShortDate(data.business_date)}. Conversation
            recording is optional, requires explicit consent before the microphone starts, and uses a clearly
            labelled local demo transcription/AI provider. Live camera photos, optional location readings, AI
            outputs and simulated shopkeeper OTP acknowledgement are separate supporting signals only; none proves
            attendance, a sale, a payment or authenticity. Drafts are kept in this browser for refresh recovery
            only; saving requires the local demo API (not full offline support).
          </p>
        </details>

        {restoredNotice && (
          <div className="workflow-restored" role="status">
            <div>
              <strong>Draft restored after refresh.</strong>{" "}
              Your confirmation, notes and follow-up details are still here, not yet saved.
            </div>
            <button type="button" className="btn btn-ghost btn-small" onClick={discardDraft}>
              Discard draft
            </button>
          </div>
        )}

        <ol className="workflow-stepper" aria-label="Visit workflow steps">
          {(
            [
              ["confirm", "1", "Confirm outlet"],
              ["consent", "2", "Obtain consent"],
              ["record", "3", "Record conversation"],
              ["transcribe", "4", "Transcribe"],
              ["insights", "5", "Extract insights"],
              ["review", "6", "Review & edit"],
              ["follow_up", "7", "Follow-up & save"],
            ] as [WorkflowStep, string, string][]
          ).map(([key, number, label]) => (
            <li
              key={key}
              className={`workflow-step ${draft.step === key ? "workflow-step-active" : ""} ${
                [
                  "confirm",
                  "consent",
                  "record",
                  "transcribe",
                  "insights",
                  "review",
                  "follow_up",
                ].indexOf(draft.step) >
                ["confirm", "consent", "record", "transcribe", "insights", "review", "follow_up"].indexOf(
                  key,
                )
                  ? "workflow-step-done"
                  : ""
              }`}
              aria-current={draft.step === key ? "step" : undefined}
            >
              <span className="workflow-step-number">{number}</span>
              <span>{label}</span>
            </li>
          ))}
        </ol>

        {stepError && (
          <p className="form-error" role="alert">
            {stepError}
          </p>
        )}

        <ConversationWorkflow
          draft={draft}
          updateDraft={updateDraft}
          workflow={workflow}
          businessDate={data.business_date}
          goToStep={(step) => {
            setStepError(null);
            updateDraft({ step });
          }}
          setStepError={setStepError}
        />

        {draft.step === "confirm" && (
          <div className="workflow-panel">
            <div className="workflow-identity">
              <span className="basis-label">Confirm this outlet before starting</span>
              <strong>{outlet.display_name || outlet.outlet_name || outlet.outlet_code}</strong>
              <span className="mono small">{outlet.outlet_code}</span>
              <span className="small">
                {outlet.outlet_type} · {outlet.town ?? "Unmatched town"}
              </span>
              <span className="small">Owner: {outlet.owner_name || "Not recorded"}</span>
            </div>

            <fieldset className="form-fieldset">
              <legend>Outlet confirmation method</legend>
              <div className="choice-grid">
                <button
                  type="button"
                  className={`choice-chip ${draft.confirmation_method === "qr" ? "choice-chip-active" : ""}`}
                  aria-pressed={draft.confirmation_method === "qr"}
                  onClick={chooseQrMethod}
                >
                  Use outlet QR label
                </button>
                <button
                  type="button"
                  className={`choice-chip ${draft.confirmation_method === "manual" ? "choice-chip-active" : ""}`}
                  aria-pressed={draft.confirmation_method === "manual"}
                  onClick={confirmManual}
                >
                  Manual confirmation (QR unavailable)
                </button>
              </div>
            </fieldset>

            {draft.confirmation_method === "qr" && (
              <div className="workflow-subcard">
                <div className="workflow-subcard-head">
                  <strong>Outlet QR label</strong>
                  <Link
                    to={`/labels?outlet=${encodeURIComponent(outlet.outlet_code)}`}
                    className="text-link small"
                  >
                    Open printable label
                  </Link>
                </div>
                <p className="muted small">{workflow.qr_label_note}</p>
                {draft.qr_confirmed ? (
                  <div className="qr-matched">
                    <InlineNotice tone="demo">
                      <strong>
                        {draft.qr_source === "camera_scan"
                          ? "Camera QR scan matched this outlet label."
                          : draft.qr_source === "manual_entry"
                            ? "Entered QR label payload matched this outlet."
                            : "Demo QR label payload matched this outlet (no camera image captured)."}
                      </strong>
                      <span className="mono small qr-payload"> {draft.confirmation_qr_payload}</span>
                    </InlineNotice>
                    <p className="muted small">
                      Static label matching is a separate supporting signal only — it is not proof a
                      conversation occurred or that you were physically present.
                    </p>
                    <button
                      type="button"
                      className="btn btn-ghost btn-small"
                      onClick={() =>
                        updateDraft({
                          qr_confirmed: false,
                          confirmation_qr_payload: "",
                          qr_source: "",
                        })
                      }
                    >
                      Clear QR match
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="camera-box">
                      <video
                        ref={videoRef}
                        className={`camera-preview ${cameraActive ? "camera-preview-active" : ""}`}
                        muted
                        playsInline
                        aria-label="Camera preview for QR scanning"
                      />
                      {!cameraActive ? (
                        <button
                          type="button"
                          className="btn btn-secondary btn-small"
                          onClick={() => void startCamera()}
                          disabled={cameraBusy || qrBusy}
                        >
                          {cameraBusy ? "Starting camera…" : "Start camera QR scan"}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-ghost btn-small"
                          onClick={stopCamera}
                        >
                          Stop camera
                        </button>
                      )}
                      <p className="muted small">
                        Camera scanning needs a browser with camera access and BarcodeDetector support
                        (for example Chrome on Android) over HTTPS or localhost. Nothing is recorded until
                        you validate and save. If camera scanning cannot run, use the demo alternative.
                      </p>
                    </div>
                    {cameraMessage && (
                      <p className="form-error" role="alert">
                        {cameraMessage}
                      </p>
                    )}

                    <div className="demo-alt-box">
                      <span className="workflow-tag">Clearly labelled demo alternative</span>
                      <p className="small">
                        Use the selected outlet's stored QR label payload when a camera is unavailable.
                      </p>
                      <div className="button-row">
                        <button
                          type="button"
                          className="btn btn-secondary btn-small"
                          onClick={() => void validateQr(workflow.qr_payload, "demo_alternative")}
                          disabled={qrBusy}
                        >
                          Use this outlet&apos;s demo label
                        </button>
                      </div>
                      <div className="form-row">
                        <label className="form-label" htmlFor="qr-manual-payload">
                          Or paste/type a QR payload
                        </label>
                        <div className="inline-input-row">
                          <input
                            id="qr-manual-payload"
                            className="input mono"
                            type="text"
                            placeholder={workflow.qr_payload}
                            value={qrInput}
                            onChange={(event) => setQrInput(event.target.value)}
                            disabled={qrBusy}
                          />
                          <button
                            type="button"
                            className="btn btn-primary btn-small"
                            onClick={() => void validateQr(qrInput, "manual_entry")}
                            disabled={qrBusy}
                          >
                            Validate payload
                          </button>
                        </div>
                        <span className="muted small">
                          Format: <code>{workflow.qr_payload_format}</code>. Unknown or mismatched labels are
                          rejected.
                        </span>
                      </div>
                    </div>
                    {qrError && (
                      <p className="form-error" role="alert">
                        <AlertIcon width={15} height={15} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                        {qrError}
                      </p>
                    )}
                    {qrMessage && <p className="muted small">{qrMessage}</p>}
                  </>
                )}
              </div>
            )}

            {draft.confirmation_method === "manual" && (
              <div className="workflow-subcard">
                <div className="form-row">
                  <label className="form-label" htmlFor="manual-confirm-reason">
                    Reason for manual confirmation <span className="required">Required</span>
                  </label>
                  <textarea
                    id="manual-confirm-reason"
                    className="input textarea"
                    rows={2}
                    maxLength={300}
                    placeholder="e.g. QR label damaged / camera unavailable; owner known at counter"
                    value={draft.manual_reason}
                    onChange={(event) => updateDraft({ manual_reason: event.target.value })}
                  />
                  <span className="muted small">{workflow.manual_confirmation_note}</span>
                </div>
              </div>
            )}

            <div className="workflow-subcard evidence-capture-card">
              <div className="workflow-subcard-head">
                <strong>Live camera photo evidence (optional)</strong>
                <Pill tone={draft.photos.length > 0 ? "good" : "neutral"}>
                  {draft.photos.length} attached
                </Pill>
              </div>
              <p className="muted small">
                Use the live browser camera for either category below. There is no gallery/file upload and
                no facial or biometric recognition. Each photo gets one geolocation reading during capture
                (if permitted), server receipt timestamps, and duplicate/proximity checks. These are
                supporting signals and review flags only — not proof of attendance or fraud.
              </p>
              <div className="choice-grid" role="group" aria-label="Photo evidence category">
                <button
                  type="button"
                  className={`choice-chip ${photoCategory === "bdm_photo" ? "choice-chip-active" : ""}`}
                  aria-pressed={photoCategory === "bdm_photo"}
                  onClick={() => setPhotoCategory("bdm_photo")}
                  disabled={Boolean(pendingCapture)}
                >
                  BDM photo with visible outlet signage
                </button>
                <button
                  type="button"
                  className={`choice-chip ${photoCategory === "shop_evidence" ? "choice-chip-active" : ""}`}
                  aria-pressed={photoCategory === "shop_evidence"}
                  onClick={() => setPhotoCategory("shop_evidence")}
                  disabled={Boolean(pendingCapture)}
                >
                  Shop evidence (shelves, displays or storefront)
                </button>
              </div>
              <canvas ref={captureCanvasRef} className="hidden-canvas" aria-hidden="true" />

              {pendingCapture ? (
                <div className="capture-preview">
                  <img
                    className="capture-preview-image"
                    src={pendingCapture.dataUrl}
                    alt="Captured photo preview before attaching"
                  />
                  <div className="capture-preview-meta">
                    <p className="small">
                      <strong>Preview — not attached yet.</strong>{" "}
                      {pendingCapture.category === "bdm_photo"
                        ? "BDM photo with visible outlet signage"
                        : "Shop evidence"}
                    </p>
                    <p className="small">
                      Client capture time: {formatTimestamp(pendingCapture.captured_at_client)} · Server
                      receipt time is recorded when you attach the photo.
                    </p>
                    <p className="small">
                      Single location reading during capture:{" "}
                      {pendingCapture.location.status === "captured"
                        ? `${pendingCapture.location.latitude?.toFixed(5)}, ${pendingCapture.location.longitude?.toFixed(5)} (±${pendingCapture.location.accuracy_m?.toFixed(0)} m) at ${formatTimestamp(pendingCapture.location.captured_at ?? "")}`
                        : pendingCapture.location.status.replaceAll("_", " ")}
                      . Location is never required to save.
                    </p>
                    {pendingCapture.upload_error && (
                      <p className="form-error" role="alert">
                        {pendingCapture.upload_error}
                      </p>
                    )}
                    <div className="button-row">
                      <button
                        type="button"
                        className="btn btn-primary btn-small"
                        onClick={() => void attachPendingPhoto()}
                        disabled={pendingCapture.uploading}
                      >
                        {pendingCapture.uploading
                          ? "Uploading photo…"
                          : pendingCapture.upload_error
                            ? "Retry attach photo"
                            : "Attach this photo"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-small"
                        onClick={retakeLivePhoto}
                        disabled={pendingCapture.uploading}
                      >
                        Retake
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        onClick={discardPendingCapture}
                        disabled={pendingCapture.uploading}
                      >
                        Discard photo
                      </button>
                    </div>
                    <p className="muted small">
                      Retake discards this preview and restarts the live camera. The single location reading
                      was taken only for this captured frame; nothing tracks location continuously.
                    </p>
                  </div>
                </div>
              ) : (
                <div className="camera-box">
                  <video
                    ref={evidenceVideoRef}
                    className={`camera-preview ${evidenceCameraActive ? "camera-preview-active" : ""}`}
                    muted
                    playsInline
                    aria-label="Live camera preview for photo evidence"
                  />
                  <div className="camera-facing-row">
                    <span className="muted small">Camera (front/rear where supported):</span>
                    <div className="chip-row">
                      <button
                        type="button"
                        className={`choice-chip choice-chip-small ${facingMode === "environment" ? "choice-chip-active" : ""}`}
                        aria-pressed={facingMode === "environment"}
                        onClick={() => switchFacingMode("environment")}
                        disabled={evidenceCameraBusy}
                      >
                        Rear camera
                      </button>
                      <button
                        type="button"
                        className={`choice-chip choice-chip-small ${facingMode === "user" ? "choice-chip-active" : ""}`}
                        aria-pressed={facingMode === "user"}
                        onClick={() => switchFacingMode("user")}
                        disabled={evidenceCameraBusy}
                      >
                        Front camera
                      </button>
                    </div>
                  </div>
                  {!evidenceCameraActive ? (
                    <button
                      type="button"
                      className="btn btn-secondary btn-small"
                      onClick={() => void startEvidenceCamera()}
                      disabled={evidenceCameraBusy}
                    >
                      {evidenceCameraBusy ? "Starting camera…" : "Start live camera"}
                    </button>
                  ) : (
                    <div className="button-row">
                      <button
                        type="button"
                        className="btn btn-primary btn-small"
                        onClick={() => void captureLivePhoto()}
                        disabled={evidenceCameraBusy}
                      >
                        {evidenceCameraBusy ? "Capturing…" : "Capture photo"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        onClick={stopEvidenceCamera}
                        disabled={evidenceCameraBusy}
                      >
                        Stop camera
                      </button>
                    </div>
                  )}
                  <p className="muted small">
                    Live camera requires browser camera permission over HTTPS or localhost. Capturing
                    reads one optional location fix for that frame only. If the camera is unavailable or
                    denied, continue without a photo and record a reason below.
                  </p>
                </div>
              )}
              {evidenceCameraError && (
                <p className="form-error" role="alert">
                  {evidenceCameraError}
                </p>
              )}
              {photoMessage && <p className="muted small" role="status">{photoMessage}</p>}

              {draft.photos.length > 0 && (
                <EvidencePhotoCards photos={draft.photos} heading="Attached camera photo evidence" />
              )}

              <div className="form-row">
                <label className="form-label" htmlFor="workflow-missing-photo-reason">
                  If no photo is attached, reason photo evidence is missing{" "}
                  <span className="muted">(optional)</span>
                </label>
                <textarea
                  id="workflow-missing-photo-reason"
                  className="input textarea"
                  rows={2}
                  maxLength={300}
                  placeholder="e.g. Camera permission denied; shop closed; device camera unavailable"
                  value={draft.missing_photo_reason}
                  onChange={(event) => updateDraft({ missing_photo_reason: event.target.value })}
                />
                <span className="muted small">
                  Visits can be recorded without a photo. The absence and reason are stored separately and
                  are not proof that no visit happened.
                </span>
              </div>
            </div>

            <div className="workflow-subcard">
              <div className="workflow-subcard-head">
                <strong>Visit-level browser location fallback (optional)</strong>
                <Pill tone="neutral">Single reading · no tracking</Pill>
              </div>
              <p className="muted small">
                Each live photo already takes one location reading during capture. You may also capture
                one optional visit-level reading for a visit without photos (for example a closed shop).
                If permission is denied or coordinates are unavailable, the visit can continue. Location
                is a separate supporting signal, never proof of a conversation or visit. No continuous
                tracking is used.
              </p>
              <div className="button-row">
                <button
                  type="button"
                  className="btn btn-secondary btn-small"
                  onClick={captureLocation}
                  disabled={draft.location_status === "captured"}
                >
                  {draft.location_status === "captured"
                    ? "Location captured"
                    : "Capture browser location (optional)"}
                </button>
                {draft.location_status !== "not_requested" && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    onClick={() => updateDraft({ location_status: "not_requested", location: null })}
                  >
                    Clear location
                  </button>
                )}
              </div>
              <div className="form-row">
                <label className="form-label" htmlFor="workflow-missing-location-reason">
                  If location is missing or unavailable, reason{" "}
                  <span className="muted">(optional)</span>
                </label>
                <textarea
                  id="workflow-missing-location-reason"
                  className="input textarea"
                  rows={2}
                  maxLength={300}
                  placeholder="e.g. Location permission denied; GPS unavailable indoors"
                  value={draft.missing_location_reason}
                  onChange={(event) => updateDraft({ missing_location_reason: event.target.value })}
                />
              </div>
            </div>

            <div className="evidence-preview">
              <strong className="small">Evidence signals recorded so far</strong>
              {evidencePreview.map((item, index) => (
                <div key={index} className={`evidence-preview-row evidence-${item.tone}`}>
                  <strong className="small">{item.label}</strong>
                  <span className="muted small">{item.detail}</span>
                </div>
              ))}
            </div>

            <div className="button-row">
              <button type="button" className="btn btn-primary" onClick={goToConsent}>
                Next: obtain consent
              </button>
            </div>
          </div>
        )}

        {draft.step === "review" && (
          <div className="workflow-panel">
            <div className="workflow-identity workflow-identity-compact">
              <span className="basis-label">Outlet</span>
              <strong>
                {outlet.display_name} <span className="mono small">{outlet.outlet_code}</span>
              </strong>
              <span className="small">
                {outlet.outlet_type} · {outlet.town ?? "Unmatched town"} · Owner:{" "}
                {outlet.owner_name || "Not recorded"}
              </span>
              <span className="small">
                Confirmed by{" "}
                {draft.confirmation_method === "qr" ? "matched outlet QR label" : "manual reason"}:{" "}
                {draft.confirmation_method === "qr"
                  ? draft.confirmation_qr_payload
                  : draft.manual_reason.trim()}
              </span>
            </div>

            <fieldset className="form-fieldset">
              <legend>Visit outcome</legend>
              <div className="outcome-grid">
                {workflow.outcomes.map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    className={`outcome-card ${draft.outcome === option.value ? "outcome-card-active" : ""}`}
                    aria-pressed={draft.outcome === option.value}
                    onClick={() => selectOutcome(option.value)}
                  >
                    <strong>{option.label}</strong>
                    <span className="muted small">{option.description}</span>
                  </button>
                ))}
              </div>
            </fieldset>

            {draft.outcome && !isCompleted && (
              <InlineNotice tone="info">
                No conversation answers are required for “{selectedOutcome?.label ?? draft.outcome}”.
                You can still add an optional note and optional follow-up.
              </InlineNotice>
            )}

            {isCompleted && (
              <>
                <div className="template-box">
                  <div className="workflow-subcard-head">
                    <strong>{workflow.conversation_template_name}</strong>
                    <Pill tone="warn">Proposed template</Pill>
                  </div>
                  <p className="muted small">{workflow.conversation_template_notice}</p>
                  <ol className="prompt-list">
                    {workflow.prompts.map((prompt) => (
                      <li key={prompt.id} className="prompt-card">
                        <div className="prompt-head">
                          <strong>{prompt.label}</strong>
                          <span className="muted small">{prompt.kind.replaceAll("_", " ")}</span>
                        </div>
                        <p className="small">{prompt.text}</p>
                        <p className="muted small">Basis: {prompt.basis}</p>
                      </li>
                    ))}
                  </ol>
                </div>

                <div className="form-row">
                  <label className="form-label" htmlFor="workflow-note">
                    Conversation note <span className="required">Required</span>
                  </label>
                  <textarea
                    id="workflow-note"
                    className="input textarea"
                    rows={3}
                    maxLength={1000}
                    placeholder="What was discussed? Capture facts only; do not invent order or payment confirmation."
                    value={draft.outcome_note}
                    onChange={(event) => updateDraft({ outcome_note: event.target.value })}
                  />
                  <span className="muted small">{draft.outcome_note.length}/1000</span>
                </div>

                <div className="form-row">
                  <label className="form-label" htmlFor="workflow-blocker">
                    Main blocker <span className="required">Required</span>
                  </label>
                  <input
                    id="workflow-blocker"
                    className="input"
                    type="text"
                    maxLength={300}
                    placeholder="e.g. Low display stock, pricing objection, waiting for festival demand"
                    value={draft.blocker}
                    onChange={(event) => updateDraft({ blocker: event.target.value })}
                  />
                </div>

                <div className="form-grid-two">
                  <div className="form-row">
                    <label className="form-label" htmlFor="workflow-order-interest">
                      Order interest <span className="required">Required</span>
                    </label>
                    <select
                      id="workflow-order-interest"
                      className="input"
                      value={draft.order_interest}
                      onChange={(event) =>
                        updateDraft({ order_interest: event.target.value as OrderInterest | "" })
                      }
                    >
                      <option value="">Select order interest…</option>
                      {workflow.order_interest_options.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <span className="muted small">
                      Order interest only — not a fulfilled order or confirmed sale.
                    </span>
                  </div>
                  <div className="form-row">
                    <label className="form-label" htmlFor="workflow-collection">
                      Collection discussion <span className="required">Required</span>
                    </label>
                    <select
                      id="workflow-collection"
                      className="input"
                      value={draft.collection_discussion}
                      onChange={(event) =>
                        updateDraft({
                          collection_discussion: event.target.value as CollectionDiscussion | "",
                        })
                      }
                    >
                      <option value="">Select collection discussion…</option>
                      {workflow.collection_discussion_options.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <span className="muted small">
                      Collection discussion only — not verified payment. No outstanding amount is generated.
                    </span>
                  </div>
                </div>

                <div className="form-row">
                  <label className="form-label" htmlFor="workflow-collection-note">
                    Collection note <span className="muted">(optional)</span>
                  </label>
                  <textarea
                    id="workflow-collection-note"
                    className="input textarea"
                    rows={2}
                    maxLength={500}
                    placeholder="What was said about collection? Do not record it as a verified payment or balance."
                    value={draft.collection_note}
                    onChange={(event) => updateDraft({ collection_note: event.target.value })}
                  />
                </div>
              </>
            )}

            {draft.outcome && !isCompleted && (
              <div className="form-row">
                <label className="form-label" htmlFor="workflow-unsuccessful-note">
                  Optional note <span className="muted">(not required)</span>
                </label>
                <textarea
                  id="workflow-unsuccessful-note"
                  className="input textarea"
                  rows={2}
                  maxLength={1000}
                  placeholder="e.g. Shutter down; will retry next week"
                  value={draft.outcome_note}
                  onChange={(event) => updateDraft({ outcome_note: event.target.value })}
                />
              </div>
            )}

            <div className="button-row">
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setStepError(null);
                  updateDraft({
                    step:
                      draft.conversation_mode === "manual" || !draft.recording_id
                        ? "consent"
                        : "insights",
                  });
                }}
              >
                Back
              </button>
              <button type="button" className="btn btn-primary" onClick={goToFollowUp}>
                Next: follow-up &amp; save
              </button>
            </div>
          </div>
        )}

        {draft.step === "follow_up" && (
          <div className="workflow-panel">
            <div className="workflow-identity workflow-identity-compact">
              <span className="basis-label">Review before saving</span>
              <strong>
                {outlet.display_name} <span className="mono small">{outlet.outlet_code}</span>
              </strong>
              <span className="small">
                {selectedOutcome?.label ?? draft.outcome} · demo business date{" "}
                {formatShortDate(data.business_date)} · {outlet.outlet_type}
              </span>
            </div>

            {isCompleted ? (
              <p className="muted small">
                Agree one concrete action, the responsible person and a follow-up date. Saving creates an
                open follow-up commitment in the demo database.
              </p>
            ) : (
              <InlineNotice tone="info">
                Follow-up fields are optional for “{selectedOutcome?.label ?? draft.outcome}”. If you fill any
                of them, provide action, responsible person and date together.
              </InlineNotice>
            )}

            <div className="form-row">
              <label className="form-label" htmlFor="workflow-action">
                Agreed action {isCompleted && <span className="required">Required</span>}
              </label>
              <input
                id="workflow-action"
                className="input"
                type="text"
                maxLength={300}
                placeholder="e.g. Share demo unit and price list on WhatsApp"
                value={draft.agreed_action}
                onChange={(event) => updateDraft({ agreed_action: event.target.value })}
                disabled={saving}
              />
            </div>
            <div className="form-grid-two">
              <div className="form-row">
                <label className="form-label" htmlFor="workflow-owner">
                  Responsible person {isCompleted && <span className="required">Required</span>}
                </label>
                <input
                  id="workflow-owner"
                  className="input"
                  type="text"
                  maxLength={120}
                  placeholder="e.g. BDM008 or Owner name"
                  value={draft.responsible_person}
                  onChange={(event) => updateDraft({ responsible_person: event.target.value })}
                  disabled={saving}
                />
              </div>
              <div className="form-row">
                <label className="form-label" htmlFor="workflow-follow-up-date">
                  Follow-up date {isCompleted && <span className="required">Required</span>}
                </label>
                <input
                  id="workflow-follow-up-date"
                  className="input"
                  type="date"
                  min={data.business_date}
                  value={draft.follow_up_date}
                  onChange={(event) => updateDraft({ follow_up_date: event.target.value })}
                  disabled={saving}
                />
                <span className="muted small">
                  Demo business date is {formatShortDate(data.business_date)}.
                </span>
              </div>
            </div>

            {openCommitments.length > 0 && (
              <fieldset className="form-fieldset">
                <legend>
                  Resolve open follow-ups during this visit <span className="muted">(optional)</span>
                </legend>
                <div className="resolve-list">
                  {openCommitments.map((item) => {
                    const checked = draft.completed_commitment_ids.includes(item.id);
                    return (
                      <label key={item.id} className="resolve-item">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={saving}
                          onChange={() =>
                            updateDraft({
                              completed_commitment_ids: checked
                                ? draft.completed_commitment_ids.filter((id) => id !== item.id)
                                : [...draft.completed_commitment_ids, item.id],
                            })
                          }
                        />
                        <span>
                          <strong>{item.description}</strong>
                          <span className="muted small">
                            {" "}
                            · {item.commitment_ref} · due {formatShortDate(item.due_date)}
                          </span>
                        </span>
                      </label>
                    );
                  })}
                </div>
              </fieldset>
            )}

            {isCompleted ? (
              <div className="workflow-subcard otp-card">
                <div className="workflow-subcard-head">
                  <strong>Shopkeeper OTP acknowledgement (independent signal)</strong>
                  <Pill
                    tone={
                      otpVerifiedCurrent
                        ? "good"
                        : draft.otp_status === "pending"
                          ? "warn"
                          : "neutral"
                    }
                  >
                    {otpStale
                      ? "Summary changed — new OTP required"
                      : otpVerifiedCurrent
                        ? "Simulated owner acknowledged"
                        : draft.otp_label || "Not requested"}
                  </Pill>
                </div>
                <p className="muted small">
                  Optional acknowledgement after the conversation is recorded. It is tracked separately from
                  conversation completion and evidence. This demo uses a local simulated OTP provider only:
                  no real SMS/WhatsApp is sent and this is not a real independent owner acknowledgement.
                  An OTP acknowledgement does not prove attendance or that a conversation occurred.
                </p>
                <p className="muted small">
                  <strong>Provider:</strong> local simulated provider — no real phone number contacted.
                </p>

                {otpStale && (
                  <InlineNotice tone="warn">
                    <strong>Conversation summary changed after OTP preparation.</strong> The previous
                    acknowledgement is no longer valid. Request a new OTP for the updated summary; you can
                    still save the visit without acknowledgement.
                  </InlineNotice>
                )}

                {draft.otp_challenge_ref && (
                  <div className="otp-status-box">
                    <p className="small">
                      <strong>Status:</strong> {otpStale ? "Invalidated by summary change" : draft.otp_label}{" "}
                      {draft.otp_challenge_ref ? <span className="mono">· {draft.otp_challenge_ref}</span> : null}
                    </p>
                    {draft.otp_message && <p className="small">{draft.otp_message}</p>}
                    <p className="small">
                      {draft.otp_contact_masked
                        ? `Registered contact (masked): ${draft.otp_contact_masked}`
                        : `Registered contact status: ${draft.otp_contact_status.replaceAll("_", " ") || "unknown"}`}
                      {draft.otp_expires_at ? ` · OTP expires ${formatTimestamp(draft.otp_expires_at)}` : ""}
                      {draft.otp_attempts_remaining !== null && draft.otp_status === "pending"
                        ? ` · ${draft.otp_attempts_remaining} attempt(s) remaining`
                        : ""}
                    </p>
                    {otpVerifiedCurrent && (
                      <p className="small" role="status">
                        <strong>Simulated owner acknowledgement recorded for this exact summary.</strong> This
                        is not a real independent owner acknowledgement and does not prove attendance.
                      </p>
                    )}
                  </div>
                )}

                {otpNeedsFreshRequest && !otpBusy && (
                  <p className="muted small">
                    Ask the shopkeeper (or the separate simulated shopkeeper screen) to read the 4-digit code
                    delivered for this visit summary.
                  </p>
                )}

                <div className="button-row">
                  {otpNeedsFreshRequest ? (
                    <button
                      type="button"
                      className="btn btn-secondary btn-small"
                      onClick={() => void requestOtp(false)}
                      disabled={otpBusy}
                    >
                      {otpBusy
                        ? "Requesting OTP…"
                        : otpStale
                          ? "Request new OTP for updated summary (simulated)"
                          : draft.otp_challenge_ref
                            ? "Request new OTP (simulated)"
                            : "Request shopkeeper OTP (simulated)"}
                    </button>
                  ) : (
                    !otpVerifiedCurrent &&
                    !otpStale && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        onClick={() => void requestOtp(true)}
                        disabled={otpBusy || otpResendSeconds > 0}
                      >
                        {otpBusy
                          ? "Requesting…"
                          : otpResendSeconds > 0
                            ? `Resend OTP in ${otpResendSeconds}s`
                            : "Resend OTP (invalidates previous)"}
                      </button>
                    )
                  )}
                  <a
                    href="/simulated-shopkeeper"
                    target="_blank"
                    rel="noreferrer"
                    className="btn btn-secondary btn-small"
                  >
                    Open separate simulated shopkeeper screen ↗
                  </a>
                </div>

                {draft.otp_challenge_ref &&
                  !otpStale &&
                  !otpVerifiedCurrent &&
                  draft.otp_status === "pending" && (
                    <div className="otp-entry-row">
                      <div className="form-row">
                        <label className="form-label" htmlFor="workflow-otp-code">
                          Enter 4-digit code from simulated shopkeeper screen
                        </label>
                        <input
                          id="workflow-otp-code"
                          className="input otp-input"
                          type="text"
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          pattern="[0-9]{4}"
                          maxLength={4}
                          placeholder="••••"
                          value={otpInput}
                          onChange={(event) =>
                            setOtpInput(event.target.value.replace(/\D/g, "").slice(0, 4))
                          }
                          disabled={otpBusy}
                        />
                        <span className="muted small">
                          The code is never returned to this BDM interface. It expires after 5 minutes,
                          is single-use, and the previous code is invalidated on resend or summary change.
                        </span>
                      </div>
                      <button
                        type="button"
                        className="btn btn-primary btn-small"
                        onClick={() => void verifyOtpCode()}
                        disabled={otpBusy || !/^\d{4}$/.test(otpInput)}
                      >
                        {otpBusy ? "Verifying…" : "Verify OTP"}
                      </button>
                    </div>
                  )}

                {otpError && (
                  <p className="form-error" role="alert">
                    {otpError}
                  </p>
                )}
                <p className="muted small">
                  Saving is never blocked by OTP: pending, expired, unavailable contact or unverified
                  acknowledgement is stored as its own status. Unsuccessful visits do not request an OTP.
                </p>
              </div>
            ) : (
              <InlineNotice tone="info">
                No conversation answers or shopkeeper OTP acknowledgement are requested for this outcome.
                You can save the visit with optional notes, follow-up and missing-evidence reasons.
              </InlineNotice>
            )}

            <div className="evidence-preview">
              <strong className="small">Evidence to attach (not proof of a conversation)</strong>
              {evidencePreview.map((item, index) => (
                <div key={index} className={`evidence-preview-row evidence-${item.tone}`}>
                  <strong className="small">{item.label}</strong>
                  <span className="muted small">{item.detail}</span>
                </div>
              ))}
            </div>

            {saveError && (
              <div className="form-error workflow-save-error" role="alert">
                <strong>Visit not saved.</strong> {saveError}
                <div className="button-row">
                  <button
                    type="button"
                    className="btn btn-primary btn-small"
                    onClick={() => void saveVisit()}
                    disabled={saving}
                  >
                    {saving ? "Retrying…" : "Retry save"}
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
                  updateDraft({ step: "review" });
                }}
                disabled={saving}
              >
                Back
              </button>
              <button
                type="submit"
                className="btn btn-primary"
                onClick={(event) => {
                  event.preventDefault();
                  void saveVisit();
                }}
                disabled={saving}
              >
                {saving ? "Saving…" : isCompleted ? "Save visit & create follow-up" : "Save visit outcome"}
              </button>
            </div>
            <p className="muted small">
              <ShieldIcon width={14} height={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              Saved with a stable retry key to prevent duplicate visits from double-taps or repeated
              submissions. Cleared from this browser only after the server confirms the save.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
