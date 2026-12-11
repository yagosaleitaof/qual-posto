// Service worker: guarda só a casca do site (HTML/JS/CSS/ícones) para abrir rápido. Nunca guarda respostas da API.
const VERSAO = "qp-v27";
const CASCA = ["/", "/app.js", "/app.css", "/tema.js", "/icone.svg", "/icone-192.png"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(VERSAO).then((c) => c.addAll(CASCA)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSAO).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/api") || u.pathname.startsWith("/r/")) return;
  if (e.request.mode === "navigate") { e.respondWith(fetch(e.request).catch(() => caches.match("/"))); return; }
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok && CASCA.includes(u.pathname)) { const c = r.clone(); caches.open(VERSAO).then((cc) => cc.put(e.request, c)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = {}; }
  e.waitUntil(self.registration.showNotification(d.titulo || "Preço do combustível", { body: d.corpo || "", icon: "/icone-192.png", badge: "/icone-192.png",
    tag: "qp-alerta", data: { url: (typeof d.url === "string" && d.url.startsWith("/")) ? d.url : "/" } }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((cs) => {
    for (const c of cs) { if ("focus" in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});
