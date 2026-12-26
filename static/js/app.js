(function () {
  "use strict";
  // Shared by every page: calling the API, showing a message, the phone menu and signing out.
  function message(body, fallback) { return (body && body.error && body.error.message) || fallback || "Something went wrong."; }
  async function api(path, opts) {
    opts = opts || {};
    const init = { method: opts.method || "GET", headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (opts.json !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json); }
    let res;
    try { res = await fetch(path, init); } catch (e) { return { ok: false, status: 0, body: { error: { message: "No connection. Check the internet and try again." } } }; }
    let body = null;
    if (res.status !== 204) { try { body = await res.json(); } catch (e) { body = null; } }
    return { ok: res.ok, status: res.status, body: body };
  }
  let timer = null;
  function toast(text) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = text; t.hidden = false;
    clearTimeout(timer); timer = setTimeout(function () { t.hidden = true; }, 3500);
  }
  function showError(el, text) { el.textContent = text; el.hidden = !text; }

  window.School = { api: api, toast: toast, message: message, showError: showError };

  const toggle = document.getElementById("menu-toggle");
  const side = document.getElementById("side");
  if (toggle && side) {
    toggle.addEventListener("click", function () { const open = side.classList.toggle("open"); toggle.setAttribute("aria-expanded", open ? "true" : "false"); });
    document.addEventListener("click", function (e) { if (side.classList.contains("open") && !side.contains(e.target) && e.target !== toggle) { side.classList.remove("open"); toggle.setAttribute("aria-expanded", "false"); } });
  }
  const bar = document.getElementById("licence-bar");
  if (bar) api("/api/v1/licence/banner").then(function (r) {
    if (r.ok && r.body && r.body.banner) { bar.textContent = r.body.banner.text; bar.className = "licence-bar " + r.body.banner.tone; bar.hidden = false; }
  });
  const out = document.getElementById("sign-out");
  if (out) out.addEventListener("click", async function () { await api("/api/v1/auth/logout", { method: "POST" }); location.href = "/login"; });
})();
