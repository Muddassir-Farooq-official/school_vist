(function () {
  "use strict";
  // Admission settings (school admins): each class's test and interview, examiners, and the Class 11 seats.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/admissions/settings";
  let data = null;
  async function load() {
    const r = await S.api(API + ($("as-session").value ? "?session_id=" + $("as-session").value : ""));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    data = r.body;
    if (!$("as-session").options.length) {
      $("as-session").innerHTML = data.sessions.map(function (s) { return '<option value="' + s.id + '">' + esc(s.name + (s.current ? " (current)" : " (next)")) + "</option>"; }).join("");
      $("as-session").value = data.session_id;
    }
    $("as-classes").innerHTML = data.classes.map(function (c) {
      return '<div class="item" data-class="' + c.id + '"><div class="item-head"><strong>' + esc(c.name) + "</strong>" + (c.merit ? '<span class="pill step-form">Merit list</span>' : "") + "</div>" +
        '<div class="grid3"><div><label>Entry test out of</label><input type="number" min="1" data-k="test_total" value="' + (c.test_total || "") + '" placeholder="No test"></div>' +
        '<div><label>Interview out of</label><input type="number" min="1" data-k="interview_total" value="' + (c.interview_total || "") + '" placeholder="No interview"></div>' +
        '<div><label>Test day and time</label><input maxlength="80" data-k="test_when" value="' + esc(c.test_when) + '" placeholder="e.g. Sat 4 Apr, 9:00 AM"></div>' +
        '<div><label>Test place</label><input maxlength="120" data-k="test_place" value="' + esc(c.test_place) + '" placeholder="e.g. Main hall"></div></div>' +
        "<label>Examiners</label><div class=\"checks\">" + (data.teachers.map(function (t) {
          return '<label class="check"><input type="checkbox" data-examiner="' + t.id + '"' + (c.examiner_ids.indexOf(t.id) >= 0 ? " checked" : "") + "> " + esc(t.name) + "</label>";
        }).join("") || '<span class="hint">No teachers yet.</span>') + "</div>" +
        '<button type="button" class="btn small" data-save>Save</button></div>';
    }).join("") || '<p class="hint">No classes yet (School setup).</p>';
    $("as-seats-card").hidden = !data.seats.length;
    $("as-seats").innerHTML = data.seats.map(function (s) {
      return '<tr data-campus="' + s.campus_id + '" data-group="' + s.group_id + '"><td data-label="Campus">' + esc(s.campus) + '</td><td data-label="Group">' + esc(s.group) + "</td>" +
        '<td data-label="Seats"><input type="number" min="0" class="marks-input" value="' + s.seats + '"></td><td><button type="button" class="btn small" data-seats>Save</button></td></tr>';
    }).join("");
  }
  $("as-session").addEventListener("change", load);
  $("as-classes").addEventListener("click", async function (e) {
    if (!e.target.closest("[data-save]")) return;
    const box = e.target.closest("[data-class]");
    const v = function (k) { return box.querySelector('[data-k="' + k + '"]').value.trim(); };
    const body = { session_id: $("as-session").value, class_id: box.getAttribute("data-class"), test_total: v("test_total") ? Number(v("test_total")) : null,
      interview_total: v("interview_total") ? Number(v("interview_total")) : null, test_when: v("test_when"), test_place: v("test_place"),
      examiner_ids: Array.prototype.map.call(box.querySelectorAll("[data-examiner]:checked"), function (x) { return x.getAttribute("data-examiner"); }) };
    const r = await S.api(API + "/classes", { method: "PUT", json: body });
    S.toast(r.ok ? "Saved." : S.message(r.body, "Not saved.")); if (r.ok) load();
  });
  $("as-seats").addEventListener("click", async function (e) {
    if (!e.target.closest("[data-seats]")) return;
    const tr = e.target.closest("tr");
    const r = await S.api(API + "/seats", { method: "PUT", json: { session_id: $("as-session").value, campus_id: tr.getAttribute("data-campus"),
      group_id: tr.getAttribute("data-group"), seats: Number(tr.querySelector("input").value || 0) } });
    S.toast(r.ok ? "Seats saved." : S.message(r.body, "Not saved."));
  });
  load();
})();
