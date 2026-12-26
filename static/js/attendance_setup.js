(function () {
  "use strict";
  // Class teachers and holidays over /api/v1/attendance.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/attendance";
  let data = null;

  function days(a, b) { return Math.round((new Date(b) - new Date(a)) / 86400000) + 1; }
  async function load() {
    const r = await S.api(API + "/setup");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    data = r.body;
    const ro = !data.can_change;
    $("as-readonly").hidden = !ro; $("as-add").hidden = ro;
    const opts = '<option value="">Nobody (the office takes it)</option>' + data.teachers.map(function (t) { return '<option value="' + t.id + '">' + esc(t.name + " (" + t.username + ")") + "</option>"; }).join("");
    $("as-rows").innerHTML = data.sections.map(function (s) {
      return "<tr><td><b>" + esc(s.label) + "</b></td><td>" + esc(s.campus) + '</td><td><select data-sec="' + s.id + '" aria-label="Class teacher of ' + esc(s.label) + '"' + (ro ? " disabled" : "") + ">" + opts + "</select></td></tr>";
    }).join("") || '<tr><td colspan="3" class="empty-state">No sections in the current session yet (School setup).</td></tr>';
    data.sections.forEach(function (s) { const el = document.querySelector('[data-sec="' + s.id + '"]'); if (el) el.value = s.class_teacher_id || ""; });
    $("as-hols").innerHTML = data.holidays.map(function (h) {
      return "<tr><td><b>" + esc(h.name) + "</b></td><td>" + esc(S.dates.dmy(h.starts_on)) + "</td><td>" + esc(S.dates.dmy(h.ends_on)) + '</td><td class="num">' + days(h.starts_on, h.ends_on) +
        "</td><td>" + (ro ? "" : '<button type="button" class="btn small danger" data-hol="' + h.id + '">Remove</button>') + "</td></tr>";
    }).join("") || '<tr><td colspan="5" class="empty-state">No holidays added yet.</td></tr>';
  }
  $("as-rows").addEventListener("change", async function (e) {
    const sel = e.target.closest("[data-sec]"); if (!sel) return;
    const r = await S.api(API + "/class-teacher", { method: "PUT", json: { section_id: sel.getAttribute("data-sec"), user_id: sel.value || null } });
    S.toast(r.ok ? "Saved." : S.message(r.body, "Not saved."));
  });
  $("as-hols").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-hol]"); if (!b) return;
    const r = await S.api(API + "/holidays/" + b.getAttribute("data-hol"), { method: "DELETE" });
    if (!r.ok) { S.toast(S.message(r.body, "Not removed.")); return; }
    S.toast("Removed."); load();
  });
  $("ah-save").addEventListener("click", async function () {
    if (S.form.check($("as-add"))) return;
    const r = await S.api(API + "/holidays", { method: "POST", json: { name: $("ah-name").value.trim(), starts_on: $("ah-from").value, ends_on: $("ah-to").value || null } });
    if (!r.ok) { S.form.error($("ah-name"), S.message(r.body, "Not added.")); return; }
    $("ah-name").value = ""; $("ah-from").value = ""; $("ah-to").value = ""; S.toast("Holiday added."); load();
  });
  S.form.marks(document.querySelector(".content-main"));
  load();
})();
