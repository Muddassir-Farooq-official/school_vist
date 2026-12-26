(function () {
  "use strict";
  // The student list: search and folded filters over /api/v1/students; rows open the student; a section's roll numbers can be given again.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let opts = null, page = 1, timer = null;
  const SIZE = 50;
  const CHIP = { ACTIVE: "active", LEFT: "dropped", STRUCK_OFF: "suspended" };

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
  function filtersOn() {
    return ["st-campus", "st-class", "st-section"].filter(function (id) { return $(id).value; }).length +
      ($("st-status").value !== "ACTIVE" ? 1 : 0) + ($("st-nophoto").checked ? 1 : 0);
  }
  function showFilters(open) {
    $("st-filters").hidden = !open;
    $("st-filter-btn").setAttribute("aria-expanded", open ? "true" : "false");
  }
  function initials(name) {
    const p = (name || "").trim().split(/\s+/);
    return ((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "");
  }
  function tone(id) { let n = 0; for (let i = 0; i < id.length; i++) n = (n + id.charCodeAt(i)) % 8; return n; }
  function row(s) {
    const av = s.has_photo ? '<img alt="" loading="lazy" src="/api/v1/students/' + s.id + '/photo">' : esc(initials(s.full_name).toUpperCase());
    return '<tr tabindex="0" data-href="/students/' + s.id + '">' +
      '<td class="sd-who"><div><span class="sd-avatar" data-tone="' + tone(s.id) + '">' + av + "</span>" +
        '<span class="sd-name"><strong><a href="/students/' + s.id + '">' + esc(s.full_name) + "</a></strong><small>" + esc(s.admission_no) + "</small></span></div></td>" +
      '<td class="sd-prog"><div><strong>' + esc(s.section || "No section") + "</strong><small>" + (s.roll_no == null ? "No roll no." : "Roll no. " + esc(s.roll_no)) + "</small></div></td>" +
      '<td class="sd-father">' + esc(s.father_name) + "</td>" +
      '<td class="sd-session">' + esc(s.campus) + "</td>" +
      '<td class="sd-contact">' + (s.mobile ? '<a href="tel:' + esc(s.mobile) + '">' + esc(S.phone ? S.phone(s.mobile) : s.mobile) + "</a>" : '<span class="sd-dim">-</span>') + "</td>" +
      '<td class="sd-status"><span class="status-pill ' + (CHIP[s.status] || "") + '">' + esc(opts.statuses[s.status] || s.status) + "</span></td>" +
      '<td class="sd-act"><a class="sd-view" href="/students/' + s.id + '" tabindex="-1">Open</a></td></tr>';
  }
  async function load() {
    const p = new URLSearchParams({ q: $("st-q").value.trim(), status: $("st-status").value, page: String(page), size: String(SIZE) });
    ["campus", "class", "section"].forEach(function (k) { if ($("st-" + k).value) p.set(k + "_id", $("st-" + k).value); });
    if ($("st-nophoto").checked) p.set("no_photo", "true");
    const n = filtersOn();
    $("st-filter-count").textContent = n; $("st-filter-count").hidden = !n;
    const r = await S.api("/api/v1/students?" + p.toString());
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the students.")); return; }
    const b = r.body;
    $("st-count").textContent = b.total === 0 ? "" : b.total + (b.total === 1 ? " student" : " students");
    $("st-rows").innerHTML = b.items.map(row).join("");
    const none = b.total === 0, searched = !!$("st-q").value.trim() || n > 0;
    $("st-empty").hidden = !none;
    $("st-empty-title").textContent = searched ? "No students found" : "No students yet";
    $("st-empty-text").textContent = searched ? "Try another name or number, or clear the filters." : "Admit the first student, or upload your list from Excel.";
    const pages = Math.max(1, Math.ceil(b.total / SIZE));
    $("st-prev").disabled = page <= 1; $("st-next").disabled = page >= pages;
    $("st-page").textContent = pages > 1 ? "Page " + page + " of " + pages : "";
    $("st-prev").parentNode.hidden = pages <= 1;
  }
  function again() { page = 1; load(); }

  $("st-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(again, 300); });
  $("st-filter-btn").addEventListener("click", function () { showFilters($("st-filters").hidden); });
  ["st-campus", "st-class"].forEach(function (id) { $(id).addEventListener("change", function () { sections(); again(); }); });
  $("st-section").addEventListener("change", function () { $("st-section-tools").hidden = !$("st-section").value; again(); });
  $("st-status").addEventListener("change", again);
  $("st-nophoto").addEventListener("change", again);
  $("st-clear").addEventListener("click", function () {
    ["st-campus", "st-class", "st-section"].forEach(function (id) { $(id).value = ""; });
    $("st-status").value = "ACTIVE"; $("st-nophoto").checked = false; sections(); again();
  });
  $("st-prev").addEventListener("click", function () { page -= 1; load(); window.scrollTo(0, 0); });
  $("st-next").addEventListener("click", function () { page += 1; load(); window.scrollTo(0, 0); });
  // the whole row opens the student (links inside still work, and so do the keyboard and a middle click on the name)
  $("st-rows").addEventListener("click", function (e) {
    if (e.target.closest("a")) return;
    const tr = e.target.closest("tr[data-href]"); if (tr) location.href = tr.getAttribute("data-href");
  });
  $("st-rows").addEventListener("keydown", function (e) {
    const tr = e.target.closest("tr[data-href]"); if (tr && e.key === "Enter") location.href = tr.getAttribute("data-href");
  });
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
    $("st-campus").parentNode.hidden = opts.campuses.length < 2;
    fill($("st-class"), opts.classes, "Every class");
    $("st-status").innerHTML = Object.keys(opts.statuses).map(function (k) { return '<option value="' + k + '">' + esc(opts.statuses[k]) + "</option>"; }).join("") +
      '<option value="">Everyone</option>';
    const p = new URLSearchParams(location.search);
    if (p.get("q")) $("st-q").value = p.get("q");
    if (p.get("no_photo")) $("st-nophoto").checked = true;
    if (p.get("class_id")) $("st-class").value = p.get("class_id");
    sections();
    if (filtersOn()) showFilters(true);
    load();
  })();
})();
