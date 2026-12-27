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

  function phone(v) { const d = (v || "").replace(/\D/g, ""); return d.length === 11 && d[0] === "0" ? d.slice(0, 4) + "-" + d.slice(4) : v || ""; }

  // ---------------------------------------------------------------- dates are written dd/mm/yyyy (Pakistan), and pages still read and set ISO
  // Every <input type="date"> becomes a text box that shows 26/12/2026; its .value still gives and takes 2026-12-26, so page code is unchanged.
  const NATIVE = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function isoOf(text) {
    const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec((text || "").trim());
    if (!m) return null;
    const d = +m[1], mo = +m[2], y = +m[3], dt = new Date(Date.UTC(y, mo - 1, d));
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
    return y + "-" + pad(mo) + "-" + pad(d);
  }
  function dmy(iso) { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ""); return m ? m[3] + "/" + m[2] + "/" + m[1] : iso || ""; }
  function dateField(el) {
    if (el.getAttribute("data-dmy")) return;
    const start = NATIVE.get.call(el);
    el.setAttribute("data-dmy", "1");
    el.type = "text"; el.inputMode = "numeric"; el.autocomplete = "off"; el.maxLength = 10;
    if (!el.placeholder) el.placeholder = "dd/mm/yyyy";
    Object.defineProperty(el, "value", {
      configurable: true,
      get: function () { const t = NATIVE.get.call(el).trim(); return t ? isoOf(t) || t : ""; },
      set: function (v) { NATIVE.set.call(el, dmy(v)); },
    });
    NATIVE.set.call(el, dmy(start));
    el.addEventListener("input", function (e) {
      if (e.inputType && e.inputType.indexOf("delete") === 0) return;
      const t = NATIVE.get.call(el);
      if (/[\/.\-]/.test(t)) { NATIVE.set.call(el, t.replace(/[.\-]/g, "/").replace(/[^\d/]/g, "")); return; }   // they type the slashes themselves
      const d = t.replace(/\D/g, "").slice(0, 8);
      NATIVE.set.call(el, d.slice(0, 2) + (d.length > 2 ? "/" + d.slice(2, 4) : "") + (d.length > 4 ? "/" + d.slice(4) : ""));
    });
    el.addEventListener("blur", function () { const iso = isoOf(NATIVE.get.call(el)); if (iso) NATIVE.set.call(el, dmy(iso)); });   // 5/3/2015 → 05/03/2015
  }
  function dateOk(el) { const t = NATIVE.get.call(el).trim(); return !t || !!isoOf(t); }
  function enhance(root) { (root.querySelectorAll ? root : document).querySelectorAll('input[type="date"]').forEach(dateField); }
  enhance(document);
  new MutationObserver(function (list) {
    list.forEach(function (m) { m.addedNodes.forEach(function (n) { if (n.nodeType !== 1) return; if (n.matches('input[type="date"]')) dateField(n); else enhance(n); }); });
  }).observe(document.body, { childList: true, subtree: true });

  // ---------------------------------------------------------------- tables: on a phone every row becomes a card (design 6)
  // Each cell gets its column's name as a label; the first cell is the card's title; buttons go to the card's foot.
  const NO_STACK = ".no-stack, .fx-grid, .cp-lines, .cp-page table, .rc-paper table, .cert table, .rp-card table, .pq-paper table";
  function stackTable(t) {
    if (t.matches(NO_STACK) || !t.tHead || !t.tBodies.length) return;
    t.classList.add("stackable");
    const heads = Array.prototype.map.call(t.tHead.rows[0] ? t.tHead.rows[0].cells : [], function (th) { return th.textContent.trim(); });
    Array.prototype.forEach.call(t.tBodies[0].rows, function (tr) {
      let titled = !!tr.querySelector("td.st-title");
      Array.prototype.forEach.call(tr.cells, function (td, i) {
        if (td.tagName !== "TD" && td.tagName !== "TH") return;
        if (!td.hasAttribute("data-label")) td.setAttribute("data-label", heads[i] || "");
        const only = td.children.length === 1 && !td.textContent.trim() ? td.children[0] : null;
        if (only && only.matches('input[type="checkbox"]')) { td.classList.add("st-tick"); return; }
        const buttons = td.children.length > 0 && Array.prototype.every.call(td.children, function (c) { return c.matches(".btn, .sd-view, .role-btn, .secondary-btn, .link-btn, button"); });
        if (td.classList.contains("sd-act") || buttons) {
          td.classList.add("st-actions"); return;
        }
        if (!titled && td.colSpan === 1) { td.classList.add("st-title"); titled = true; }
      });
    });
  }
  function stackAll(root) { (root.querySelectorAll ? root : document).querySelectorAll(".content-main table").forEach(stackTable); }
  stackAll(document);
  new MutationObserver(function (list) {
    const seen = new Set();
    list.forEach(function (m) {
      const t = m.target.closest ? m.target.closest("table") : null;
      if (t) seen.add(t);
      m.addedNodes.forEach(function (n) { if (n.nodeType === 1) { if (n.matches("table")) seen.add(n); n.querySelectorAll && n.querySelectorAll("table").forEach(function (x) { seen.add(x); }); } });
    });
    seen.forEach(function (t) { if (t.closest(".content-main")) stackTable(t); });
  }).observe(document.body, { childList: true, subtree: true });

  // ---------------------------------------------------------------- forms: a * on what is needed, and the mistake written under its box
  const NEEDED = "input, select, textarea";
  function hiddenEl(el) { return !!el.closest("[hidden]") || el.disabled; }
  function labelOf(el) { return el.id ? document.querySelector('label[for="' + el.id + '"]') : null; }
  function marks(root) {
    root.querySelectorAll(NEEDED).forEach(function (el) { const l = labelOf(el); if (l) l.classList.toggle("req", el.required); });
  }
  function fieldError(el, text) {
    let p = el.id ? document.getElementById(el.id + "-err") : null;
    if (!text) { if (p) p.remove(); el.removeAttribute("aria-invalid"); el.removeAttribute("aria-describedby"); return; }
    if (!p) {
      p = document.createElement("p"); p.className = "fx-err"; p.id = el.id + "-err";
      const after = el.closest(".photo-box") || el.closest(".pw-wrap") || el.closest(".ch-wrap") || el;
      after.insertAdjacentElement("afterend", p);
    }
    p.textContent = text;
    el.setAttribute("aria-invalid", "true"); el.setAttribute("aria-describedby", p.id);
  }
  function clearErrors(root) { root.querySelectorAll("[aria-invalid]").forEach(function (el) { fieldError(el, ""); }); }
  function digitsOf(v) { return (v || "").replace(/\D/g, ""); }
  function problem(el) {
    const raw = (el.tagName === "INPUT" ? NATIVE.get.call(el) : el.value || "").trim();
    const kind = el.getAttribute("data-kind");
    if (!raw) return el.required ? (el.tagName === "SELECT" ? "Choose one." : "This is needed.") : "";
    if (kind === "id13" && digitsOf(raw).length !== 13) return "It must have 13 digits, like 12345-1234567-1.";
    if (kind === "mobile") { let d = digitsOf(raw); if (d.indexOf("92") === 0 && d.length === 12) d = "0" + d.slice(2); if (!/^03\d{9}$/.test(d)) return "Write a mobile number like 0300-1234567."; }
    if (el.getAttribute("data-dmy")) {
      if (!isoOf(raw)) return "Write the date as dd/mm/yyyy, like 05/03/2015.";
      const iso = isoOf(raw), today = new Date().toISOString().slice(0, 10);
      if (el.hasAttribute("data-past") && (iso > today || iso < (el.getAttribute("data-past") || "1980-01-01"))) return "This date does not look right.";
    }
    return "";
  }
  // checks the boxes that can be seen inside root; writes each mistake under its box; gives back the first wrong box (or null)
  function check(root) {
    let first = null;
    root.querySelectorAll(NEEDED).forEach(function (el) {
      if (hiddenEl(el) || el.type === "file" || el.type === "checkbox") return;
      const p = problem(el);
      fieldError(el, p);
      if (p && !first) first = el;
    });
    if (first) { first.focus({ preventScroll: true }); first.scrollIntoView({ block: "center", behavior: "smooth" }); }
    return first;
  }
  document.addEventListener("focusout", function (e) {          // mobile numbers are kept as 0300-1234567
    const el = e.target;
    if (!el.getAttribute || el.getAttribute("data-kind") !== "mobile") return;
    let d = digitsOf(el.value); if (d.indexOf("92") === 0 && d.length === 12) d = "0" + d.slice(2);
    if (/^03\d{9}$/.test(d)) el.value = phone(d);
  });
  document.addEventListener("input", function (e) { if (e.target.getAttribute && e.target.getAttribute("aria-invalid")) fieldError(e.target, ""); });
  document.addEventListener("change", function (e) { if (e.target.getAttribute && e.target.getAttribute("aria-invalid")) fieldError(e.target, ""); });

  // ---------------------------------------------------------------- push notifications (7.1): this phone or computer asks for them
  function b64ToBytes(s) { const p = "=".repeat((4 - s.length % 4) % 4), r = atob((s + p).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from(r, function (c) { return c.charCodeAt(0); }); }
  const pushNow = {
    supported: function () { return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window; },
    state: async function () {
      if (!pushNow.supported()) return "unsupported";
      if (Notification.permission === "denied") return "blocked";
      const reg = await navigator.serviceWorker.getRegistration("/");
      const sub = reg && await reg.pushManager.getSubscription();
      return sub ? "on" : "off";
    },
    enable: async function () {
      if (!pushNow.supported()) return "unsupported";
      const perm = await Notification.requestPermission();
      if (perm !== "granted") return perm === "denied" ? "blocked" : "off";
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const k = await api("/api/v1/messages/push-key");
      if (!k.ok) return "off";
      let sub = await reg.pushManager.getSubscription();
      if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(k.body.key) });
      const j = sub.toJSON();
      const r = await api("/api/v1/messages/devices", { method: "POST", json: { endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth } });
      return r.ok ? "on" : "off";
    },
    disable: async function () {
      const reg = await navigator.serviceWorker.getRegistration("/");
      const sub = reg && await reg.pushManager.getSubscription();
      if (sub) { await api("/api/v1/messages/devices/remove", { method: "POST", json: { endpoint: sub.endpoint } }); await sub.unsubscribe(); }
      return "off";
    },
  };
  // the bell in the top bar: unread notices
  const bell = document.getElementById("bell-count");
  if (bell) {
    api("/api/v1/messages/unread").then(function (r) { if (r.ok && r.body.unread) { bell.textContent = r.body.unread > 99 ? "99+" : String(r.body.unread); bell.hidden = false; } });
  }

  window.School = { api: api, toast: toast, message: message, showError: showError, phone: phone, push: pushNow,
    dates: { iso: isoOf, dmy: dmy, ok: dateOk, field: dateField },
    form: { marks: marks, error: fieldError, clear: clearErrors, check: check } };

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
      if (opener && window.innerWidth <= 1080) opener.focus();
    };
    openBtn.addEventListener("click", openDrawer);
    if (moreBtn) moreBtn.addEventListener("click", openDrawer);
    if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
    backdrop.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeDrawer(); });
    drawer.addEventListener("click", function (e) { if (e.target.closest("a.drawer-link") && window.innerWidth <= 1080) closeDrawer(); });
  }
  // My shortcuts, as in vist_lms: the star beside a page's title keeps it at the top of the menu, on the person's account.
  function wireShortcuts(navEl, links) {
    const byslug = {};
    links.forEach(function (x) { byslug[x.getAttribute("data-nav")] = x; });
    const sec = document.createElement("div");
    sec.className = "drawer-shortcuts"; sec.hidden = true;
    sec.innerHTML = '<div class="drawer-shortcuts-h">My shortcuts</div><div class="drawer-group-items"></div>';
    const anchor = document.getElementById("nav-noresult");
    if (anchor) anchor.insertAdjacentElement("afterend", sec); else navEl.insertBefore(sec, navEl.firstChild);
    const list = sec.querySelector(".drawer-group-items");
    let slugs = (navEl.getAttribute("data-shortcuts") || "").split(",").filter(Boolean), max = 12;
    const active = navEl.querySelector("a.drawer-link.active[data-nav]");
    const title = document.querySelector(".content-title");
    let star = null;
    function paint() {
      if (!star) return;
      const on = slugs.indexOf(active.getAttribute("data-nav")) !== -1;
      star.textContent = on ? "\u2605" : "\u2606";
      star.setAttribute("aria-pressed", on ? "true" : "false");
      star.setAttribute("aria-label", on ? "Remove this page from My shortcuts" : "Add this page to My shortcuts");
      star.title = star.getAttribute("aria-label");
    }
    function render() {
      list.innerHTML = "";
      slugs.forEach(function (slug) {
        const x = byslug[slug]; if (!x) return;
        const c = x.cloneNode(true);
        c.hidden = false; c.removeAttribute("aria-current"); c.classList.remove("active"); c.classList.add("drawer-shortcut");
        list.appendChild(c);
      });
      sec.hidden = !list.children.length;
      paint();
    }
    if (active && title && title.textContent.trim()) {
      star = document.createElement("button");
      star.type = "button"; star.className = "page-star";
      title.appendChild(star);
      star.addEventListener("click", async function () {
        const slug = active.getAttribute("data-nav"), on = slugs.indexOf(slug) !== -1;
        if (!on && slugs.length >= max) { toast("You can keep " + max + " shortcuts. Remove one first."); return; }
        star.disabled = true;
        const r = await api("/api/v1/nav/shortcuts", { method: "PUT", json: { slugs: on ? slugs.filter(function (x) { return x !== slug; }) : slugs.concat([slug]) } });
        star.disabled = false;
        if (!r.ok) { toast("Could not save your shortcut."); return; }
        slugs = r.body.slugs; max = r.body.max || max;
        render();
        toast(on ? "Removed from My shortcuts." : "Added to My shortcuts (top of the menu).");
      });
    }
    render();
  }
  // Tabbed hub pages, as vist_lms's data-auto-tabs: a .portal-tab[data-tab] shows the .portal-tab-panel[data-tab-panel] of
  // the same name; the address keeps the tab (#name) so a link or a reload opens it; "school:tab" tells the page's script.
  document.querySelectorAll("[data-auto-tabs]").forEach(function (bar) {
    const tabs = Array.prototype.slice.call(bar.querySelectorAll(".portal-tab[data-tab]"));
    const show = function (name, quiet) {
      const tab = tabs.find(function (t) { return t.getAttribute("data-tab") === name; });
      if (!tab) return false;
      tabs.forEach(function (t) { const on = t === tab; t.classList.toggle("active", on); t.setAttribute("aria-selected", on ? "true" : "false"); });
      document.querySelectorAll("[data-tab-panel]").forEach(function (p) { p.hidden = p.getAttribute("data-tab-panel") !== name; });
      if (!quiet && history.replaceState) history.replaceState(null, "", location.pathname + location.search + "#" + name);
      document.dispatchEvent(new CustomEvent("school:tab", { detail: name }));
      return true;
    };
    bar.addEventListener("click", function (e) { const t = e.target.closest(".portal-tab[data-tab]"); if (t) show(t.getAttribute("data-tab")); });
    bar._show = show;
    window.School.tab = show;
    window.addEventListener("hashchange", function () { const h = (location.hash || "").slice(1); if (h) show(h, true); });
    const want = (location.hash || "").slice(1);
    if (!(want && show(want, true))) { const first = bar.querySelector(".portal-tab.active") || tabs[0]; if (first) show(first.getAttribute("data-tab"), true); }
  });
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
    const applySaved = function () { sections.forEach(function (sec) { setOpen(sec, sec.classList.contains("has-active") || saved[sec.getAttribute("data-group")] === true); }); };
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
    wireShortcuts(nav, links);
    const norm = function (t) { return String(t || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); };
    links.forEach(function (a) { const sec = a.closest(".drawer-section"); a._w = norm(a.textContent + " " + (a.getAttribute("data-keywords") || "") + " " + (sec ? sec.getAttribute("data-group") : "")); });
    const filter = function () {
      const q = norm(input.value);
      if (!q) { links.forEach(function (a) { a.hidden = a.classList.contains("drawer-hub") && !a.classList.contains("active"); }); sections.forEach(function (s) { s.hidden = false; }); none.hidden = true; applySaved(); return; }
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
          e.preventDefault(); if (openBtn && window.innerWidth <= 1080) openBtn.click(); input.focus();
        }
      });
    }
  }
  // ---------------------------------------------------------------- dropdown lists (11.6): <input data-choices="religion">
  // becomes a list the school admin can change (System → Dropdown lists), with "Other…" to type something new. The input
  // stays the value: a page's script reads and sets it as before, and the list follows.
  const OTHER = "__other__";
  function wireChoice(el, values) {
    el.setAttribute("data-ch-done", "1");
    const sel = document.createElement("select");
    sel.id = el.id + "-pick";
    const wrap = document.createElement("span");
    wrap.className = "ch-wrap";
    el.parentNode.insertBefore(wrap, el);
    wrap.appendChild(sel); wrap.appendChild(el);
    const label = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
    if (label) {
      if (!label.id) label.id = el.id + "-label";
      sel.setAttribute("aria-labelledby", label.id);
      label.addEventListener("click", function (e) { if (el.classList.contains("ch-off")) { e.preventDefault(); sel.focus(); } });
    }
    el.setAttribute("placeholder", "Type it here");
    function options(extra) {
      const list = values.slice();
      sel.innerHTML = '<option value="">Choose</option>' + list.map(function (v) { return "<option>" + escapeHtml(v) + "</option>"; }).join("") +
        '<option value="' + OTHER + '">Other…</option>';
      if (extra) sel.value = extra;
    }
    function sync(v) {
      v = (v || "").trim();
      const hit = values.find(function (x) { return x.toLowerCase() === v.toLowerCase(); });
      if (!v) { sel.value = ""; el.classList.add("ch-off"); }
      else if (hit) { sel.value = hit; el.classList.add("ch-off"); }
      else { sel.value = OTHER; el.classList.remove("ch-off"); }
    }
    options();
    Object.defineProperty(el, "value", {
      configurable: true,
      get: function () { return NATIVE.get.call(el); },
      set: function (v) { NATIVE.set.call(el, v == null ? "" : v); sync(NATIVE.get.call(el)); },
    });
    const focus = el.focus.bind(el);
    el.focus = function (o) { if (el.classList.contains("ch-off")) sel.focus(o); else focus(o); };
    sel.addEventListener("change", function () {
      if (sel.value === OTHER) { NATIVE.set.call(el, ""); el.classList.remove("ch-off"); focus(); }
      else { NATIVE.set.call(el, sel.value); el.classList.add("ch-off"); }
      el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const mirror = function () { sel.disabled = el.disabled; sel.required = el.required; };
    new MutationObserver(mirror).observe(el, { attributes: true, attributeFilter: ["disabled", "required"] });
    mirror();
    sync(NATIVE.get.call(el));
  }
  function escapeHtml(v) { const d = document.createElement("div"); d.textContent = v; return d.innerHTML; }
  function wireChoices(root) {
    const els = Array.prototype.slice.call((root || document).querySelectorAll("input[data-choices]:not([data-ch-done])"));
    if (!els.length) return Promise.resolve();
    const keys = Array.from(new Set(els.map(function (e) { return e.getAttribute("data-choices"); })));
    return api("/api/v1/choices?keys=" + keys.join(",")).then(function (r) {
      if (!r.ok) return;
      els.forEach(function (el) { const v = r.body.lists[el.getAttribute("data-choices")]; if (v) wireChoice(el, v); });
    });
  }
  window.School.choices = wireChoices;
  wireChoices(document);
  // the account menu at the top right closes when clicking elsewhere
  const um = document.querySelector(".user-menu");
  if (um) document.addEventListener("click", function (e) { if (um.open && !um.contains(e.target)) um.open = false; });
  const bar = document.getElementById("licence-bar");
  if (bar) api("/api/v1/licence/banner").then(function (r) {
    if (r.ok && r.body && r.body.banner) { bar.textContent = r.body.banner.text; bar.className = "licence-bar " + r.body.banner.tone; bar.hidden = false; }
  });
  // View as: leave the view, back to the school admin's own screens
  const vx = document.getElementById("va-exit");
  if (vx) vx.addEventListener("click", async function () { const r = await api("/api/v1/view-as/stop", { method: "POST" }); location.href = (r.ok && r.body.redirect) || "/home"; });
  ["sign-out", "sign-out-2"].forEach(function (id) {
    const out = document.getElementById(id);
    if (out) out.addEventListener("click", async function () { await api("/api/v1/auth/logout", { method: "POST" }); location.href = "/login"; });
  });
})();
