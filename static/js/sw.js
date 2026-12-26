/* The school portal's service worker: shows the school's push notifications and opens the page they are about.
   It keeps nothing offline (every page needs the school's server). */
self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (e) { e.waitUntil(self.clients.claim()); });
self.addEventListener("push", function (e) {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = { title: "New message", body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "New message", {
    body: d.body || "", icon: "/app-icon-192.png", badge: "/app-icon-192.png", data: { url: d.url || "/messages" }, tag: d.url || "school",
  }));
});
self.addEventListener("notificationclick", function (e) {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/messages";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
    for (const c of list) { if ("focus" in c) { c.navigate(url); return c.focus(); } }
    return self.clients.openWindow(url);
  }));
});
