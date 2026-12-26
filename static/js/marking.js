(function () {
  "use strict";
  // Admission test and interview marks, for examiners (their classes) and for school staff.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let items = [];
  function box(kind, row) {
    const total = row[kind + "_total"], val = row[kind + "_marks"];
    if (!total) return '<span class="hint">-</span>';
    return '<input type="number" min="0" max="' + total + '" step="0.5" inputmode="decimal" class="marks-input" data-kind="' + kind + '" value="' + (val == null ? "" : val) +
      '" aria-label="' + (kind === "test" ? "Entry test" : "Interview") + " marks of " + esc(row.full_name) + '"> <span class="hint">/ ' + total + "</span>";
  }
  function draw() {
    const c = $("mk-class").value;
    const rows = items.filter(function (x) { return !c || x["class"] === c; });
    $("mk-count").textContent = rows.length ? rows.length + " applicants" : "No applicants to mark (their forms must be complete first).";
    $("mk-rows").innerHTML = rows.map(function (x) {
      return '<tr data-id="' + x.id + '"><td data-label="App. no." class="nowrap">' + esc(x.application_no) + '</td><td data-label="Name">' + esc(x.full_name) + "</td>" +
        '<td data-label="Father">' + esc(x.father_name) + '</td><td data-label="Class">' + esc(x["class"]) + "</td>" +
        '<td data-label="Entry test">' + box("test", x) + '</td><td data-label="Interview">' + box("interview", x) + "</td></tr>";
    }).join("");
  }
  $("mk-class").addEventListener("change", draw);
  $("mk-rows").addEventListener("change", async function (e) {
    const tr = e.target.closest("tr[data-id]"); if (!tr) return;
    const val = function (k) { const el = tr.querySelector('[data-kind="' + k + '"]'); return el && el.value !== "" ? Number(el.value) : null; };
    const r = await S.api("/api/v1/admissions/applicants/" + tr.getAttribute("data-id") + "/marks", { method: "PUT", json: { test_marks: val("test"), interview_marks: val("interview") } });
    S.toast(r.ok ? "Saved." : S.message(r.body, "Not saved."));
    e.target.classList.toggle("bad-input", !r.ok);
  });
  (async function () {
    const r = await S.api("/api/v1/admissions/marking");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    items = r.body.items;
    const classes = Array.from(new Set(items.map(function (x) { return x["class"]; })));
    $("mk-class").insertAdjacentHTML("beforeend", classes.map(function (c) { return '<option value="' + esc(c) + '">' + esc(c) + "</option>"; }).join(""));
    draw();
  })();
})();
