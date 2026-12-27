(function () {
  "use strict";
  // The Attendance hub's own tabs (as in vist_lms): Needs attention, Correction requests, Teachers, Lock the month.
  // Mark attendance, Registers and Holidays & class teachers are roll_call.js, attendance_register.js and attendance_setup.js.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/attendance";
  const OFFICE = !!$("ah").getAttribute("data-office");
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const loaded = {};
  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function day(s) { const d = new Date(s + "T12:00:00"); return DAYS[d.getDay()] + " " + S.dates.dmy(s); }
  function monthName(m) { const p = m.split("-"); return MONTHS[Number(p[1]) - 1] + " " + p[0]; }
  function count(id, n) { const el = $(id); if (el) el.textContent = n ? String(n) : ""; }

  // ---------------------------------------------------------------- needs attention
  async function attention() {
    const r = await S.api(API + "/attention");
    if (!r.ok) return;
    const b = r.body;
    count("ah-attn-count", b.total);
    $("ah-attn-empty").hidden = b.items.length > 0;
    $("ah-attn-cap").hidden = b.total <= b.items.length;
    $("ah-attn-cap").textContent = "Showing the oldest " + b.items.length + " of " + b.total + ". Mark these first, or add a holiday for a day the school was closed.";
    $("ah-attn").innerHTML = b.items.map(function (x) {
      return '<tr><td class="st-title">' + esc(day(x.on)) + "</td><td>" + esc(x.section) + "</td><td>" + esc(x.class_teacher || "No class teacher") + "</td>" +
        '<td class="st-actions">' + (x.locked ? '<span class="status-pill">Month locked</span>' : '<button type="button" class="role-btn small-btn" data-mark="' + x.section_id + '" data-on="' + x.on + '">Mark now</button>') + "</td></tr>";
    }).join("");
  }
  if (OFFICE) {
    $("ah-attn").addEventListener("click", function (e) {
      const b = e.target.closest("[data-mark]"); if (!b) return;
      S.tab("mark");
      S.rollCall.open(b.getAttribute("data-mark"), b.getAttribute("data-on"));
    });
  }

  // ---------------------------------------------------------------- correction requests
  let corr = null;
  async function corrections() {
    const r = await S.api(API + "/corrections?state=" + $("ah-corr-state").value);
    if (!r.ok) return;
    corr = r.body;
    count("ah-corr-count", corr.waiting);
    $("ah-corr-empty").hidden = corr.items.length > 0;
    $("ah-corr").innerHTML = corr.items.map(function (x) {
      const ch = x.changes.map(function (c) { return esc(c.name) + ": " + esc(corr.labels[c.was]) + " &rarr; <b>" + esc(corr.labels[c.mark]) + "</b>"; }).join("<br>");
      const act = x.state !== "PENDING" ? '<span class="status-pill ' + (x.state === "APPROVED" ? "active" : "dropped") + '">' + esc(corr.states[x.state]) + "</span>" +
        (x.note ? "<small>" + esc(x.note) + "</small>" : "") : corr.can_decide ? '<button type="button" class="role-btn small-btn" data-yes="' + x.id + '">Approve</button> ' +
        '<button type="button" class="btn small" data-no="' + x.id + '">Turn down</button>' : '<span class="status-pill pending">Waiting</span>';
      return '<tr><td class="st-title">' + esc(day(x.on)) + "</td><td>" + esc(x.section) + "</td><td>" + ch + "</td><td>" + esc(x.reason) + "</td><td>" + esc(x.asked_by) +
        "<small>" + esc(S.dates.dmy(x.asked_at.slice(0, 10))) + '</small></td><td class="st-actions">' + act + "</td></tr>";
    }).join("");
  }
  $("ah-corr-state").addEventListener("change", corrections);
  $("ah-corr").addEventListener("click", async function (e) {
    const yes = e.target.closest("[data-yes]"), no = e.target.closest("[data-no]");
    if (!yes && !no) return;
    let note = "";
    if (no) { note = window.prompt("Why is it turned down? The teacher sees this.") || ""; if (!note.trim()) return; }
    const r = await S.api(API + "/corrections/" + (yes || no).getAttribute(yes ? "data-yes" : "data-no") + "/decide", { method: "POST", json: { approve: !!yes, note: note } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(yes ? "Approved: the marks are changed." : "Turned down."); corrections();
  });

  // ---------------------------------------------------------------- teachers
  async function teachersDay() {
    const r = await S.api(API + "/teachers?on=" + $("ah-t-day").value);
    if (!r.ok) return;
    const b = r.body;
    $("ah-t-closed").hidden = !b.closed; $("ah-t-closed").textContent = b.closed ? "No roll call on this day: " + b.closed + "." : "";
    $("ah-t-next").disabled = $("ah-t-day").value >= iso(new Date());
    $("ah-t-rows").innerHTML = b.sections.map(function (x) {
      const st = b.closed ? '<span class="sd-dim">-</span>' : !x.taken ? '<span class="status-pill dropped">Not taken</span>' : x.on_time ? '<span class="status-pill active">On time</span>' : '<span class="status-pill pending">Late</span>';
      return '<tr><td class="st-title">' + esc(x.section) + "</td><td>" + esc(x.class_teacher || "No class teacher") + "</td><td>" + st + "</td><td>" + esc(x.taken_by || "") +
        (x.at ? "<small>" + esc(S.dates.dmy(x.at.slice(0, 10)) + " " + x.at.slice(11, 16)) + "</small>" : "") + "</td></tr>";
    }).join("");
  }
  async function punctuality() {
    const r = await S.api(API + "/teachers?start=" + $("ah-p-from").value + "&end=" + $("ah-p-to").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const p = r.body.punctuality;
    $("ah-p-empty").hidden = p.length > 0;
    $("ah-p-rows").innerHTML = p.map(function (x) {
      const tone = x.percent == null ? "" : x.percent >= 90 ? "active" : x.percent >= 70 ? "pending" : "dropped";
      return '<tr><td class="st-title">' + esc(x.name) + '</td><td class="num">' + x.due + '</td><td class="num">' + x.on_time + '</td><td class="num">' + x.late + '</td><td class="num">' + x.never +
        '</td><td class="num">' + (x.percent == null ? "-" : '<span class="status-pill ' + tone + '">' + x.percent + "%</span>") + "</td></tr>";
    }).join("");
  }
  function shiftT(n) { const d = new Date($("ah-t-day").value + "T12:00:00"); d.setDate(d.getDate() + n); $("ah-t-day").value = iso(d); teachersDay(); }
  if (OFFICE) {
    $("ah-t-prev").addEventListener("click", function () { shiftT(-1); });
    $("ah-t-next").addEventListener("click", function () { shiftT(1); });
    $("ah-t-today").addEventListener("click", function () { $("ah-t-day").value = iso(new Date()); teachersDay(); });
    $("ah-t-day").addEventListener("change", function () { if ($("ah-t-day").value) teachersDay(); });
    $("ah-p-load").addEventListener("click", punctuality);
  }

  // ---------------------------------------------------------------- lock the month
  async function locks() {
    const r = await S.api(API + "/locks");
    if (!r.ok) return;
    const b = r.body;
    $("ah-locks").innerHTML = b.months.slice().reverse().map(function (m) {
      const act = !b.can_change ? "" : m.locked ? '<button type="button" class="btn small" data-unlock="' + m.month + '">Unlock</button>' :
        m.past ? '<button type="button" class="role-btn small-btn" data-lock="' + m.month + '">Lock</button>' : '<span class="hint">Locks after it ends</span>';
      return '<tr><td class="st-title">' + esc(monthName(m.month)) + "</td><td>" + (m.locked ? '<span class="status-pill active">Locked</span><small>' + esc(m.locked_by + " · " + S.dates.dmy(m.locked_at.slice(0, 10))) + "</small>"
        : '<span class="status-pill pending">Open</span>') + "</td><td>" + (m.waiting ? '<span class="status-pill pending">' + m.waiting + " waiting</span>" : "-") + '</td><td class="st-actions">' + act + "</td></tr>";
    }).join("");
  }
  if (OFFICE) {
    $("ah-locks").addEventListener("click", async function (e) {
      const l = e.target.closest("[data-lock]"), u = e.target.closest("[data-unlock]");
      if (!l && !u) return;
      const m = (l || u).getAttribute(l ? "data-lock" : "data-unlock");
      if (l && !window.confirm("Lock " + monthName(m) + "? Nobody can change its roll calls; teachers ask for corrections.")) return;
      const r = await S.api(API + "/locks" + (u ? "/" + m : ""), { method: l ? "POST" : "DELETE", json: l ? { month: m } : undefined });
      if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
      S.toast(l ? "Locked." : "Unlocked."); locks();
    });
  }

  // ---------------------------------------------------------------- load each tab the first time it is shown
  const LOAD = { attention: attention, corrections: corrections, teachers: function () { teachersDay(); punctuality(); }, lock: locks };
  function onTab(name) { if (LOAD[name] && !loaded[name]) { loaded[name] = true; LOAD[name](); } }
  document.addEventListener("school:tab", function (e) { onTab(e.detail); });
  if (OFFICE) {
    const t = new Date(), f = new Date(); f.setDate(f.getDate() - 30);
    $("ah-t-day").value = iso(t); $("ah-p-to").value = iso(t); $("ah-p-from").value = iso(f);
    attention(); loaded.attention = true;
  }
  corrections(); loaded.corrections = true;                     // the tab shows how many are waiting
  const open = document.querySelector("[data-auto-tabs] .portal-tab.active");
  if (open) onTab(open.getAttribute("data-tab"));
})();
