import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { base, useCatalog, useLanguage } from "./catalog";
import { LogoMark, SearchIcon } from "../components/Icons";

function Feedback({ slug, lang }: { slug: string; lang: string }) {
  const [status,setStatus] = useState("idle");
  const ta = lang === "ta";
  async function send(helpful: boolean) {
    setStatus("sending");
    try {
      const res = await fetch(base + "/feedback", { method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({slug,lang,helpful}) });
      if (!res.ok || !(await res.json()).saved) throw Error();
      setStatus("saved");
    } catch { setStatus("failed"); }
  }
  return <div className="hc-vote" aria-live="polite">
    {status === "saved" ? (ta ? "நன்றி!" : "Thanks for the feedback.") : <>
      {ta ? "இது பயனுள்ளதா?" : "Was this helpful?"}
      <button disabled={status==="sending"} onClick={()=>send(true)}>{ta ? "ஆம்" : "Yes"}</button>
      <button disabled={status==="sending"} onClick={()=>send(false)}>{ta ? "இல்லை" : "No"}</button>
      {status==="failed" && <span role="alert">{ta ? "இணையத்தில் மீண்டும் முயலவும்." : "Reconnect and try again."}</span>}
    </>}
  </div>;
}

export default function Docs() {
  const { pathname, hash } = useLocation();
  const { lang, toggle, ta } = useLanguage();
  const { data, error, retry, cached } = useCatalog(lang);
  const [query, setQuery] = useState("");
  const [menu, setMenu] = useState(false);
  const [dark,setDark] = useState(() => {
    try { return localStorage.getItem("help-theme") === "dark"; } catch { return false; }
  });
  const [copy,setCopy] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const slug = pathname.split("/")[2];
  const pages = data?.pages ?? [];
  const index = pages.findIndex(p => p.slug === slug);
  const page = pages[index];
  const terms = query.trim().toLowerCase().split(/\s+/);
  const results = pages.flatMap(p => p.sections.filter(t => terms.every(term =>
    [p.title,t.title,t.description,t.key].join(" ").toLowerCase().includes(term))));
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="k") { e.preventDefault(); input.current?.focus(); }
      if (e.key === "Escape") { setQuery(""); setMenu(false); }
    };
    window.addEventListener("keydown",key);
    return () => window.removeEventListener("keydown",key);
  }, []);
  useEffect(() => {
    setMenu(false);
    setCopy("");
    setQuery("");
    document.title = (page?.title ?? "Help Center") + " · Visit Companion";
    const target = hash && document.getElementById(hash.slice(1));
    if (target) target.scrollIntoView(); else window.scrollTo(0,0);
  }, [pathname,hash,page?.title]);
  const home = ta ? "உதவி மையம்" : "Help Center";
  return <div className={"hc" + (dark ? " hc-dark" : "")} lang={lang}>
    <header className="hc-header">
      <Link className="hc-brand" to="/docs"><LogoMark/> Visit Companion</Link>
      <button className="hc-menu" onClick={()=>setMenu(!menu)} aria-expanded={menu}>{ta ? "பட்டியல்" : "Guides"}</button>
      <button onClick={toggle}>{ta ? "English" : "தமிழ்"}</button>
      <button aria-label="Dark mode" aria-pressed={dark} onClick={()=>{
        setDark(!dark);
        try { localStorage.setItem("help-theme",dark?"light":"dark"); } catch { /* Session only */ }
      }}>{dark ? "☀" : "☾"}</button>
      <a className="hc-back" href="/">{ta ? "செயலி" : "Back to app"} ↗</a>
    </header>
    <div className="hc-grid">
      <nav className={"hc-side" + (menu ? " expanded" : "")} aria-label="Guides">
        <Link to="/docs" aria-current={!slug ? "page":undefined}>{home}</Link>
        {pages.map(p=><Link key={p.slug} to={"/docs/"+p.slug} aria-current={slug===p.slug?"page":undefined}
          onClick={()=>{setMenu(false);setQuery("");}}>{p.title}</Link>)}
      </nav>
      <main className="hc-body">
        <label className="hc-search"><SearchIcon/><input ref={input} type="search" maxLength={100}
          placeholder={ta ? "வழிகாட்டியில் தேடவும்" : "Search guides and buttons"} aria-label="Search guides"
          value={query} onChange={e=>setQuery(e.target.value)}/><kbd>Ctrl K</kbd></label>
        {cached && <p role="status">{ta ? "சேமித்த நகல்" : "Saved copy"}</p>}
        {error ? <button onClick={retry}>{ta ? "மீண்டும் முயலவும்" : "Guides unavailable. Retry"}</button> : !data ? <p role="status">Loading…</p> :
          query.trim() ? <>
            <h1>{ta ? "தேடல் முடிவுகள்" : "Search results"} ({results.length})</h1>
            {!results.length && <p>{ta ? "வேறு சொல்லைப் பயன்படுத்தவும்." : "Try a shorter term such as “photo” or “sync”."}</p>}
            {results.map(t=><Link className="hc-result" key={t.key} to={t.documentation_url} onClick={()=>setQuery("")}>
              <strong>{t.title}</strong><span>{t.description}</span>
            </Link>)}
          </> : !slug ? <>
            <h1>{home}</h1>
            <Link className="hc-start" to="/docs/getting-started"><strong>{ta?"முதல் சந்திப்பு":"Your first visit"}</strong>
              <span>{ta?"கணக்கைத் தேர்வு செய்து முதல் சந்திப்பைப் பதிவு செய்யவும்.":"Choose a profile, plan a stop and record a visit."}</span>
              <b>{ta?"தொடங்கவும்":"Start here"} →</b></Link>
            {pages.slice(1).map(p=><Link className="hc-result" key={p.slug} to={"/docs/"+p.slug}>
              <strong>{p.title} →</strong><span>{p.sections.slice(0,3).map(t=>t.title).join(" · ")}</span>
            </Link>)}
          </> : page ? <>
            <Link to="/docs">{home}</Link>
            <h1>{page.title}</h1>
            <details className="hc-mobile-toc"><summary>{ta?"இந்தப் பக்கத்தில்":"On this page"}</summary>
              {page.sections.map(t=><Link key={t.key} to={"#"+t.id}>{t.title}</Link>)}
            </details>
            {page.sections.map(t=><section key={t.key} id={t.id} className="hc-topic">
              <h2>{t.title} <button aria-label={"Copy link to "+t.title} onClick={async()=>{
                try { await navigator.clipboard.writeText(location.origin+t.documentation_url); setCopy(t.id); }
                catch { setCopy("failed-"+t.id); }
              }}>{copy===t.id ? "✓" : "#"}</button></h2>
              {copy==="failed-"+t.id && <input aria-label="Section link" readOnly onFocus={e=>e.target.select()} value={location.origin+t.documentation_url}/>}
              <p>{t.description}</p>
            </section>)}
            <Feedback key={slug+lang} slug={slug} lang={lang}/>
            <div className="hc-row">
              <Link to={index ? "/docs/"+pages[index-1].slug : "/docs"}>← {pages[index-1]?.title ?? home}</Link>
              {pages[index+1] && <Link to={"/docs/"+pages[index+1].slug}>{pages[index+1].title} →</Link>}
            </div>
          </> : <Link to="/docs">Guide unavailable · {home}</Link>}
        {data && <footer>v{data.version} · {ta?"புதுப்பிப்பு":"Updated"} {data.updated}</footer>}
      </main>
      {page && !query.trim() && <nav className="hc-toc" aria-label="On this page">
        <strong>{ta?"இந்தப் பக்கத்தில்":"On this page"}</strong>
        {page.sections.map(t=><Link key={t.key} aria-current={hash==="#"+t.id?"location":undefined} to={"#"+t.id}>{t.title}</Link>)}
      </nav>}
    </div>
  </div>;
}
