(function () {
  "use strict";
  // The student list: search and filters over /api/v1/students; a section's roll numbers can be given again.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let opts = null, page = 1, timer = null;
  const SIZE = 50;

  function fill(sel, items, first) {
    const keep = sel.value;
    sel.innerHTML = (first ? '<option value="">' + esc(first) + "</option>" : "") +
      items.map(function (i) { return '<option value="' + esc(i.id) + '">' + esc(i.name) + "</option>"; }).join("");
    if (Array.prototype.some.call(sel.options, function (o) { return o.value === keep; })) sel.value = keep;
  }
  function sections() {
    const c = $("st-campus").value, k = $("st-class").value;
    fill($("st-section"), opts.sections.filter(function (s) { return (!c || s.campus_id === c) && (!k || s.class_id === k); })
      .map(function (s) { return { id: s.id, name: s.label + (opts.campuses.length > 1 ? " (" + s.campus + ")" : "") }; }), "Every section");
    $("st-section-tools").hidden = !$("st-section").value;
  }
  async function load() {
    const p = new URLSearchParams({ q: $("st-q").value.trim(), status: $("st-status").value, page: String(page), size: String(SIZE) });
    ["campus", "class", "section"].forEach(function (k) { if ($("st-" + k).value) p.set(k + "_id", $("st-" + k).value); });
    if ($("st-nophoto").checked) p.set("no_photo", "true");
    const r = await S.api("/api/v1/students?" + p.toString());
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the students.")); return; }
    const b = r.body;
    $("st-count").textContent = b.total === 0 ? "No students found." : b.total + (b.total === 1 ? " student" : " students");
    $("st-rows").innerHTML = b.items.map(function (s) {
      return '<tr><td data-label="">' + (s.has_photo ? '<img class="thumb" alt="" loading="lazy" src="/api/v1/students/' + s.id + '/photo">' : '<span class="thumb none" aria-hidden="true"></span>') + "</td>" +
        '<td data-label="Adm. no." class="nowrap"><a href="/students/' + s.id + '">' + esc(s.admission_no) + "</a></td>" +
        '<td data-label="Name"><a href="/students/' + s.id + '">' + esc(s.full_name) + "</a></td>" +
        '<td data-label="Father">' + esc(s.father_name) + '</td><td data-label="Class">' + esc(s.section || "-") + "</td>" +
        '<td data-label="Roll">' + esc(s.roll_no == null ? "-" : s.roll_no) + '</td><td data-label="Campus">' + esc(s.campus) + "</td>" +
        '<td data-label="Mobile">' + esc(s.mobile) + "</td></tr>";
    }).join("");
    $("st-prev").disabled = page <= 1; $("st-next").disabled = page * SIZE >= b.total;
  }
  function again() { page = 1; load(); }

  $("st-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(again, 300); });
  ["st-campus", "st-class"].forEach(function (id) { $(id).addEventListener("change", function () { sections(); again(); }); });
  $("st-section").addEventListener("change", function () { $("st-section-tools").hidden = !$("st-section").value; again(); });
  $("st-status").addEventListener("change", again);
  $("st-nophoto").addEventListener("change", again);
  $("st-prev").addEventListener("click", function () { page -= 1; load(); });
  $("st-next").addEventListener("click", function () { page += 1; load(); });
  document.querySelectorAll("[data-renumber]").forEach(function (b) {
    b.addEventListener("click", async function () {
      const by = b.getAttribute("data-renumber");
      const r = await S.api("/api/v1/students/sections/" + $("st-section").value + "/renumber", { method: "POST", json: { order: by } });
      if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
      S.toast("Roll numbers given again (" + r.body.students + " students)."); load();
    });
  });

  (async function start() {
    const r = await S.api("/api/v1/students/options");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    opts = r.body;
    fill($("st-campus"), opts.campuses, opts.campuses.length > 1 ? "Every campus" : null);
    fill($("st-class"), opts.classes, "Every class");
    $("st-status").innerHTML = Object.keys(opts.statuses).map(function (k) { return '<option value="' + k + '">' + esc(opts.statuses[k]) + "</option>"; }).join("");
    const p = new URLSearchParams(location.search);
    if (p.get("q")) $("st-q").value = p.get("q");
    if (p.get("no_photo")) $("st-nophoto").checked = true;
    sections(); load();
  })();
})();
