import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { SimulatedInboxResponse } from "../types";
import { formatTimestamp } from "../utils";
import { ErrorBlock, InlineNotice, LoadingBlock, Pill, SectionHeading } from "../components/States";

export function SimulatedShopkeeperPage() {
  const [data, setData] = useState<SimulatedInboxResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setError(null);
    try {
      const response = await api.simulatedInbox(signal);
      setData(response);
    } catch (err) {
      if ((err as { name?: string }).name === "AbortError") return;
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const timer = window.setInterval(() => void load(), 5000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load]);

  return (
    <div className="page page-shopkeeper">
      <InlineNotice tone="warn">
        <strong>SIMULATED shopkeeper device — local hackathon demo only.</strong> This is a separate
        simulated interface, not the BDM app and not a real phone. No real SMS or WhatsApp message is
        sent and no real owner phone number is contacted. OTPs shown here are simulated deliveries; an
        acknowledgement through this screen is labelled “Simulated owner acknowledgement”, not a real
        independent owner acknowledgement. Never use this screen with real shopkeeper data.
      </InlineNotice>

      <section className="hero-card hero-compact">
        <span className="eyebrow">Separate simulated device · local demo</span>
        <h1>Simulated shopkeeper messages</h1>
        <p>
          This tab represents the shopkeeper&apos;s phone for demo purposes only. When the BDM requests an
          owner OTP acknowledgement in the guided workflow, the local simulated provider posts a message
          here with the visit summary and a 4-digit demo code. Read the code and enter it in the BDM
          screen to complete the simulated acknowledgement.
        </p>
        <div className="button-row">
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => void load()}
            disabled={loading}
          >
            {loading ? "Refreshing…" : "Refresh simulated inbox"}
          </button>
          <Link to="/today" className="btn btn-ghost btn-small">
            Back to BDM app
          </Link>
        </div>
      </section>

      <p className="muted small">
        {data?.notice ?? "Loading simulated delivery notice…"} Auto-refreshes every 5 seconds.
      </p>

      {error ? <ErrorBlock error={error} onRetry={() => void load()} /> : null}
      {!error && loading && !data && <LoadingBlock label="Loading simulated deliveries…" />}

      {data && (
        <>
          <SectionHeading title="Simulated deliveries" count={data.deliveries.length} />
          {data.deliveries.length === 0 ? (
            <div className="card empty-note">
              No simulated OTP messages yet. Ask the BDM to request a shopkeeper OTP for a completed
              conversation; the simulated message will appear here.
            </div>
          ) : (
            <div className="card-list">
              {data.deliveries.map((delivery) => (
                <article className="card shopkeeper-card" key={delivery.id}>
                  <div className="followup-head">
                    <div>
                      <span className="mono small muted">{delivery.challenge_ref}</span>
                      <h3>{delivery.outlet_display_name}</h3>
                    </div>
                    <Pill tone={delivery.challenge_status === "pending" ? "warn" : "neutral"}>
                      {delivery.challenge_status}
                    </Pill>
                  </div>
                  <p className="small">
                    <span className="mono">{delivery.outlet_code}</span> · Owner: {delivery.owner_name} ·
                    Registered contact: {delivery.contact_phone_masked ?? "unavailable"}
                  </p>
                  <p className="muted small">{delivery.provider_label}</p>
                  <pre className="shopkeeper-summary">{delivery.summary_text}</pre>
                  <div className="shopkeeper-code" aria-label="Simulated OTP code">
                    <span className="stat-tile-label">Simulated 4-digit code (demo only)</span>
                    <strong>{delivery.otp_code}</strong>
                  </div>
                  <p className="muted small">
                    Simulated message time {formatTimestamp(delivery.created_at)}
                    {delivery.expires_at ? ` · expires ${formatTimestamp(delivery.expires_at)}` : ""}
                  </p>
                  <p className="muted small">
                    Only share this code if you acknowledge the visit summary shown above. The code is
                    single-use and expires; requesting a resend invalidates the previous code.
                  </p>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
