import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import QRCode from "qrcode";
import { api, ApiError } from "../api";
import type { BdmSummary, MyDayResponse } from "../types";
import { formatShortDate, formatMonth } from "../utils";
import { AlertIcon, BackIcon, ShieldIcon } from "../components/Icons";
import { EmptyState, ErrorBlock, LoadingBlock, Pill, SectionHeading } from "../components/States";

export function LabelsPage({ bdm }: { bdm: BdmSummary }) {
  const [searchParams] = useSearchParams();
  const requestedOutlet = searchParams.get("outlet")?.trim() ?? "";
  const [data, setData] = useState<MyDayResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [qrImages, setQrImages] = useState<Record<string, string>>({});

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .myDay(controller.signal)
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
  }, [bdm.bdm_code, reloadKey]);

  const outlets = useMemo(() => {
    if (!data) return [];
    const all = data.available_outlets;
    if (requestedOutlet) return all.filter((item) => item.outlet_code === requestedOutlet);
    return all;
  }, [data, requestedOutlet]);

  useEffect(() => {
    if (!data || outlets.length === 0) return;
    let cancelled = false;
    async function generate() {
      const next: Record<string, string> = {};
      for (const item of outlets) {
        try {
          next[item.outlet_code] = await QRCode.toDataURL(`VC1|OUTLET|${item.outlet_code}`, {
            errorCorrectionLevel: "M",
            margin: 2,
            width: 240,
          });
        } catch {
          next[item.outlet_code] = "";
        }
      }
      if (!cancelled) setQrImages(next);
    }
    void generate();
    return () => {
      cancelled = true;
    };
  }, [data, outlets]);

  if (loading && !data) {
    return (
      <div className="page">
        <Link to="/today" className="back-link">
          <BackIcon width={18} height={18} /> My Day
        </Link>
        <LoadingBlock label="Loading demo outlet labels…" />
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="page">
        <Link to="/today" className="back-link">
          <BackIcon width={18} height={18} /> My Day
        </Link>
        <ErrorBlock
          title="Could not load outlet labels"
          error={error}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      </div>
    );
  }
  if (!data) return null;

  const backToOutlet = requestedOutlet ? `/outlets/${encodeURIComponent(requestedOutlet)}` : "/today";

  return (
    <div className="page labels-page">
      <Link to={backToOutlet} className="back-link no-print">
        <BackIcon width={18} height={18} /> {requestedOutlet ? `Back to ${requestedOutlet}` : "My Day"}
      </Link>
      <section className="section">
        <SectionHeading
          title="Printable demo outlet labels"
          count={outlets.length}
          action={
            <button
              type="button"
              className="btn btn-primary btn-small no-print"
              onClick={() => window.print()}
            >
              Print labels
            </button>
          }
        />
        <div className="card no-print">
          <p className="small">
            Local, outlet-specific demo QR labels for <strong>{bdm.name}</strong> (
            {bdm.bdm_code} · {bdm.territory ?? bdm.territory_raw}). Payload format:{" "}
            <code>VC1|OUTLET|&lt;outlet_code&gt;</code>. QR images are generated in your browser; no external
            QR service or CDN is called.
          </p>
          <p className="muted small labels-note">
            Demo business date {formatShortDate(data.business_date)} · latest reporting month{" "}
            {formatMonth(data.latest_reporting_month)}. A matching label only confirms which outlet label was
            scanned; it is not proof of a visit or conversation.
          </p>
          {!requestedOutlet && (
            <p className="muted small">
              Showing all accessible outlets for this demo BDM. Open a specific outlet and choose “Open
              printable label” to print only that outlet.
            </p>
          )}
        </div>

        {outlets.length === 0 ? (
          <EmptyState title="Outlet not available in this demo scope">
            {requestedOutlet
              ? `No accessible outlet with code ${requestedOutlet} for ${bdm.name}.`
              : "No accessible outlets for this demo BDM."}
            {error ? (
              <span>
                {" "}
                <AlertIcon width={15} height={15} style={{ verticalAlign: "-2px" }} />{" "}
                {error instanceof ApiError ? error.detail : "Could not refresh."}
              </span>
            ) : null}
          </EmptyState>
        ) : (
          <div className="label-grid">
            {outlets.map((outlet) => (
              <article className="label-card" key={outlet.outlet_code}>
                <div className="label-card-head">
                  <span className="workflow-tag">DEMO · not proof of visit</span>
                  <Pill tone="neutral">{outlet.outlet_type}</Pill>
                </div>
                <h2>{outlet.display_name}</h2>
                <p className="mono label-code">{outlet.outlet_code}</p>
                <div className="label-qr">
                  {qrImages[outlet.outlet_code] ? (
                    <img
                      src={qrImages[outlet.outlet_code]}
                      alt={`QR label for ${outlet.display_name} (${outlet.outlet_code})`}
                      width={240}
                      height={240}
                    />
                  ) : (
                    <span className="muted small">Generating QR…</span>
                  )}
                </div>
                <p className="label-payload mono">VC1|OUTLET|{outlet.outlet_code}</p>
                <dl className="label-meta">
                  <div>
                    <dt>Town</dt>
                    <dd>{outlet.town ?? "Unmatched town"}</dd>
                  </div>
                  <div>
                    <dt>Owner</dt>
                    <dd>{outlet.owner_name || "Not recorded"}</dd>
                  </div>
                  <div>
                    <dt>BDM</dt>
                    <dd>
                      {bdm.name} ({bdm.bdm_code})
                    </dd>
                  </div>
                </dl>
                <p className="label-note">Static outlet label · not verified attendance</p>
              </article>
            ))}
          </div>
        )}
        <p className="muted small footer-note no-print">
          <ShieldIcon width={14} height={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
          Print or display this page as a demo label sheet. Camera scanning needs a browser with camera access
          and BarcodeDetector support; otherwise use the clearly labelled demo alternative in the workflow.
        </p>
      </section>
    </div>
  );
}
