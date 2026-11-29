// Кэшируем оболочку приложения; запросы к /api всегда идут в сеть.
const CACHE = "safeqr-v5";
const SHELL = ["/", "/app.js", "/style.css", "/manifest.webmanifest", "/icon-192.png",
  "/fonts/Montserrat-Regular.ttf", "/fonts/Montserrat-SemiBold.ttf", "/fonts/Montserrat-Bold.ttf"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api")) return;
  e.respondWith(fetch(e.request).then(r => {
    const copy = r.clone();
    caches.open(CACHE).then(c => c.put(e.request, copy));
    return r;
  }).catch(() => caches.match(e.request)));
});
