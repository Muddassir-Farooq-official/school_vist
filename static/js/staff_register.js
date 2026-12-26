(function () {
  "use strict";
  // The staff's month over /api/v1/staff-attendance/register.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const SHORT = { P: "P", A: "A", L: "L", V: "Lv", "?": "?", "-": "", "": "" };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  async function load() {
    const r = await S.api("/api/v1/staff-attendance/register?month=" + $("sr-month").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    $("sr-title").textContent = "Staff · " + $("sr-month").selectedOptions[0].textContent;
    $("sr-sub").textContent = b.people.length + " people";
    $("sr-table").innerHTML = "<thead><tr><th>Name</th>" + b.days.map(function (d) {
      const x = new Date(d + "T12:00:00");
      return '<th class="ar-d' + (b.off[d] ? " ar-off" : "") + '" title="' + esc(S.dates.dmy(d) + (b.off[d] ? " · " + b.off[d] : "")) + '">' + x.getDate() + "<small>" + "SMTWTFS"[x.getDay()] + "</small></th>";
    }).join("") + '<th class="num">Abs.</th><th class="num">Late</th><th class="num">Leave</th></tr></thead><tbody>' + b.people.map(function (p) {
      return '<tr><th scope="row"><a href="/staff/' + p.id + '">' + esc(p.name) + "</a><small>" + esc(p.code + (p.designation ? " · " + p.designation : "")) + "</small></th>" +
        p.days.map(function (c) { return '<td class="ar-c ar-' + (c === "-" ? "off" : c === "?" ? "q" : c || "x") + '">' + SHORT[c] + "</td>"; }).join("") +
        '<td class="num">' + p.absent + '</td><td class="num">' + p.late + '</td><td class="num">' + p.leave + "</td></tr>";
    }).join("") + "</tbody>";
  }
  $("sr-month").addEventListener("change", function () { history.replaceState(null, "", "?month=" + $("sr-month").value); load(); });
  $("sr-print").addEventListener("click", function () { window.print(); });
  const now = new Date(), opts = [];
  for (let i = 0; i < 12; i++) { const d = new Date(now.getFullYear(), now.getMonth() - i, 1); opts.push([d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0"), MONTHS[d.getMonth()] + " " + d.getFullYear()]); }
  $("sr-month").innerHTML = opts.map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("");
  const q = new URLSearchParams(location.search).get("month");
  if (q) $("sr-month").value = q;
  load();
})();
