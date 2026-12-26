(function () {
  "use strict";
  // A section's monthly register over /api/v1/attendance/register.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const SHORT = { P: "P", A: "A", L: "L", V: "Lv", "": "" };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

  async function load() {
    if (!$("ar-section").value) return;
    const r = await S.api("/api/v1/attendance/register?section_id=" + $("ar-section").value + "&month=" + $("ar-month").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    $("ar-title").textContent = b.section + " · " + $("ar-month").selectedOptions[0].textContent;
    $("ar-sub").textContent = b.days.length + " school days; the roll call was taken on " + b.taken.length + " of them.";
    $("ar-empty").hidden = b.days.length > 0;
    $("ar-table").innerHTML = b.days.length ? "<thead><tr><th>Student</th>" + b.days.map(function (d) {
      const x = new Date(d + "T12:00:00");
      return '<th class="ar-d' + (b.taken.indexOf(d) < 0 ? " ar-miss" : "") + '" title="' + esc(S.dates.dmy(d)) + '">' + x.getDate() + "<small>" + "SMTWTFS"[x.getDay()] + "</small></th>";
    }).join("") + '<th class="num">Here</th><th class="num">Abs.</th><th class="num">%</th></tr></thead><tbody>' + b.rows.map(function (row) {
      return "<tr><th scope=\"row\"><a href=\"/students/" + row.id + "#attendance\">" + esc(row.name) + "</a><small>" + (row.roll_no ? "Roll " + row.roll_no : esc(row.admission_no)) + "</small></th>" +
        row.cells.map(function (c) { return '<td class="ar-c ar-' + (c || "x") + '">' + SHORT[c] + "</td>"; }).join("") +
        '<td class="num">' + row.present + '</td><td class="num">' + row.absent + '</td><td class="num"><b>' + (row.percent == null ? "-" : row.percent + "%") + "</b></td></tr>";
    }).join("") + "</tbody>" : "";
  }
  $("ar-section").addEventListener("change", function () { history.replaceState(null, "", "?section=" + $("ar-section").value + "&month=" + $("ar-month").value); load(); });
  $("ar-month").addEventListener("change", function () { history.replaceState(null, "", "?section=" + $("ar-section").value + "&month=" + $("ar-month").value); load(); });
  $("ar-print").addEventListener("click", function () { window.print(); });

  (async function start() {
    const r = await S.api("/api/v1/attendance/day");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    $("ar-section").innerHTML = r.body.sections.map(function (x) { return '<option value="' + x.id + '">' + esc(x.label + " · " + x.campus) + "</option>"; }).join("");
    const now = new Date(), opts = [];
    for (let i = 0; i < 12; i++) { const d = new Date(now.getFullYear(), now.getMonth() - i, 1); opts.push([d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0"), MONTHS[d.getMonth()] + " " + d.getFullYear()]); }
    $("ar-month").innerHTML = opts.map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("");
    const q = new URLSearchParams(location.search);
    if (q.get("section")) $("ar-section").value = q.get("section");
    if (q.get("month")) $("ar-month").value = q.get("month");
    load();
  })();
})();
