(function () {
  "use strict";
  // The diary: teachers write a section's day subject by subject; parents read their children's day.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ROLES = $("dy").getAttribute("data-roles").split(",");
  const STAFF = ["ADMIN", "PRINCIPAL", "CAMPUS_HEAD", "TEACHER"].some(function (r) { return ROLES.indexOf(r) >= 0; });
  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function shift(n) { const d = new Date($("dy-on").value + "T12:00:00"); d.setDate(d.getDate() + n); $("dy-on").value = iso(d); load(); }
  function entry(e, del) {
    return '<li class="dy-e"><div class="ms-top"><strong>' + esc(e.subject) + '</strong><span class="ms-when">' + esc(e.by) + "</span></div><p class=\"ms-body\">" + esc(e.text).replace(/\n/g, "<br>") + "</p>" +
      (del ? '<button type="button" class="link-btn" data-del="' + e.id + '">Remove</button>' : "") + "</li>";
  }
  async function load() {
    $("dy-next").disabled = $("dy-on").value >= iso(new Date());
    if (STAFF) {
      if (!$("dy-section").value) return;
      const r = await S.api("/api/v1/diary?section_id=" + $("dy-section").value + "&on=" + $("dy-on").value);
      if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
      const b = r.body;
      $("dy-list").innerHTML = '<section class="panel"><div class="dash-panel-head"><h2>' + esc(b.section) + '</h2></div><ul class="ms-list">' + (b.entries.map(function (e) { return entry(e, true); }).join("") || '<li class="empty-state">Nothing written for this day yet.</li>') + "</ul></section>";
      $("dy-write").hidden = !(b.can_write.length || b.can_note);
      $("dw-subject").innerHTML = b.can_write.map(function (s) { return '<option value="' + s.id + '">' + esc(s.name) + "</option>"; }).join("") + (b.can_note ? '<option value="">Note for the day</option>' : "");
    } else {
      const r = await S.api("/api/v1/diary-mine?on=" + $("dy-on").value);
      if (!r.ok) return;
      $("dy-list").innerHTML = r.body.children.map(function (c) {
        return '<section class="panel"><div class="dash-panel-head"><h2>' + esc(c.name) + '</h2><span class="hint">' + esc(c.section) + '</span></div><ul class="ms-list">' + (c.entries.map(function (e) { return entry(e, false); }).join("") ||
          '<li class="empty-state">Nothing written for this day.</li>') + "</ul></section>";
      }).join("") || '<p class="empty-state card">No children are linked to your sign-in.</p>';
    }
  }
  $("dy-list").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-del]"); if (!b) return;
    const r = await S.api("/api/v1/diary/" + b.getAttribute("data-del"), { method: "DELETE" });
    if (r.ok) load(); else S.toast(S.message(r.body, "Not removed."));
  });
  $("dw-save").addEventListener("click", async function () {
    if (S.form.check($("dy-write"))) return;
    const r = await S.api("/api/v1/diary", { method: "POST", json: { section_id: $("dy-section").value, on: $("dy-on").value, subject_id: $("dw-subject").value || null, text: $("dw-text").value.trim() } });
    if (!r.ok) { S.form.error($("dw-text"), S.message(r.body, "Not saved.")); return; }
    $("dw-text").value = ""; S.toast("Saved."); load();
  });
  $("dy-prev").addEventListener("click", function () { shift(-1); });
  $("dy-next").addEventListener("click", function () { shift(1); });
  $("dy-on").addEventListener("change", function () { if (S.dates.ok($("dy-on")) && $("dy-on").value) load(); });
  $("dy-section").addEventListener("change", load);
  (async function () {
    $("dy-on").value = iso(new Date());
    if (STAFF) {
      const r = await S.api("/api/v1/diary/sections");
      if (r.ok) $("dy-section").innerHTML = r.body.sections.map(function (s) { return '<option value="' + s.id + '">' + esc(s.label) + "</option>"; }).join("");
      const want = new URLSearchParams(location.search).get("section");
      if (want && $("dy-section").querySelector('option[value="' + want + '"]')) $("dy-section").value = want;
      if (r.ok && !r.body.sections.length) $("dy-list").innerHTML = '<p class="empty-state card">You do not teach a section yet. The school admin chooses subject teachers.</p>';
    } else { $("dy-section").hidden = true; }
    S.form.marks($("dy-write"));
    load();
  })();
})();
