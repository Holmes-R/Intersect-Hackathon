import { createPortal } from "react-dom";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { routeTopic, useCatalog, useLanguage } from "./catalog";

const targets: Record<string, string> = {
  "getting-started.profile": ".bdm-grid button",
  "my-day.plan": 'a[href$="#day-plan"]',
  "my-day.find": 'a[href$="#day-add"]',
  "my-day.suggestions": 'a[href$="#day-suggestions"]',
  "my-day.rules": ".rules-card summary",
  "my-day.due": 'a[href$="#day-due"]',
  "outlets.brief": ".brief-contact-row",
  "outlets.sales": ".sales-actions h2",
  "outlets.billing": 'a[href$="#outlet-billing"]',
  "outlets.history": 'a[href$="#outlet-history"]',
  "visits.confirm": ".choice-grid",
  "visits.photo-evidence": ".visit-option:has(.evidence-capture-card) summary",
  "visits.location": ".visit-option:has(#workflow-missing-location-reason) summary",
  "visits.outcome": ".outcome-grid",
  "visits.save": "#workflow-action",
  "visits.otp": ".otp-card summary",
  "conversation-ai.consent": ".conversation-checkbox",
  "conversation-ai.recording": ".conversation-recorder-card .button-row",
  "conversation-ai.analysis": ".conversation-transcript-card summary",
  "conversation-ai.suggestions": ".conversation-review-card .review-disclosure > summary",
  "conversation-ai.saved-context": ".conversation-toggle-button",
  "follow-ups.lists": ".page-followups [role=tablist]",
  "follow-ups.complete": ".followup-card .button-row .btn-primary",
  "follow-ups.reschedule": ".followup-card .button-row .btn-secondary",
  "offline.download": ".offline-plan button",
  "offline.sync": ".offline-strip",
  "manager.activity": ".manager-filter-panel summary, .page-manager [role=tab]:first-child",
  "manager.metrics": ".manager-stat-grid .stat-tile",
  "manager.evidence-review": ".manager-stat-grid[aria-label*=evidence] .stat-tile",
  "manager.review": ".manager-review-form select",
  "manager.conversations": ".page-manager [role=tab]:nth-child(2)",
  "manager.territories": ".page-manager [role=tab]:nth-child(3)",
  "manager.quality": ".page-manager [role=tab]:nth-child(4)",
};

export function Help({ topic, label }: { topic?: string; label?: string }) {
  const [current, setCurrent] = useState("");
  const { pathname, hash } = useLocation();
  return <>
    <button type="button" className={topic ? "help-icon no-print" : "help-launch no-print"}
      aria-label={label ? "Help with " + label : "Page help"} aria-haspopup="dialog"
      onClick={() => setCurrent(topic || document.querySelector<HTMLElement>("[data-guide]")?.dataset.guide || routeTopic(pathname,hash))}>
      {topic ? "?" : "Help"}
    </button>
    {current && <Drawer initial={current} close={() => setCurrent("")} />}
  </>;
}

function Drawer({ initial, close }: { initial:string; close:()=>void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { lang, toggle, ta } = useLanguage();
  const { data, error, retry } = useCatalog(lang);
  const [selected, setSelected] = useState(initial);
  const [tour, setTour] = useState(false);
  const page = data?.pages.find(p => p.slug === selected.split(".")[0]);
  const topic = page?.sections.find(s => s.key === selected);
  const index = page?.sections.findIndex(s => s.key === selected) ?? -1;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    if (!tour) return;
    const original = window.scrollY;
    return () => window.scrollTo(0, original);
  }, [tour]);
  useEffect(() => {
    if (!tour || !targets[selected]) return;
    const target = document.querySelector<HTMLElement>(targets[selected]);
    if (!target || !target.getClientRects().length) return;
    target.classList.add("hc-highlight");
    target.scrollIntoView({ block: "center", behavior: "instant" });
    window.scrollBy(0, window.innerHeight * 0.26);
    return () => target.classList.remove("hc-highlight");
  }, [tour, selected]);
  return createPortal(<dialog ref={dialog} lang={lang} aria-label={ta ? "உதவி" : "Help"} className={tour ? "help-drawer hc-tour" : "help-drawer"}
    onCancel={close} onClick={e => { if (e.target === dialog.current && e.clientX < e.currentTarget.getBoundingClientRect().left) close(); }}>
    <div className="hc-row">
      <strong>{ta ? "உதவி" : "Help Center"}</strong>
      <button type="button" onClick={toggle}>{ta ? "English" : "தமிழ்"}</button>
      <button type="button" aria-label="Close help" onClick={close}>✕</button>
    </div>
    {error && <button type="button" onClick={retry}>Help unavailable. Retry</button>}
    {!error && !data && <p role="status">Loading…</p>}
    {page && topic && <>
      <p className="hc-meta">{page.title} {tour && ` · ${index + 1} / ${page.sections.length}`}</p>
      <div aria-live="polite"><h2>{topic.title}</h2><p>{topic.description}</p></div>
      {!tour && <a className="btn btn-primary" href={topic.documentation_url} target="_blank" rel="noopener">
        {ta ? "முழு வழிகாட்டி" : "Read full guide"} ↗
      </a>}
      <div className="hc-related">
        {tour ? <div className="hc-row">
          <button type="button" disabled={!index} onClick={() => setSelected(page.sections[index-1].key)}>{ta ? "முந்தைய" : "Previous"}</button>
          <button type="button" onClick={() => {
            if (index + 1 === page.sections.length) { setTour(false); setSelected(initial); }
            else setSelected(page.sections[index+1].key);
          }}>{index + 1 === page.sections.length ? (ta ? "முடி" : "Finish") : (ta ? "அடுத்து" : "Next")}</button>
        </div> : <>
          <button type="button" onClick={() => { setSelected(page.sections[0].key); setTour(true); }}>
            {ta ? "படிப்படியாக அறிக" : "Take a guided tour"} →
          </button>
          {page.sections.filter(t => t.key !== selected).map(t =>
            <button type="button" key={t.key} onClick={() => setSelected(t.key)}>{t.title}</button>)}
        </>}
      </div>
    </>}
    <a className="text-link" href="/docs" target="_blank" rel="noopener">{ta ? "அனைத்து வழிகாட்டிகள்" : "Browse all guides"} ↗</a>
  </dialog>, document.body);
}
