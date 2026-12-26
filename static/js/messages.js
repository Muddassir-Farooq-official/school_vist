(function () {
  "use strict";
  // The inbox, the notifications switch, and (for the office) sending a notice.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/messages";
  const TONE = { NOTICE: "cancelled", ABSENT: "dropped", FEE: "pending" };
  let page = 1, opts = null;

  function when(iso) { const d = new Date(iso); return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + ", " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }); }
  async function load(more) {
    const r = await S.api(API + "?page=" + page);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    const html = b.items.map(function (n) {
      return '<li class="ms-item' + (n.read ? "" : " unread") + '" id="' + n.id + '" data-id="' + n.id + '"><div class="ms-top"><span class="status-pill ' + (TONE[n.kind] || "") + '">' + esc(n.kind_label) + "</span>" +
        '<span class="ms-when">' + esc(when(n.at)) + "</span></div><strong>" + esc(n.title) + "</strong>" + (n.body ? '<p class="ms-body">' + esc(n.body).replace(/\n/g, "<br>") + "</p>" : "") +
        '<small class="hint">' + esc(n.from) + (b.can_write && n.pushed ? " · sent to " + n.pushed + (n.pushed === 1 ? " device" : " devices") : "") + "</small></li>";
    }).join("");
    if (more) $("ms-list").insertAdjacentHTML("beforeend", html); else $("ms-list").innerHTML = html;
    $("ms-empty").hidden = b.total > 0;
    $("ms-count").textContent = b.unread ? b.unread + " unread" : "";
    $("ms-pager").hidden = page * 30 >= b.total;
    const unread = b.items.filter(function (n) { return !n.read; }).map(function (n) { return n.id; });
    if (unread.length) setTimeout(function () { S.api(API + "/read", { method: "POST", json: { ids: unread } }); const c = document.getElementById("bell-count"); if (c) c.hidden = true; }, 1500);
    if (b.can_write && !opts) startWriting();
    if (location.hash) { const el = document.getElementById(location.hash.slice(1)); if (el) el.scrollIntoView({ block: "center" }); }
  }
  $("ms-more").addEventListener("click", function () { page += 1; load(true); });

  // ---------------------------------------------------------------- notifications on this device
  const TEXT = { unsupported: "This browser cannot show notifications. On an iPhone, add the portal to the Home Screen first (Share → Add to Home Screen), then open it from there.",
    blocked: "Notifications are blocked for this site. Allow them in the browser's site settings, then come back.",
    off: "Get a notification when your child is absent, when a fee is due, or when the school sends a notice.", on: "Notifications are on for this device." };
  async function pushState(st) {
    st = st || await S.push.state();
    $("ms-push-text").textContent = TEXT[st];
    $("ms-push-on").hidden = st !== "off"; $("ms-push-off").hidden = st !== "on"; $("ms-push-test").hidden = st !== "on";
  }
  $("ms-push-on").addEventListener("click", async function () { $("ms-push-on").disabled = true; const st = await S.push.enable(); $("ms-push-on").disabled = false; pushState(st); if (st === "on") S.toast("Notifications are on."); });
  $("ms-push-off").addEventListener("click", async function () { pushState(await S.push.disable()); });
  $("ms-push-test").addEventListener("click", async function () { const r = await S.api(API + "/devices/test", { method: "POST" }); S.toast(r.ok ? "Sent to " + r.body.devices + (r.body.devices === 1 ? " device." : " devices.") : "Not sent."); });

  // ---------------------------------------------------------------- writing (the office)
  async function startWriting() {
    const r = await S.api(API + "/options");
    if (!r.ok) return;
    opts = r.body;
    $("ms-write").hidden = false;
    $("mw-to").innerHTML = Object.keys(opts.audiences).map(function (k) { return '<option value="' + k + '">' + esc(opts.audiences[k]) + "</option>"; }).join("");
    onTo();
  }
  function onTo() {
    const to = $("mw-to").value, list = { CAMPUS: opts.campuses, CLASS: opts.classes, SECTION: opts.sections }[to];
    $("mw-target-box").hidden = !list; $("mw-adm-box").hidden = to !== "FAMILY";
    $("mw-target").required = !!list; $("mw-adm").required = to === "FAMILY";
    if (list) { $("mw-target").innerHTML = list.map(function (x) { return '<option value="' + x.id + '">' + esc(x.name) + "</option>"; }).join(""); $("mw-target-label").textContent = opts.audiences[to].replace(/^An? /, ""); }
    $("mw-staff-box").hidden = !(to === "SCHOOL" || to === "CAMPUS"); if ($("mw-staff-box").hidden) $("mw-staff").checked = false;
    S.form.marks($("ms-write"));
  }
  $("mw-to").addEventListener("change", onTo);
  $("mw-send").addEventListener("click", async function () {
    if (S.form.check($("ms-write"))) return;
    const body = { title: $("mw-title").value.trim(), body: $("mw-body").value, audience: $("mw-to").value, target_id: $("mw-target-box").hidden ? null : $("mw-target").value,
      admission_no: $("mw-adm").value.trim(), to_parents: $("mw-parents").checked, to_staff: $("mw-staff").checked };
    $("mw-send").disabled = true;
    const r = await S.api(API, { method: "POST", json: body });
    $("mw-send").disabled = false;
    if (!r.ok) { S.form.error($("mw-title"), S.message(r.body, "Not sent.")); return; }
    $("mw-title").value = ""; $("mw-body").value = "";
    $("mw-result").textContent = "Sent to " + r.body.people + (r.body.people === 1 ? " person" : " people") + (r.body.pushed ? ", " + r.body.pushed + " devices notified." : ".");
    page = 1; load();
  });

  pushState(); load();
})();
