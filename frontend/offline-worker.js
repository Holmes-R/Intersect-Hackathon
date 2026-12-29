// The build injects hashed asset names. API snapshots are managed by the app per BDM.
const shell = "visit-shell-" + files.join("|");
self.addEventListener("install", event => {
  event.waitUntil(caches.open(shell).then(cache => cache.addAll(["/index.html", ...files])));
});
self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith("visit-shell-") && name !== shell) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});
self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  const path = request.mode === "navigate" ? "/index.html" : url.pathname;
  if (path !== "/index.html" && !files.includes(path)) return;
  event.respondWith(caches.open(shell).then(async cache => (await cache.match(path)) || fetch(request)));
});
