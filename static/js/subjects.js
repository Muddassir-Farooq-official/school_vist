(function () {
  "use strict";
  // The Subjects page (as vist_lms's Courses): Catalog, Curriculum and Teacher performance. Offerings is teaching.js.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/subjects";
  let cat = null, cur = null, editing = null;
  const loaded = {};

  // ---------------------------------------------------------------- catalog
  async function loadCatalog() {
    const r = await S.api(API + "/catalog");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    cat = r.body; $("sj-add").hidden = !cat.can_change; drawCatalog();
  }
  function drawCatalog() {
    const q = $("sj-q").value.trim().toLowerCase(), st = $("sj-status").value;
    const items = cat.items.filter(function (c) {
      return (!q || c.name.toLowerCase().indexOf(q) >= 0 || c.code.toLowerCase().indexOf(q) >= 0) && (st === "" || String(c.is_active ? 1 : 0) === st);
    });
    $("sj-count").textContent = cat.items.length + " subjects · " + cat.items.filter(function (c) { return c.is_active; }).length + " offered.";
    $("sj-empty").hidden = items.length > 0;
    $("sj-rows").innerHTML = items.map(function (c) {
      return '<tr><td class="st-title"><span class="crs-code">' + esc(c.code) + "</span> <b>" + esc(c.name) + "</b></td>" +
        "<td>" + (c.classes.length ? esc(c.classes.join(", ")) : '<span class="sd-dim">Not in any class yet</span>') + "</td>" +
        '<td><span class="status-pill ' + (c.is_active ? "active" : "") + '">' + (c.is_active ? "Offered" : "Not offered") + "</span></td>" +
        '<td class="st-actions">' + (cat.can_change ? '<button type="button" class="btn small" data-edit="' + c.id + '">Edit</button>' +
          (c.classes.length ? "" : ' <button type="button" class="link-btn" data-del="' + c.id + '">Remove</button>') : "") + "</td></tr>";
    }).join("");
  }
  function openForm(c) {
    editing = c;
    $("sj-form").hidden = false; $("sj-name").value = c ? c.name : ""; $("sj-code").value = c ? c.code : ""; $("sj-active").checked = c ? c.is_active : true;
    $("sj-save").textContent = c ? "Save" : "Add"; $("sj-name").focus();
  }
  $("sj-add").addEventListener("click", function () { openForm(null); });
  $("sj-cancel").addEventListener("click", function () { $("sj-form").hidden = true; });
  $("sj-q").addEventListener("input", function () { if (cat) drawCatalog(); });
  $("sj-status").addEventListener("change", function () { if (cat) drawCatalog(); });
  $("sj-rows").addEventListener("click", async function (e) {
    const ed = e.target.closest("[data-edit]"), del = e.target.closest("[data-del]");
    if (ed) openForm(cat.items.find(function (c) { return c.id === ed.getAttribute("data-edit"); }));
    if (del) {
      const r = await S.api(API + "/catalog/" + del.getAttribute("data-del"), { method: "DELETE" });
      if (!r.ok) { S.toast(S.message(r.body, "Not removed.")); return; }
      S.toast("Removed."); loadCatalog();
    }
  });
  $("sj-form").addEventListener("submit", async function (e) {
    e.preventDefault();
    if (!$("sj-name").value.trim()) { S.form.error($("sj-name"), "Type the subject's name."); return; }
    const body = { name: $("sj-name").value.trim(), code: $("sj-code").value.trim(), is_active: $("sj-active").checked };
    const r = await S.api(API + "/catalog" + (editing ? "/" + editing.id : ""), { method: editing ? "PATCH" : "POST", json: body });
    if (!r.ok) {
      const f = r.body && r.body.error && r.body.error.details && r.body.error.details.field;
      S.form.error(f === "code" ? $("sj-code") : $("sj-name"), S.message(r.body, "Not saved.")); return;
    }
    $("sj-form").hidden = true; S.toast(editing ? "Saved." : "Added as " + r.body.code + "."); loadCatalog(); loaded.curriculum = false;
  });

  // ---------------------------------------------------------------- curriculum
  async function loadCurriculum() {
    const id = $("cu-class").value;
    const r = await S.api(API + "/curriculum" + (id ? "?class_id=" + id : ""));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    cur = r.body;
    if (!id) {
      $("cu-class").innerHTML = cur.classes.map(function (c) { return '<option value="' + c.id + '">' + esc(c.name) + "</option>"; }).join("");
      if (cur.classes.length) { loadCurriculum(); return; }
    }
    $("cu-summary").innerHTML = cur.classes.map(function (c) {
      return '<button type="button" class="crs-chip' + (c.id === $("cu-class").value ? " crs-now" : "") + '" data-cls="' + c.id + '">' + esc(c.name) + " <b>" + c.subjects + "</b></button>";
    }).join("");
    if (!cur.class) { $("cu-rows").innerHTML = ""; $("cu-empty").hidden = false; return; }
    $("cu-form").hidden = !cur.can_change;
    $("cu-cat").innerHTML = cur.catalog.map(function (k) { return '<option value="' + k.id + '">' + esc(k.code + " · " + k.name) + "</option>"; }).join("");
    $("cu-group").innerHTML = '<option value="">Every group</option>' + cur.groups.map(function (g) { return '<option value="' + g.id + '">' + esc(g.name) + " only</option>"; }).join("");
    $("cu-group").hidden = !cur.groups.length;
    $("cu-empty").hidden = cur.subjects.length > 0;
    const ro = !cur.can_change;
    $("cu-rows").innerHTML = cur.subjects.map(function (s) {
      const g = '<select data-k="group"' + (ro ? " disabled" : "") + '><option value="">Every group</option>' + cur.groups.map(function (x) {
        return '<option value="' + x.id + '"' + (x.id === s.group_id ? " selected" : "") + ">" + esc(x.name) + "</option>"; }).join("") + "</select>";
      const n = function (k, v) { return '<input type="number" min="0" data-k="' + k + '" value="' + v + '"' + (ro ? " disabled" : "") + ' aria-label="' + k + '">'; };
      return '<tr data-sub="' + s.id + '" data-name="' + esc(s.name) + '"><td class="st-title"><span class="crs-code">' + esc(s.code) + "</span> <b>" + esc(s.name) + "</b></td>" +
        "<td>" + (cur.groups.length ? g : '<span class="sd-dim">The class</span>') + '</td><td class="num">' + n("total", s.total_marks) + '</td><td class="num">' + n("pass", s.pass_marks) +
        '</td><td class="num">' + n("practical", s.practical_marks) + '</td><td class="st-actions">' + (ro ? "" : '<button type="button" class="btn small" data-save>Save</button> <button type="button" class="link-btn" data-remove>Remove</button>') + "</td></tr>";
    }).join("");
  }
  $("cu-class").addEventListener("change", loadCurriculum);
  $("cu-summary").addEventListener("click", function (e) { const b = e.target.closest("[data-cls]"); if (b) { $("cu-class").value = b.getAttribute("data-cls"); loadCurriculum(); } });
  $("cu-form").addEventListener("submit", async function (e) {
    e.preventDefault();
    const r = await S.api(API + "/curriculum", { method: "POST", json: { class_id: $("cu-class").value, catalog_id: $("cu-cat").value, group_id: $("cu-group").value || null,
      total_marks: Number($("cu-total").value || 100), pass_marks: Number($("cu-pass").value || 0) } });
    if (!r.ok) { S.toast(S.message(r.body, "Not added.")); return; }
    S.toast("Added."); loadCurriculum(); loaded.catalog = false;
  });
  $("cu-rows").addEventListener("click", async function (e) {
    const tr = e.target.closest("tr[data-sub]"); if (!tr) return;
    const id = tr.getAttribute("data-sub"), v = function (k) { const el = tr.querySelector('[data-k="' + k + '"]'); return el ? el.value : ""; };
    if (e.target.closest("[data-save]")) {
      const r = await S.api("/api/v1/setup/subjects/" + id, { method: "PATCH", json: { name: tr.getAttribute("data-name"), group_id: v("group") || null,
        total_marks: Number(v("total")), pass_marks: Number(v("pass")), practical_marks: Number(v("practical")) } });
      if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
      S.toast("Saved.");
    } else if (e.target.closest("[data-remove]")) {
      if (!window.confirm("Take " + tr.getAttribute("data-name") + " out of this class?")) return;
      const r = await S.api("/api/v1/setup/subjects/" + id, { method: "DELETE" });
      if (!r.ok) { S.toast(S.message(r.body, "Not removed.")); return; }
      S.toast("Removed."); loadCurriculum(); loaded.catalog = false;
    }
  });

  // ---------------------------------------------------------------- teacher performance
  async function loadPerformance() {
    const r = await S.api(API + "/performance" + ($("pf-exam").value ? "?exam_id=" + $("pf-exam").value : ""));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    if (!$("pf-exam").options.length) {
      $("pf-exam").innerHTML = b.exams.map(function (e) { return '<option value="' + e.id + '">' + esc(e.name) + "</option>"; }).join("") || '<option value="">No published exam yet</option>';
    }
    $("pf-empty").hidden = b.items.length > 0;
    $("pf-rows").innerHTML = b.items.map(function (x) {
      const tone = x.average == null ? "" : x.average >= 70 ? "active" : x.average >= 50 ? "pending" : "dropped";
      return '<tr><td class="st-title"><b>' + esc(x.name) + '</b></td><td class="num">' + x.subjects + '</td><td class="num">' + x.sections + '</td><td class="num">' + x.periods +
        '</td><td class="num">' + x.diary_30_days + '</td><td class="num">' + (x.average == null ? "-" : '<span class="status-pill ' + tone + '">' + x.average + "%</span>") +
        '</td><td class="num">' + (x.pass_rate == null ? "-" : x.pass_rate + "%") + "</td></tr>";
    }).join("");
  }
  $("pf-exam").addEventListener("change", loadPerformance);

  const LOAD = { catalog: loadCatalog, curriculum: loadCurriculum, performance: loadPerformance };
  function onTab(name) { if (LOAD[name] && !loaded[name]) { loaded[name] = true; LOAD[name](); } }
  document.addEventListener("school:tab", function (e) { onTab(e.detail); });
  const open = document.querySelector("[data-auto-tabs] .portal-tab.active");
  onTab(open ? open.getAttribute("data-tab") : "catalog");
})();
