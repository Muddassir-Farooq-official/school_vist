(function () {
  "use strict";
  // Exams (office): the list, creating one, the grade scale; one exam's papers, progress and steps.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("ex").getAttribute("data-exam");
  const TONE = { DRAFT: "", MARKING: "pending", PUBLISHED: "active" };
  let list = null, one = null;

  function range(a, b) { return a ? S.dates.dmy(a) + (b && b !== a ? " – " + S.dates.dmy(b) : "") : "No dates yet"; }
  async function loadList() {
    const r = await S.api("/api/v1/exams");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    list = r.body;
    $("ex-session").textContent = "Exams of " + (list.session || "the session");
    $("ex-list").innerHTML = list.exams.map(function (e) {
      return '<li><a href="/exams/' + e.id + '"><span><b>' + esc(e.name) + "</b><small>" + esc(range(e.starts_on, e.ends_on) + " · " + e.classes.length + " classes · " + e.papers + " papers") +
        '</small></span></a><span class="status-pill ' + TONE[e.state] + '">' + esc(e.state_label) + "</span></li>";
    }).join("") || '<li><span class="empty-state">No exams yet this session.' + (list.can_change ? " Create one below." : "") + "</span></li>";
    $("ex-new").hidden = !list.can_change;
    $("en-classes").innerHTML = list.classes.map(function (c) { return '<label class="check"><input type="checkbox" value="' + c.id + '"> ' + esc(c.name) + "</label>"; }).join("");
    S.form.marks($("ex-new"));
    const sc = await S.api("/api/v1/exam-scale");
    if (sc.ok) {
      const ro = !sc.body.can_change;
      $("ex-scale").innerHTML = sc.body.scale.map(function (x) {
        return "<tr><td><input data-k=\"grade\" maxlength=\"4\" value=\"" + esc(x.grade) + '"' + (ro ? " disabled" : "") + '></td><td><input data-k="min" type="number" min="0" max="100" value="' + x.min + '"' + (ro ? " disabled" : "") +
          '></td><td><input data-k="remark" maxlength="40" value="' + esc(x.remark || "") + '"' + (ro ? " disabled" : "") + "></td></tr>";
      }).join("");
      $("ex-scale-actions").hidden = ro;
    }
  }
  $("en-all").addEventListener("click", function () { $("en-classes").querySelectorAll("input").forEach(function (i) { i.checked = true; }); });
  $("en-save").addEventListener("click", async function () {
    if (S.form.check($("ex-new"))) return;
    const ids = Array.prototype.map.call($("en-classes").querySelectorAll("input:checked"), function (i) { return i.value; });
    const r = await S.api("/api/v1/exams", { method: "POST", json: { name: $("en-name").value.trim(), starts_on: $("en-from").value || null, ends_on: $("en-to").value || null, class_ids: ids } });
    if (!r.ok) { S.form.error($("en-name"), S.message(r.body, "Not created.")); return; }
    location.href = "/exams/" + r.body.id;
  });
  $("ex-scale-save").addEventListener("click", async function () {
    const rows = Array.prototype.map.call($("ex-scale").querySelectorAll("tr"), function (tr) {
      const v = function (k) { return tr.querySelector('[data-k="' + k + '"]').value.trim(); };
      return { grade: v("grade"), min: Number(v("min")), remark: v("remark") };
    });
    const r = await S.api("/api/v1/exam-scale", { method: "PUT", json: { scale: rows } });
    S.toast(r.ok ? "Saved." : S.message(r.body, "Not saved."));
  });

  // ---------------------------------------------------------------- one exam
  async function loadOne() {
    const r = await S.api("/api/v1/exams/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    one = r.body;
    $("ex-list-view").hidden = true; $("ex-one-view").hidden = false;
    $("eo-name").textContent = one.name; document.title = one.name + " · " + document.title;
    $("eo-meta").innerHTML = esc(range(one.starts_on, one.ends_on)) + ' · <span class="status-pill ' + TONE[one.state] + '">' + esc(one.state_label) + "</span>";
    const acts = [];
    if (one.can_change) {
      if (one.state === "DRAFT") acts.push(['MARKING', "Open for marks", "role-btn"], ["DELETE", "Delete", "btn danger"]);
      if (one.state === "MARKING") acts.push(["PUBLISHED", "Publish the results", "role-btn"], ["DRAFT", "Back to setting up", "btn"]);
      if (one.state === "PUBLISHED") acts.push(["MARKING", "Take the results back", "btn"]);
    }
    acts.push(["MARKS", "Enter marks", "secondary-btn"]);
    $("eo-actions").innerHTML = acts.map(function (a) { return '<button type="button" class="' + a[2] + '" data-act="' + a[0] + '">' + esc(a[1]) + "</button>"; }).join("");
    const ro = !one.can_change || one.state === "PUBLISHED";
    $("eo-classes").innerHTML = one.by_class.map(function (c) {
      return '<section class="card"><div class="item-head"><h2>' + esc(c["class"]) + "</h2></div>" +
        '<div class="table-wrap"><table class="dash-table"><thead><tr><th>Subject</th><th>Out of</th><th>Pass</th><th>Day</th><th>Counts</th></tr></thead><tbody>' +
        c.papers.map(function (p) {
          return '<tr data-paper="' + p.id + '"><td><b>' + esc(p.subject) + '</b></td><td><input type="number" min="1" data-k="total" value="' + p.total + '"' + (ro ? " disabled" : "") + '></td><td><input type="number" min="0" data-k="pass" value="' + p.pass + '"' + (ro ? " disabled" : "") +
            '></td><td><input type="date" data-k="on" value="' + (p.on || "") + '"' + (ro ? " disabled" : "") + '></td><td><input type="checkbox" data-k="counted"' + (p.counted ? " checked" : "") + (ro ? " disabled" : "") + ' aria-label="Counts in the total"></td></tr>';
        }).join("") + "</tbody></table></div>" +
        '<h3>Sections</h3><ul class="hm-list">' + c.sections.map(function (s) {
          const all = s.papers && s.complete === s.papers;
          return '<li><a href="/exams/' + ID + "/results?section=" + s.id + '"><span><b>' + esc(s.label) + "</b><small>" + esc(s.campus + " · " + s.students + " students") + "</small></span></a>" +
            '<span class="status-pill ' + (all ? "active" : s.complete ? "pending" : "") + '">' + s.complete + " of " + s.papers + " papers complete</span></li>";
        }).join("") + "</ul></section>";
    }).join("");
  }
  document.addEventListener("change", async function (e) {
    const tr = e.target.closest("tr[data-paper]"); if (!tr || !one) return;
    const v = function (k) { return tr.querySelector('[data-k="' + k + '"]'); };
    const r = await S.api("/api/v1/exams/papers/" + tr.getAttribute("data-paper"), { method: "PUT", json: { total_marks: Number(v("total").value), pass_marks: Number(v("pass").value), on: v("on").value || null, counted: v("counted").checked } });
    S.toast(r.ok ? "Saved." : S.message(r.body, "Not saved."));
  });
  $("eo-actions").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-act]"); if (!b) return;
    const act = b.getAttribute("data-act");
    if (act === "MARKS") { location.href = "/exams/marks?exam=" + ID; return; }
    if (act === "DELETE") {
      if (!window.confirm("Delete " + one.name + "? Only an exam with no marks can be deleted.")) return;
      const r = await S.api("/api/v1/exams/" + ID, { method: "DELETE" });
      if (r.ok) location.href = "/exams"; else S.toast(S.message(r.body, "Not deleted."));
      return;
    }
    if (act === "PUBLISHED" && !window.confirm("Publish the results of " + one.name + "? Parents and students see the report cards and are told.")) return;
    const r = await S.api("/api/v1/exams/" + ID, { method: "PUT", json: { state: act } });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    S.toast(act === "PUBLISHED" ? "Published: the parents of " + r.body.told + " classes were told." : "Done."); loadOne();
  });

  if (ID) loadOne(); else loadList();
})();
