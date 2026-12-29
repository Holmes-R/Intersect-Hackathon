import { useEffect, useState } from "react";
import { cachedReads, recall, remember } from "../snapshots";

export const base = "/api/v1/docs";
export type Lang = "en" | "ta";
export type Topic = { id: string; key: string; title: string; description: string; documentation_url: string };
export type Guide = { slug: string; title: string; sections: Topic[] };
export type Catalog = { version: string; updated: string; lang: Lang; pages: Guide[] };

export function useLanguage() {
  const [lang, setLang] = useState<Lang>(() => {
    try { return localStorage.getItem("help-language") === "ta" ? "ta" : "en"; }
    catch { return "en"; }
  });
  function toggle() {
    const next = lang === "en" ? "ta" : "en";
    setLang(next);
    try { localStorage.setItem("help-language", next); } catch { /* Session only */ }
  }
  return { lang, toggle, ta: lang === "ta" };
}

export function useCatalog(lang: Lang) {
  const [data, setData] = useState<Catalog>();
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const path = base + "?lang=" + lang;
    let active = true;
    const refresh = async () => {
      setError(false);
      const saved = await recall<Catalog>("help", path);
      if (!active) return;
      if (saved) setData(saved);
      try {
        const res = await fetch(path, { signal: controller.signal });
        if (!res.ok) throw Error();
        const guide: Catalog = await res.json();
        if (!active || guide.lang !== lang || !guide.pages?.length) throw Error();
        setData(guide);
        await remember("help", path, guide);
      } catch {
        if (active && !saved) setError(true);
      }
    };
    void refresh();
    window.addEventListener("online", refresh);
    return () => {
      active = false;
      controller.abort();
      window.removeEventListener("online", refresh);
    };
  }, [lang, attempt]);
  return { data: data?.lang === lang ? data : undefined, error, retry: () => setAttempt(n => n + 1),
    cached: !!data && cachedReads.has(data) };
}

export function routeTopic(path: string, hash: string): string {
  const byHash: Record<string,string> = {
    "#day-add":"my-day.find", "#day-due":"my-day.due", "#day-suggestions":"my-day.suggestions",
    "#outlet-followups":"follow-ups.lists", "#outlet-history":"outlets.history",
    "#outlet-billing":"outlets.billing", "#visit-workflow":"visits.confirm",
  };
  const byRoute: Record<string,string> = {
    today:"my-day.plan", manager:"manager.activity", outlets:"outlets.brief", visits:"outlets.history",
    "follow-ups":"follow-ups.lists", labels:"visits.labels", "simulated-shopkeeper":"visits.otp",
  };
  return byHash[hash] ?? byRoute[path.split("/")[1]] ?? "getting-started.profile";
}
