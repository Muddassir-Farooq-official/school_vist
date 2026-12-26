(function () {
  "use strict";
  // Entering an exam's marks: the papers this person marks, then one section's students (saved box by box).
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let sheet = null, cur = null;

  async function loadExams() {
    const r = await S.api("/api/v1/exams");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const ex = r.body.exams;
    $("em-exam").innerHTML = ex.map(function (e) { return '<option value="' + e.id + '">' + esc(e.name + " · " + e.state_label) + "</option>"; }).join("");
    const want = new URLSearchParams(location.search).get("exam");
    if (want) $("em-exam").value = want;
    if (!ex.length) { $("em-none").hidden = false; $("em-none").textContent = "No exams are open for marks yet."; return; }
    loadPapers();
  }
  async function loadPapers() {
    const r = await S.api("/api/v1/exams/" + $("em-exam").value + "/to-mark");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    cur = r.body;
    $("em-closed").hidden = cur.open; $("em-closed").textContent = cur.exam.state === "PUBLISHED" ? "The results are out: marks can no longer be changed." : "This exam is not open for marks yet.";
    $("em-papers").innerHTML = cur.papers.map(function (p) {
      const done = p.entered >= p.students;
      return '<button type="button" class="rc-sec' + (done ? " taken" : "") + '" data-paper="' + p.paper_id + '" data-section="' + p.section_id + '"><span><strong>' + esc(p.subject) + "</strong><small>" + esc(p.section + " · out of " + p.total) + "</small></span>" +
        '<span class="status-pill ' + (done ? "active" : p.entered ? "pending" : "") + '">' + p.entered + " of " + p.students + "</span></button>";
    }).join("");
    $("em-none").hidden = cur.papers.length > 0;
  }
  async function openSheet(paper, section) {
    const r = await S.api("/api/v1/exams/papers/" + paper + "/sections/" + section);
    if (!r.ok) { S.toast(S.message(r.body, "Could not open.")); return; }
    sheet = r.body; sheet.paper = paper; sheet.section_id = section;
    $("em-list").hidden = true; $("em-sheet").hidden = false;
    $("em-title").textContent = sheet.subject + " · " + sheet.section;
    $("em-sub").textContent = sheet.exam + " · out of " + sheet.total + ", pass " + sheet.pass + (sheet.open ? "" : " · closed for marks");
    $("em-rows").innerHTML = sheet.students.map(function (k) {
      return '<tr data-kid="' + k.id + '"><td>' + (k.roll_no || "") + "</td><td><b>" + esc(k.name) + "</b><small class=\"ch-arr\">" + esc(k.admission_no) + "</small></td>" +
        '<td><input type="number" class="marks-input" min="0" max="' + sheet.total + '" step="0.5" inputmode="decimal" value="' + (k.marks == null ? "" : k.marks) + '"' + (k.absent || !sheet.open ? " disabled" : "") + ' aria-label="Marks of ' + esc(k.name) + '"></td>' +
        '<td><input type="checkbox"' + (k.absent ? " checked" : "") + (sheet.open ? "" : " disabled") + ' aria-label="' + esc(k.name) + ' was absent"></td><td class="em-state"></td></tr>';
    }).join("");
    window.scrollTo(0, 0);
  }
  async function saveRow(tr) {
    const box = tr.querySelector('input[type="number"]'), ab = tr.querySelector('input[type="checkbox"]'), st = tr.querySelector(".em-state");
    const v = box.value === "" ? null : Number(box.value);
    if (v != null && (v < 0 || v > sheet.total)) { st.textContent = "Out of " + sheet.total; st.className = "em-state bad"; box.setAttribute("aria-invalid", "true"); return; }
    box.removeAttribute("aria-invalid");
    const m = {}; m[tr.getAttribute("data-kid")] = { marks: ab.checked ? null : v, absent: ab.checked };
    const r = await S.api("/api/v1/exams/papers/" + sheet.paper + "/sections/" + sheet.section_id, { method: "PUT", json: { marks: m } });
    st.textContent = r.ok ? "Saved" : S.message(r.body, "Not saved"); st.className = "em-state " + (r.ok ? "ok" : "bad");
  }
  $("em-rows").addEventListener("change", function (e) {
    const tr = e.target.closest("tr[data-kid]"); if (!tr) return;
    if (e.target.type === "checkbox") { const box = tr.querySelector('input[type="number"]'); box.disabled = e.target.checked; if (e.target.checked) box.value = ""; }
    saveRow(tr);
  });
  $("em-rows").addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.target.type !== "number") return;
    e.preventDefault();
    const next = e.target.closest("tr").nextElementSibling;
    if (next) next.querySelector('input[type="number"]').focus(); else e.target.blur();
  });
  $("em-back").addEventListener("click", function () { $("em-sheet").hidden = true; $("em-list").hidden = false; loadPapers(); });
  $("em-papers").addEventListener("click", function (e) { const b = e.target.closest("[data-paper]"); if (b) openSheet(b.getAttribute("data-paper"), b.getAttribute("data-section")); });
  $("em-exam").addEventListener("change", loadPapers);
  loadExams();
})();
