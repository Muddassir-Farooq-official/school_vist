(function () {
  "use strict";
  // The Class 11 merit list for one group at one campus (/api/v1/admissions/merit).
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let opts = null;
  function fill(sel, items) { sel.innerHTML = items.map(function (i) { return '<option value="' + esc(i.id) + '">' + esc(i.name) + "</option>"; }).join(""); }
  function pct(v) { return v == null ? "-" : v + "%"; }
  async function load() {
    if (!$("mr-group").value) { $("mr-title").textContent = "No Class 11 groups yet (School setup)."; return; }
    const p = new URLSearchParams({ session_id: $("mr-session").value, campus_id: $("mr-campus").value, group_id: $("mr-group").value });
    const r = await S.api("/api/v1/admissions/merit?" + p.toString());
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the merit list.")); return; }
    const m = r.body;
    $("mr-title").textContent = m["class"] + " " + m.group + " · " + $("mr-campus").selectedOptions[0].textContent + " · " + $("mr-session").selectedOptions[0].textContent;
    $("mr-meta").textContent = m.seats + " seats · " + m.admitted + " admitted · " + m.ranked.length + " on the list";
    $("mr-rows").innerHTML = m.ranked.map(function (x) {
      return '<tr class="' + (x.rank === m.seats ? "cut" : "") + '"><td data-label="Rank"><b>' + x.rank + "</b></td>" +
        '<td data-label="App. no." class="nowrap"><a href="/admissions/' + x.id + '">' + esc(x.application_no) + '</a></td><td data-label="Name" class="st-title">' + esc(x.full_name) + "</td>" +
        '<td data-label="Father">' + esc(x.father_name) + '</td><td data-label="Matric">' + esc(x.matric) + " (" + pct(x.matric_percent) + ")</td>" +
        '<td data-label="Test">' + pct(x.test_percent) + '</td><td data-label="Interview">' + pct(x.interview_percent) + "</td>" +
        '<td data-label="Score"><b>' + x.merit_score + "</b></td>" +
        '<td data-label="">' + (x.step === "ADMITTED" ? '<span class="pill step-admitted">Admitted</span>' : x.within_seats ? '<span class="pill step-form">Offered a seat</span>' : '<span class="pill">Waiting</span>') + "</td></tr>";
    }).join("") || '<tr><td colspan="9" class="hint">No one is ranked yet: marks are needed for every candidate.</td></tr>';
    $("mr-others-title").hidden = !m.not_ranked.length;
    $("mr-others").innerHTML = m.not_ranked.map(function (x) {
      return '<tr><td data-label="App. no." class="nowrap"><a href="/admissions/' + x.id + '">' + esc(x.application_no) + '</a></td><td data-label="Name">' + esc(x.full_name) + '</td><td data-label="Why">' + esc(x.why) + "</td></tr>";
    }).join("");
  }
  ["mr-session", "mr-campus", "mr-group"].forEach(function (id) { $(id).addEventListener("change", load); });
  $("mr-print").addEventListener("click", function () { window.print(); });
  (async function () {
    const r = await S.api("/api/v1/admissions/options");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    opts = r.body;
    fill($("mr-session"), opts.sessions.map(function (s) { return { id: s.id, name: s.name }; }));
    fill($("mr-campus"), opts.campuses);
    const groups = [];
    opts.classes.filter(function (c) { return c.merit; }).forEach(function (c) { c.groups.forEach(function (g) { groups.push({ id: g.id, name: c.name + " " + g.name }); }); });
    fill($("mr-group"), groups);
    load();
  })();
})();
