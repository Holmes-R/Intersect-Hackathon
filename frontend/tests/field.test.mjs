import { test } from "node:test";
import assert from "node:assert/strict";
import { build } from "vite";
import { runInNewContext } from "node:vm";
import { readFileSync } from "node:fs";

// Bundle the same TypeScript modules as the app without a second test toolchain.
const bundle = await build({
  configFile: false, logLevel: "silent",
  plugins: [{ name: "field-test", resolveId(id) { if (id.endsWith("/field")) return id; },
    load(id) { if (id.endsWith("/field")) return ["api", "outbox", "sales", "snapshots"]
      .map(name => `export * from "/src/${name}.ts";`).join("\n"); } }],
  build: { write: false, lib: { entry: "field", formats: ["es"], fileName: "field" } },
});
const field = await import("data:text/javascript;base64," + Buffer.from(bundle[0].output[0].code).toString("base64"));
const { api, pending, enqueue, flush, salesActions, storeBdmCode, cachedReads } = field;
const storage = {
  getItem(k) { return this[k] ?? null; },
  setItem(k,v) { this[k] = v; },
  removeItem(k) { delete this[k]; },
};
Object.defineProperty(globalThis, "localStorage", { value: storage, configurable: true });
globalThis.window = Object.assign(new EventTarget(), { localStorage });
Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
const snapshots = new Map();
globalThis.caches = { open: async () => ({
  put: (k,v) => snapshots.set(k,v), match: k => snapshots.get(k)?.clone(), delete: k => snapshots.delete(k),
}) };

test("decline and overdue action take priority, missing months stay distinct from zero", () => {
  const row = { month: "2026-07", units: 33 };
  const brief = { business_date: "2026-08-01", commitments: [{status:"open",description:"Call",due_date:"2026-07-31"}],
    billing: { latest_reporting_month: row.month, months: [row] },
    unit_comparison: { unit_change: -18, decline_pct: 35.3, explanation: "51 to 33" } };
  const actions = salesActions(brief);
  assert.match(actions[0].title, /overdue/);
  assert.match(actions[1].reason, /51 to 33/);
  row.units = null;
  assert.match(salesActions(brief)[1].reason, /unknown/);
  row.units = 0;
  brief.unit_comparison = null;
  assert.match(salesActions(brief)[1].reason, /0 units/);
  row.units = 5;
  assert.match(salesActions(brief)[1].title, /replenishment/);
});

test("brief fallback is scoped and never masks an access denial", async () => {
  storeBdmCode("A");
  globalThis.fetch = async () => Response.json({ shop: "A" });
  await api.outletBrief("OA1");
  globalThis.fetch = async () => { throw Error("disconnected"); };
  const copy = await api.outletBrief("OA1");
  assert.ok(cachedReads.has(copy));
  storeBdmCode("B");
  await assert.rejects(api.outletBrief("OA1"), /Offline/);
  storeBdmCode("A");
  globalThis.fetch = async () => Response.json({detail:"Denied"}, {status:403});
  await assert.rejects(api.outletBrief("OA1"), /Denied/);
  assert.equal(await field.recall("A","/outlets/OA1"), undefined);
});

test("queue retains the original id on network failure and serializes retries", async () => {
  const visit = { outlet_code: "OA1", client_request_id: "same-id", agreed_action:"Call" };
  enqueue("A",visit,visit);
  enqueue("A",visit,visit);
  assert.equal(pending("A").length,1);
  assert.equal(pending("B").length,0);
  const posts = [];
  globalThis.fetch = async (_, req) => {
    assert.equal(req.headers["X-Demo-BDM"],"A");
    posts.push(JSON.parse(req.body));
    if (posts.length === 1) return new Response(null,{status:503});
    return Response.json({visit:{id:1},idempotent_replay:true});
  };
  storeBdmCode("B");
  await flush("A");
  assert.equal(posts.length,0);
  storeBdmCode("A");
  await flush("A");
  assert.equal(pending("A").length,1);
  await Promise.all([flush("A"),flush("A")]);
  assert.deepEqual(posts,[visit,visit]);
  assert.equal(pending("A").length,0);
  assert.equal(storage.getItem(field.draftStorageKey("A","OA1")),null);
});

test("rejected submissions stop retrying and keep the draft for correction", async () => {
  const visit = { outlet_code:"OA2",client_request_id:"fix-me" };
  enqueue("A",visit,visit);
  let calls = 0;
  globalThis.fetch = async () => { calls++; return Response.json({detail:"Invalid date"},{status:422}); };
  await flush("A");
  await flush("A");
  assert.equal(calls,1);
  const [item] = pending("A");
  assert.equal(item.error,"Invalid date");
  field.reopen(item);
  assert.ok(storage.getItem(field.draftStorageKey("A","OA2")));
  assert.equal(pending("A").length,0);
});

test("offline deep links resolve to the app shell, never API responses", async () => {
  const handlers = {};
  const files = ["/assets/main.js"];
  let precached;
  runInNewContext(readFileSync("offline-worker.js","utf8"), {
    files, URL, self:{location:{origin:"https://demo"},addEventListener:(k,f)=>handlers[k]=f,skipWaiting:async()=>{}},
    caches:{open:async()=>({addAll:paths=>{precached=paths;},match:path=>path})},
  });
  let task;
  handlers.install({waitUntil:p=>{task=p;}});
  await task;
  assert.deepEqual([...precached],["/index.html",...files]);
  function read(path) {
    let result;
    handlers.fetch({request:{url:"https://demo"+path,mode:"navigate",method:"GET"},respondWith:p=>{result=p;}});
    return result;
  }
  assert.equal(await read("/outlets/OA0072"),"/index.html");
  assert.equal(read("/api/manager"),undefined);
});

test("a disconnected restart can read bootstrap, My Day, follow-ups and a saved outlet", async () => {
  storeBdmCode("A");
  globalThis.fetch = async path => Response.json({ path });
  const load = () => Promise.all([api.bootstrap(), api.myDay(), api.followUps(), api.outletBrief("OA7")]);
  const originals = await load();
  Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
  try {
    const copies = await load();
    assert.deepEqual(copies, originals);
    assert.ok(copies.every(item => cachedReads.has(item)));
    await assert.rejects(api.outletBrief("OA8"), /Open this page online first/);
  } finally {
    Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
  }
});

test("online navigation loads the current release, with offline shell fallback", async () => {
  const handlers = {};
  let online = true;
  let activated = false;
  runInNewContext(readFileSync("offline-worker.js", "utf8"), {
    files: ["/assets/main.js"], URL,
    self: {location:{origin:"https://demo"}, addEventListener:(k,f)=>handlers[k]=f,
      skipWaiting:async()=>{activated=true;}},
    caches: {open:async()=>({addAll:async()=>{}, match:async()=> "cached release"})},
    fetch: async () => {
      if (!online) throw Error("disconnected");
      return {ok:true, release:"current"};
    },
  });
  let installing;
  handlers.install({waitUntil:p=>{installing=p;}});
  await installing;
  function navigate() {
    let result;
    handlers.fetch({request:{url:"https://demo/docs",mode:"navigate",method:"GET"},
      respondWith:p=>{result=p;}});
    return result;
  }
  assert.equal((await navigate()).release,"current");
  online = false;
  assert.equal(await navigate(),"cached release");
  assert.equal(activated,true);
});
