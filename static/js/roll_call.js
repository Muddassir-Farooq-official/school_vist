(function () {
  "use strict";
  // The daily roll call: the day, the sections to take, and one section's students (present until tapped otherwise).
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/attendance";
  const MARKS = [["P", "Present"], ["A", "Absent"], ["L", "Late"], ["V", "Leave"]];
  const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  let day = null, sheet = null, marks = {}, dirty = false, asking = false;

  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function shift(n) { const d = new Date($("rc-on").value + "T12:00:00"); d.setDate(d.getDate() + n); $("rc-on").value = iso(d); go(); }
  function initials(n) { const p = (n || "").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }

  async function loadDay() {
    const r = await S.api(API + "/day?on=" + $("rc-on").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    day = r.body;
    const d = new Date(day.on + "T12:00:00");
    $("rc-dayname").textContent = DAYS[d.getDay()] + (day.on === day.today ? " · today" : "");
    $("rc-next").disabled = day.on >= day.today;
    $("rc-closed").hidden = !day.closed; $("rc-closed").textContent = day.closed ? "No roll call on this day: " + day.closed + "." : "";
    $("rc-sections").innerHTML = day.sections.map(function (x) {
      const a = x.marks.A || 0, l = x.marks.L || 0, v = x.marks.V || 0, here = (x.marks.P || 0) + l;
      return '<button type="button" class="rc-sec' + (x.taken ? " taken" : "") + '" data-sec="' + x.id + '"' + (day.closed || !x.students ? " disabled" : "") + ">" +
        "<span><strong>" + esc(x.label) + "</strong><small>" + esc(x.students + " students" + (x.class_teacher ? " · " + x.class_teacher : "")) + "</small></span>" +
        (x.taken ? '<span class="rc-sum"><span class="status-pill active">' + here + " here</span>" + (a ? '<span class="status-pill dropped">' + a + " absent</span>" : "") +
          (v ? '<span class="status-pill cancelled">' + v + " leave</span>" : "") + "</span>"
          : '<span class="status-pill pending">' + (day.closed ? "Closed" : "Not taken") + "</span>") + "</button>";
    }).join("");
    $("rc-none").hidden = day.sections.length > 0;
    $("rc-none-text").textContent = "You are not the class teacher of any section this session. A school admin chooses class teachers in Attendance → Holidays.";
  }

  async function openSheet(id) {
    const r = await S.api(API + "/sections/" + id + "?on=" + $("rc-on").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not open.")); return; }
    sheet = r.body; marks = {}; dirty = false;
    sheet.students.forEach(function (k) { marks[k.id] = k.mark; });
    $("rc-list").hidden = true; $("rc-sheet").hidden = false;
    $("rc-title").textContent = sheet.section.label;
    asking = !sheet.can_edit && sheet.can_ask;
    $("rc-sub").textContent = (sheet.taken ? "Taken" + (sheet.taken_by ? " by " + sheet.taken_by : "") + "." + (sheet.can_edit ? " You can change it." : "") : "Not taken yet.") +
      (sheet.can_edit ? "" : sheet.locked ? " This month's attendance is locked." : " This day can no longer be changed by a teacher.") +
      (asking ? " Mark the students as they should be and ask for a correction: the office approves it." : "") +
      (sheet.correction_waiting ? " A correction for this day is waiting for the office." : "");
    $("rc-ask").hidden = !asking; $("rc-reason").value = "";
    $("rc-save").textContent = asking ? "Ask for this correction" : "Save the roll call";
    drawKids(); window.scrollTo(0, 0);
  }
  function drawKids() {
    const ro = !sheet.can_edit && !asking;
    $("rc-kids").innerHTML = sheet.students.map(function (k) {
      return '<li class="rc-kid m-' + marks[k.id] + '"><span class="sd-avatar">' + (k.has_photo ? '<img alt="" loading="lazy" src="/api/v1/students/' + k.id + '/photo">' : esc(initials(k.name))) + "</span>" +
        '<span class="rc-who"><strong>' + esc(k.name) + "</strong><small>" + (k.roll_no ? "Roll no. " + k.roll_no + " · " : "") + esc(k.admission_no) + "</small></span>" +
        '<span class="rc-marks" role="radiogroup" aria-label="' + esc(k.name) + '">' + MARKS.map(function (m) {
          return '<button type="button" role="radio" aria-checked="' + (marks[k.id] === m[0]) + '" class="rc-m rc-' + m[0] + '" data-kid="' + k.id + '" data-m="' + m[0] + '"' + (ro ? " disabled" : "") + ">" +
            '<span class="rc-m-short">' + m[0].replace("V", "Lv") + '</span><span class="rc-m-long">' + m[1] + "</span></button>";
        }).join("") + "</span></li>";
    }).join("") || '<li class="empty-state">No students in this section.</li>';
    counts();
    $("rc-save").disabled = ro; $("rc-all").disabled = ro;
  }
  function counts() {
    const c = { P: 0, A: 0, L: 0, V: 0 };
    Object.keys(marks).forEach(function (k) { c[marks[k]] += 1; });
    $("rc-counts").innerHTML = "<b>" + (c.P + c.L) + "</b> here · <b>" + c.A + "</b> absent" + (c.L ? " · " + c.L + " late" : "") + (c.V ? " · " + c.V + " leave" : "");
  }
  $("rc-kids").addEventListener("click", function (e) {
    const b = e.target.closest("[data-kid]"); if (!b || b.disabled) return;
    const id = b.getAttribute("data-kid");
    marks[id] = marks[id] === b.getAttribute("data-m") ? "P" : b.getAttribute("data-m");    // tap again to go back to present
    dirty = true;
    const li = b.closest("li"); li.className = "rc-kid m-" + marks[id];
    li.querySelectorAll("[data-m]").forEach(function (x) { x.setAttribute("aria-checked", String(x.getAttribute("data-m") === marks[id])); });
    counts();
  });
  $("rc-all").addEventListener("click", function () { Object.keys(marks).forEach(function (k) { marks[k] = "P"; }); dirty = true; drawKids(); });
  $("rc-save").addEventListener("click", async function () {
    const send = {}; Object.keys(marks).forEach(function (k) { if (marks[k] !== "P") send[k] = marks[k]; });
    if (asking) {
      const reason = $("rc-reason").value.trim();
      if (reason.length < 3) { S.form.error($("rc-reason"), "Say what was wrong."); return; }
      const all = {}; Object.keys(marks).forEach(function (k) { all[k] = marks[k]; });
      const c = await S.api(API + "/corrections", { method: "POST", json: { section_id: sheet.section.id, on: $("rc-on").value, marks: all, reason: reason } });
      if (!c.ok) { S.toast(S.message(c.body, "Not sent.")); return; }
      dirty = false; S.toast("Correction sent for " + c.body.changes + " student(s). The office will approve it."); back(); return;
    }
    $("rc-save").disabled = true; $("rc-save").setAttribute("aria-busy", "true");
    const r = await S.api(API + "/sections/" + sheet.section.id, { method: "PUT", json: { on: $("rc-on").value, marks: send } });
    $("rc-save").disabled = false; $("rc-save").removeAttribute("aria-busy");
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    dirty = false; S.toast("Saved: " + (r.body.counts.P + r.body.counts.L) + " here, " + r.body.counts.A + " absent.");
    back();
  });
  function back() {
    if (dirty && !window.confirm("The roll call is not saved. Leave it?")) return;
    sheet = null; $("rc-sheet").hidden = true; $("rc-list").hidden = false; loadDay();
  }
  $("rc-back").addEventListener("click", back);
  $("rc-sections").addEventListener("click", function (e) { const b = e.target.closest("[data-sec]"); if (b && !b.disabled) openSheet(b.getAttribute("data-sec")); });
  function go() { if (sheet) { $("rc-sheet").hidden = true; $("rc-list").hidden = false; sheet = null; } loadDay(); history.replaceState(null, "", "?on=" + $("rc-on").value + location.hash); }
  $("rc-prev").addEventListener("click", function () { shift(-1); });
  $("rc-next").addEventListener("click", function () { shift(1); });
  $("rc-today").addEventListener("click", function () { $("rc-on").value = iso(new Date()); go(); });
  $("rc-on").addEventListener("change", function () { if (S.dates.ok($("rc-on")) && $("rc-on").value) go(); });
  window.addEventListener("beforeunload", function (e) { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

  // the Attendance hub's Needs attention opens a section's day here
  S.rollCall = { open: function (section, on) { $("rc-on").value = on; if (sheet) back(); loadDay().then(function () { openSheet(section); }); } };
  const q = new URLSearchParams(location.search);
  $("rc-on").value = q.get("on") || iso(new Date());
  loadDay().then(function () { if (q.get("section")) openSheet(q.get("section")); });
})();
