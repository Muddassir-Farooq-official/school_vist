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

  // ---------------------------------------------------------------- the menu (as vist_lms): a drawer on phones, groups that fold, search
  const drawer = document.getElementById("drawer"), backdrop = document.getElementById("drawer-backdrop");
  const openBtn = document.getElementById("drawer-open"), closeBtn = document.getElementById("drawer-close"), moreBtn = document.getElementById("bottom-more");
  if (drawer && backdrop && openBtn) {
    let opener = null;
    const openDrawer = function (e) {
      opener = (e && e.currentTarget) || openBtn;
      drawer.classList.add("drawer-open"); backdrop.hidden = false; openBtn.setAttribute("aria-expanded", "true");
      const first = drawer.querySelector("#nav-search, a.drawer-link"); if (first) first.focus();
    };
    const closeDrawer = function () {
      if (!drawer.classList.contains("drawer-open")) return;
      drawer.classList.remove("drawer-open"); backdrop.hidden = true; openBtn.setAttribute("aria-expanded", "false");
      if (opener && window.innerWidth < 900) opener.focus();
    };
    openBtn.addEventListener("click", openDrawer);
    if (moreBtn) moreBtn.addEventListener("click", openDrawer);
    if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
    backdrop.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeDrawer(); });
    drawer.addEventListener("click", function (e) { if (e.target.closest("a.drawer-link") && window.innerWidth < 900) closeDrawer(); });
  }
  const nav = document.querySelector(".drawer-nav");
  if (nav) {
    const KEY = "school_nav_groups";
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { saved = {}; }
    const sections = Array.prototype.slice.call(nav.querySelectorAll(".drawer-section"));
    const setOpen = function (sec, open) {
      sec.querySelector(".drawer-group").setAttribute("aria-expanded", open ? "true" : "false");
      sec.querySelector(".drawer-group-items").hidden = !open;
    };
    const applySaved = function () { sections.forEach(function (sec) { setOpen(sec, sec.classList.contains("has-active") || saved[sec.getAttribute("data-group")] !== false); }); };
    sections.forEach(function (sec) {
      sec.querySelector(".drawer-group").addEventListener("click", function () {
        const open = this.getAttribute("aria-expanded") !== "true";
        setOpen(sec, open); saved[sec.getAttribute("data-group")] = open;
        try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch (e) { /* private browsing: not remembered */ }
      });
    });
    applySaved();
    const input = document.getElementById("nav-search"), none = document.getElementById("nav-noresult");
    const links = Array.prototype.slice.call(nav.querySelectorAll("a.drawer-link[data-nav]"));
    const norm = function (t) { return String(t || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); };
    links.forEach(function (a) { const sec = a.closest(".drawer-section"); a._w = norm(a.textContent + " " + (a.getAttribute("data-keywords") || "") + " " + (sec ? sec.getAttribute("data-group") : "")); });
    const filter = function () {
      const q = norm(input.value);
      if (!q) { links.forEach(function (a) { a.hidden = false; }); sections.forEach(function (s) { s.hidden = false; }); none.hidden = true; applySaved(); return; }
      const words = q.split(" "); let n = 0;
      links.forEach(function (a) { const hit = words.every(function (w) { return a._w.indexOf(w) !== -1; }); a.hidden = !hit; if (hit) n += 1; });
      sections.forEach(function (s) { s.hidden = !s.querySelector("a.drawer-link:not([hidden])"); setOpen(s, true); });
      none.hidden = n > 0;
    };
    if (input) {
      input.addEventListener("input", filter);
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && input.value.trim()) { const a = nav.querySelector("a.drawer-link[data-nav]:not([hidden])"); if (a) { e.preventDefault(); location.href = a.href; } }
        else if (e.key === "Escape" && input.value) { e.stopPropagation(); input.value = ""; filter(); }
      });
      document.addEventListener("keydown", function (e) {
        const t = e.target;
        if (e.key === "/" && !(t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable))) {
          e.preventDefault(); if (openBtn && window.innerWidth < 900) openBtn.click(); input.focus();
        }
      });
    }
  }
  // the account menu at the top right closes when clicking elsewhere
  const um = document.querySelector(".user-menu");
  if (um) document.addEventListener("click", function (e) { if (um.open && !um.contains(e.target)) um.open = false; });
  const bar = document.getElementById("licence-bar");
  if (bar) api("/api/v1/licence/banner").then(function (r) {
    if (r.ok && r.body && r.body.banner) { bar.textContent = r.body.banner.text; bar.className = "licence-bar " + r.body.banner.tone; bar.hidden = false; }
  });
  ["sign-out", "sign-out-2"].forEach(function (id) {
    const out = document.getElementById(id);
    if (out) out.addEventListener("click", async function () { await api("/api/v1/auth/logout", { method: "POST" }); location.href = "/login"; });
  });
})();
