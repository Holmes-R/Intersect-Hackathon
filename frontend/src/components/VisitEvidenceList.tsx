import type { EvidenceSignal } from "../types";
import { Pill } from "./States";

export function VisitEvidenceList({
  evidence,
  limitations,
  heading = "Captured evidence & limitations",
}: {
  evidence: EvidenceSignal[];
  limitations?: string[];
  heading?: string;
}) {
  return (
    <>
      <h3 className="workflow-subhead">{heading}</h3>
      <ul className="evidence-list">
        {evidence.map((item, index) => (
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
      {limitations && limitations.length > 0 && (
        <div className="workflow-limitations">
          <strong className="small">What this record does not prove</strong>
          <ul>
            {limitations.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
