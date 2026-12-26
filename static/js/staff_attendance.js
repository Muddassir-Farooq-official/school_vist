(function () {
  "use strict";
  // The day's staff attendance over /api/v1/staff-attendance/day.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const MARKS = [["P", "Present"], ["A", "Absent"], ["L", "Late"], ["V", "Leave"]];
  let day = null, marks = {}, dirty = false;
  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function ini(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  function shift(n) { const d = new Date($("sa-on").value + "T12:00:00"); d.setDate(d.getDate() + n); $("sa-on").value = iso(d); go(); }
  function counts() {
    const c = { P: 0, A: 0, L: 0, V: 0 };
    Object.keys(marks).forEach(function (k) { c[marks[k]] += 1; });
    $("sa-counts").innerHTML = "<b>" + (c.P + c.L) + "</b> here · <b>" + c.A + "</b> absent" + (c.L ? " · " + c.L + " late" : "") + (c.V ? " · " + c.V + " leave" : "");
  }
  function draw() {
    const ro = !!day.closed;
    $("sa-people").innerHTML = day.people.map(function (p) {
      return '<li class="rc-kid m-' + marks[p.id] + '"><span class="sd-avatar">' + esc(ini(p.name)) + "</span>" +
        '<span class="rc-who"><strong>' + esc(p.name) + "</strong><small>" + esc(p.code + (p.designation ? " · " + p.designation : "") + (p.campus ? " · " + p.campus : "")) + "</small></span>" +
        '<span class="rc-marks" role="radiogroup" aria-label="' + esc(p.name) + '">' + MARKS.map(function (m) {
          return '<button type="button" role="radio" aria-checked="' + (marks[p.id] === m[0]) + '" class="rc-m rc-' + m[0] + '" data-p="' + p.id + '" data-m="' + m[0] + '"' + (ro ? " disabled" : "") + ">" +
            '<span class="rc-m-short">' + m[0].replace("V", "Lv") + '</span><span class="rc-m-long">' + m[1] + "</span></button>";
        }).join("") + "</span></li>";
    }).join("") || '<li class="empty-state">No staff on this day.</li>';
    $("sa-save").disabled = ro; $("sa-all").disabled = ro;
    counts();
  }
  async function go() {
    if (dirty && !window.confirm("Leave without saving this day?")) return;
    dirty = false;
    const r = await S.api("/api/v1/staff-attendance/day?on=" + $("sa-on").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    day = r.body;
    const d = new Date(day.on + "T12:00:00");
    $("sa-dayname").textContent = DAYS[d.getDay()] + (day.on === day.today ? " · today" : "");
    $("sa-next").disabled = day.on >= day.today;
    $("sa-closed").hidden = !day.closed; $("sa-closed").textContent = day.closed ? "The school is closed on this day: " + day.closed + "." : "";
    $("sa-sub").textContent = day.taken ? "Taken" + (day.taken_by ? " by " + day.taken_by : "") + ". You can change it." : day.closed ? "" : "Not taken yet.";
    marks = {}; day.people.forEach(function (p) { marks[p.id] = p.mark; });
    draw();
  }
  $("sa-people").addEventListener("click", function (e) {
    const b = e.target.closest("[data-m]"); if (!b || b.disabled) return;
    const id = b.getAttribute("data-p"), m = b.getAttribute("data-m");
    marks[id] = marks[id] === m && m !== "P" ? "P" : m; dirty = true;
    const li = b.closest("li"); li.className = "rc-kid m-" + marks[id];
    li.querySelectorAll("[data-m]").forEach(function (x) { x.setAttribute("aria-checked", String(x.getAttribute("data-m") === marks[id])); });
    counts();
  });
  $("sa-all").addEventListener("click", function () { Object.keys(marks).forEach(function (k) { marks[k] = "P"; }); dirty = true; draw(); });
  $("sa-save").addEventListener("click", async function () {
    $("sa-save").disabled = true;
    const r = await S.api("/api/v1/staff-attendance/day", { method: "PUT", json: { on: day.on, marks: day.people.map(function (p) { return { user_id: p.id, mark: marks[p.id] }; }) } });
    $("sa-save").disabled = false;
    if (!r.ok) { S.showError(S.message(r.body, "Not saved.")); return; }
    dirty = false; S.toast("Saved."); go();
  });
  $("sa-prev").addEventListener("click", function () { shift(-1); });
  $("sa-next").addEventListener("click", function () { shift(1); });
  $("sa-today").addEventListener("click", function () { $("sa-on").value = iso(new Date()); go(); });
  $("sa-on").addEventListener("change", function () { if ($("sa-on").value) go(); });
  window.addEventListener("beforeunload", function (e) { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
  $("sa-on").value = iso(new Date());
  go();
})();
