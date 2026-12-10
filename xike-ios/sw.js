// XI KE (iPhone): lưu sẵn để mở nhanh và mở được khi mất mạng.
// Luôn lấy bản mới nhất khi có mạng, mất mạng thì dùng bản đã lưu.
const CACHE = "xike-v1";
const FILES = ["./", "index.html", "app.js", "agent.js", "manifest.webmanifest", "icons/icon-180.png", "icons/icon-192.png", "whale.webp"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(self.clients.claim()); });
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;   // không đụng tới gọi AI
  e.respondWith(fetch(e.request).then(r => {
    const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r;
  }).catch(() => caches.match(e.request)));
});
