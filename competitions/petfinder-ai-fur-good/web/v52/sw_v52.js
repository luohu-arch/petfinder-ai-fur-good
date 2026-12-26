/* AI Fur Good v5.2 preview: opt-in offline copy (service worker, scope /v52/ only).
 * Registered only when a user taps "Turn on offline mode" on offline.html; never registered automatically.
 * Caches the app's own same-origin files listed in precache_v52.json (code, styles, the sealed v5.1 model
 * bundle). It never caches or sees listings, photos or spreadsheets: those never leave page memory.
 * Same-origin GET requests only; anything else goes to the network untouched.
 */
"use strict";
const CACHE = "furgood-v52-preview-1";
const MANIFEST = "./precache_v52.json";

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const res = await fetch(MANIFEST, { cache: "no-store" });
      if (!res.ok) throw new Error("precache manifest HTTP " + res.status);
      const m = await res.json();
      if (m.cache !== CACHE || !Array.isArray(m.files)) throw new Error("precache manifest mismatch");
      const cache = await caches.open(CACHE);
      await cache.addAll(m.files.map((f) => new Request(new URL(f, self.location.href).href, { cache: "no-store" })));
      await self.skipWaiting();
    })()
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const k of await caches.keys()) if (k.startsWith("furgood-v52-") && k !== CACHE) await caches.delete(k);
      await self.clients.claim();
    })()
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE);
      const hit = await cache.match(req, { ignoreSearch: true });
      return hit || fetch(req);
    })()
  );
});
