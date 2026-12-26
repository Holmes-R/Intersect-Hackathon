import { useNavigate } from "react-router-dom";
import type { BootstrapResponse } from "../types";
import { formatCount, formatPhone, formatShortDate } from "../utils";
import { AlertIcon, ChevronRightIcon, ShieldIcon } from "../components/Icons";
import { InlineNotice, Pill } from "../components/States";

export function SelectBdmPage({
  bootstrap,
  selectedCode,
  onSelect,
}: {
  bootstrap: BootstrapResponse;
  selectedCode: string | null;
  onSelect: (code: string) => void;
}) {
  const navigate = useNavigate();

  function choose(code: string) {
    onSelect(code);
    navigate("/today");
  }

  return (
    <div className="page page-select">
      <section className="hero-card hero-select">
        <span className="eyebrow">Demo authentication</span>
        <h1>Choose a BDM to simulate</h1>
        <p>
          Pick a Business Development Manager to preview their territory-scoped visit queue, outlet briefs and
          follow-ups for the <strong>{formatShortDate(bootstrap.business_date)}</strong> demo business date.
        </p>
        <div className="notice notice-demo">
          <ShieldIcon width={19} height={19} />
          <div>
            <strong>Demo access only.</strong> {bootstrap.demo_auth_notice}
          </div>
        </div>
      </section>

      <section className="snapshot-grid" aria-label="Dataset snapshot">
        <div>
          <span className="snapshot-value">{formatCount(bootstrap.counts.outlets)}</span>
          <span className="snapshot-label">outlets</span>
        </div>
        <div>
          <span className="snapshot-value">{formatCount(bootstrap.counts.historical_visits)}</span>
          <span className="snapshot-label">imported visits</span>
        </div>
        <div>
          <span className="snapshot-value">{formatCount(bootstrap.counts.billing_rows)}</span>
          <span className="snapshot-label">billing rows</span>
        </div>
        <div>
          <span className="snapshot-value">{bootstrap.counts.bdms}</span>
          <span className="snapshot-label">BDMs</span>
        </div>
      </section>

      <section aria-labelledby="bdm-list-heading">
        <div className="section-heading">
          <h2 id="bdm-list-heading">
            Demo BDMs <span className="count-badge">{bootstrap.bdms.length}</span>
          </h2>
        </div>
        <p className="muted small section-intro">
          Selection is remembered only in this browser (localStorage) and sent with API requests as the{" "}
          <code>X-Demo-BDM</code> header. It is not a login and does not protect data.
        </p>
        <div className="bdm-grid">
          {bootstrap.bdms.map((bdm) => {
            const isSelected = bdm.bdm_code === selectedCode;
            return (
              <article
                key={bdm.bdm_code}
                className={`bdm-card ${isSelected ? "bdm-card-selected" : ""}`}
              >
                <div className="bdm-card-head">
                  <div>
                    <span className="mono bdm-code">{bdm.bdm_code}</span>
                    <h3>{bdm.name}</h3>
                  </div>
                  {isSelected && <Pill tone="good">Current demo session</Pill>}
                </div>
                <dl className="bdm-card-meta">
                  <div>
                    <dt>Territory</dt>
                    <dd>
                      {bdm.territory ?? bdm.territory_raw}
                      {bdm.territory && bdm.territory_raw.toLowerCase() !== bdm.territory.toLowerCase() && (
                        <span className="muted"> (source: {bdm.territory_raw})</span>
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Phone</dt>
                    <dd>
                      {formatPhone(bdm.phone, bdm.phone_status, "")}
                      {bdm.phone_status !== "valid" && (
                        <span className="muted"> · {bdm.phone_status}</span>
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Joined</dt>
                    <dd>{formatShortDate(bdm.joined_date)}</dd>
                  </div>
                </dl>
                <button
                  type="button"
                  className={`btn btn-block btn-small ${isSelected ? "btn-primary" : "btn-secondary"}`}
                  onClick={() => choose(bdm.bdm_code)}
                >
                  {isSelected ? "Continue as" : "Preview as"} {bdm.name.split(" ")[0]}
                  <ChevronRightIcon width={16} height={16} />
                </button>
              </article>
            );
          })}
        </div>
      </section>

      <InlineNotice tone="info">
        <AlertIcon width={16} height={16} style={{ verticalAlign: "-3px", marginRight: 6 }} />
        <strong>Data note.</strong> {bootstrap.data_notice}
      </InlineNotice>
    </div>
  );
}
