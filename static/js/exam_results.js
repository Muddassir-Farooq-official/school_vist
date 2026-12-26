(function () {
  "use strict";
  // A section's results: subjects across, total, %, grade, position; the class teacher's remark on each.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const EXAM = $("er").getAttribute("data-exam"), SEC = new URLSearchParams(location.search).get("section");
  function nth(n) { const t = n % 100, e = n % 10; return n + (t > 10 && t < 14 ? "th" : e === 1 ? "st" : e === 2 ? "nd" : e === 3 ? "rd" : "th"); }
  (async function () {
    const r = await S.api("/api/v1/exams/" + EXAM + "/results?section_id=" + SEC);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    $("er-title").textContent = b.exam.name + " · " + b.section;
    $("er-sub").textContent = b.passed + " of " + b.students + " passed · " + b.exam.state_label;
    $("er-table").innerHTML = "<thead><tr><th>Pos.</th><th>Student</th>" + b.subjects.map(function (s) { return '<th class="num">' + esc(s.name) + "<small>/" + s.total + "</small></th>"; }).join("") +
      '<th class="num">Total</th><th class="num">%</th><th>Grade</th><th>Result</th>' + (b.is_class_teacher ? "<th>Remark</th>" : "") + "</tr></thead><tbody>" +
      b.rows.slice().sort(function (x, y) { return (x.position || 999) - (y.position || 999) || (y.percent || 0) - (x.percent || 0); }).map(function (row) {
        return "<tr><td><b>" + (row.position ? nth(row.position) : "-") + '</b></td><td><a href="/report-card/' + EXAM + "/" + row.id + '"><b>' + esc(row.name) + "</b></a><small class=\"ch-arr\">" + esc(row.admission_no) + "</small></td>" +
          row.cells.map(function (c) { return '<td class="num' + (c.marks != null && !c.passed ? " er-fail" : "") + '">' + (c.absent ? "Abs" : c.marks == null ? '<span class="sd-dim">–</span>' : c.marks) + "</td>"; }).join("") +
          '<td class="num">' + row.obtained + "/" + row.total + '</td><td class="num"><b>' + (row.percent == null ? "-" : row.percent) + "</b></td><td>" + esc(row.grade) + '</td><td><span class="status-pill ' +
          (row.result === "Pass" ? "active" : row.result === "Fail" ? "dropped" : "pending") + '">' + esc(row.result) + "</span></td>" +
          (b.is_class_teacher ? '<td><input class="er-remark" data-kid="' + row.id + '" maxlength="300" value="' + esc(row.remark) + '" placeholder="e.g. Hard working; needs to read more"></td>' : "") + "</tr>";
      }).join("") + "</tbody>";
  })();
  document.addEventListener("change", async function (e) {
    const box = e.target.closest(".er-remark"); if (!box) return;
    const r = await S.api("/api/v1/exams/" + EXAM + "/remarks/" + box.getAttribute("data-kid"), { method: "PUT", json: { text: box.value } });
    S.toast(r.ok ? "Remark saved." : S.message(r.body, "Not saved."));
  });
  $("er-cards").addEventListener("click", function () { location.href = "/report-card/" + EXAM + "?section=" + SEC; });
})();
