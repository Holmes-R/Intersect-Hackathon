import { useEffect, useState } from "react";
import { api } from "../api";
import type { VisitEvidenceItem } from "../types";
import { formatTimestamp } from "../utils";
import { Pill } from "./States";

export function EvidenceImage({
  endpoint,
  manager = false,
  alt,
}: {
  endpoint: string;
  manager?: boolean;
  alt: string;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | null = null;
    setLoading(true);
    setError(null);
    setSrc(null);
    api
      .evidenceImage(endpoint, { manager, signal: controller.signal })
      .then((blob) => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
        setLoading(false);
      })
      .catch((err) => {
        if ((err as { name?: string }).name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Image could not be loaded.");
        setLoading(false);
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [endpoint, manager]);

  if (loading) {
    return <div className="evidence-image-placeholder">Loading authorised image…</div>;
  }
  if (error || !src) {
    return (
      <div className="evidence-image-placeholder evidence-image-error" role="note">
        {error ?? "Image unavailable."}
      </div>
    );
  }
  return <img className="evidence-image" src={src} alt={alt} loading="lazy" />;
}

function locationSummary(photo: VisitEvidenceItem): string {
  if (photo.location_status === "captured") {
    const accuracy = photo.accuracy_m !== null ? `±${photo.accuracy_m.toFixed(0)} m` : "accuracy not reported";
    return `${photo.latitude?.toFixed(5)}, ${photo.longitude?.toFixed(5)} (${accuracy}) at ${formatTimestamp(photo.location_captured_at)}`;
  }
  return `Location ${photo.location_status.replaceAll("_", " ")} — ${photo.proximity_note}`;
}

function duplicateLabel(photo: VisitEvidenceItem): string | null {
  if (photo.duplicate_status === "exact_duplicate") {
    return `Exact duplicate of ${photo.duplicate_of_evidence_ref ?? "earlier evidence"} — review flag, not proof of fraud`;
  }
  if (photo.duplicate_status === "similar_image") {
    const hamming = photo.duplicate_similarity_hamming;
    return `Similar to ${photo.duplicate_of_evidence_ref ?? "earlier evidence"}${
      hamming !== null ? ` (dHash distance ${hamming})` : ""
    } — review flag, not proof of fraud`;
  }
  return null;
}

export function EvidencePhotoCards({
  photos,
  manager = false,
  heading = "Camera photo evidence",
}: {
  photos: VisitEvidenceItem[];
  manager?: boolean;
  heading?: string;
}) {
  if (photos.length === 0) return null;
  return (
    <div className="evidence-photos-block">
      <h4 className="workflow-subhead">{heading}</h4>
      <div className="evidence-photo-grid">
        {photos.map((photo) => {
          const dup = duplicateLabel(photo);
          return (
            <article className="evidence-photo-card" key={photo.id}>
              <EvidenceImage
                endpoint={photo.image_endpoint}
                manager={manager}
                alt={`${photo.category_label} for ${photo.outlet_code}`}
              />
              <div className="evidence-photo-meta">
                <div className="evidence-head">
                  <strong>{photo.category_label}</strong>
                  <Pill tone={photo.review_flag ? "bad" : "info"}>{photo.evidence_ref}</Pill>
                </div>
                <p className="small">
                  <strong>Photo type:</strong> {photo.category === "bdm_photo" ? "BDM photo with visible outlet signage" : "Shop evidence"} ·{" "}
                  {photo.outlet_code} · BDM {photo.bdm_code}
                </p>
                <p className="small">
                  <strong>Client capture time:</strong> {formatTimestamp(photo.captured_at_client)} ·{" "}
                  <strong>Server receipt time:</strong> {formatTimestamp(photo.received_at_server)}
                </p>
                <p className="small">
                  <strong>Location:</strong> {locationSummary(photo)}
                </p>
                <p className="small">
                  <strong>Approximate outlet proximity:</strong>{" "}
                  {photo.distance_m !== null
                    ? `${photo.distance_m.toFixed(1)} m from stored outlet coordinates (threshold ${photo.proximity_threshold_m} m)`
                    : "not calculable"}{" "}
                  — {photo.proximity_note}
                </p>
                <p className="small">
                  <strong>Duplicate check:</strong>{" "}
                  {photo.duplicate_status === "none"
                    ? "no exact or dHash-similar match found in stored evidence"
                    : photo.duplicate_status.replaceAll("_", " ")}
                </p>
                {dup && (
                  <p className="form-error small" role="note">
                    {dup}
                    {photo.duplicate_matches.length > 0 &&
                      ` Matches: ${photo.duplicate_matches
                        .slice(0, 3)
                        .map((match) => `${match.evidence_ref} (${match.relation}, ${match.outlet_code}, ${match.bdm_code})`)
                        .join("; ")}`}
                  </p>
                )}
                <p className="muted small mono">
                  SHA-256 {photo.sha256.slice(0, 16)}… · {photo.width ?? "?"}×{photo.height ?? "?"} ·{" "}
                  {photo.size_bytes.toLocaleString()} bytes
                </p>
                <p className="muted small">{photo.limitation}</p>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
