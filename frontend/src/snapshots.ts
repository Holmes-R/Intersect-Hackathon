// Only explicit read models go here. Never cache audio, photos or manager responses.
const cacheName = "visit-briefs-v1";
const key = (owner: string, path: string) => "/offline-data/" + encodeURIComponent(owner) + path;
export const cachedReads = new WeakMap<object, string>();

export async function remember(owner: string, path: string, data: unknown) {
  try {
    const cache = await caches.open(cacheName);
    await cache.put(key(owner, path), Response.json({ savedAt: new Date().toISOString(), data }));
    return true;
  } catch {
    return false;
  }
}

export async function recall<T>(owner: string, path: string): Promise<T | undefined> {
  try {
    const entry = await (await caches.open(cacheName)).match(key(owner, path));
    if (!entry) return;
    const { savedAt, data } = await entry.json();
    cachedReads.set(data, savedAt);
    return data;
  } catch {
    return;
  }
}

export async function forget(owner: string, path: string) {
  try { await (await caches.open(cacheName)).delete(key(owner, path)); } catch { /* Cache unavailable. */ }
}
