(function () {
  "use strict";
  // Subject teachers: choose a section, then a teacher for each of its subjects.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  async function load() {
    const r = await S.api("/api/v1/teaching?section_id=" + $("tg-section").value);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body, ro = !b.can_change;
    const opts = '<option value="">Nobody yet</option>' + b.teachers.map(function (t) { return '<option value="' + t.id + '">' + esc(t.name) + "</option>"; }).join("");
    const ct = b.teachers.find(function (t) { return t.id === b.class_teacher_id; });
    $("tg-ct").textContent = ct ? "Class teacher: " + ct.name + " (can also enter every subject's marks)." : "No class teacher yet (Attendance setup).";
    $("tg-rows").innerHTML = b.subjects.map(function (s) {
      return "<tr><td><b>" + esc(s.name) + '</b></td><td><select data-sub="' + s.id + '"' + (ro ? " disabled" : "") + ' aria-label="Teacher of ' + esc(s.name) + '">' + opts + "</select></td></tr>";
    }).join("") || '<tr><td colspan="2" class="empty-state">This class has no subjects yet (School setup → Subjects).</td></tr>';
    b.subjects.forEach(function (s) { document.querySelector('[data-sub="' + s.id + '"]').value = s.teacher_id || ""; });
  }
  $("tg-rows").addEventListener("change", async function (e) {
    const sel = e.target.closest("[data-sub]"); if (!sel) return;
    const r = await S.api("/api/v1/teaching", { method: "PUT", json: { section_id: $("tg-section").value, subject_id: sel.getAttribute("data-sub"), teacher_id: sel.value || null } });
    S.toast(r.ok ? "Saved." : S.message(r.body, "Not saved."));
  });
  $("tg-section").addEventListener("change", load);
  (async function () {
    const r = await S.api("/api/v1/attendance/setup");
    if (!r.ok) return;
    $("tg-section").innerHTML = r.body.sections.map(function (s) { return '<option value="' + s.id + '">' + esc(s.label + " · " + s.campus) + "</option>"; }).join("");
    if (r.body.sections.length) load();
  })();
})();
