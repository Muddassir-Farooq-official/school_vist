(function () {
  "use strict";
  // The Timetable page's wizard (vist_lms's): 1 Periods & days, 2 Teachers, 3 Periods a week, 4 Free times, 5 Make & publish,
  // and the views Side by side, What is free, Check clashes. Weekly view and the periods table are timetable.js.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/timetable";
  const ALL_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  let W = null, wl = null, frame = null, draftData = null, busyCells = {}, loadsDirty = false;

  function mark(step, state, title) {
    const b = document.querySelector('[data-badge="' + step + '"]');
    if (!b) return;
    b.className = "tw-badge" + (state ? " tw-" + state : "");
    b.textContent = state === "ok" ? "✓" : state === "warn" ? "!" : "";
    b.title = title || "";
    const note = document.querySelector('[data-note-for="' + step + '"]');
    if (note) note.textContent = title || "";
  }
  function canChange() { return W && W.can_change; }

  // ---------------------------------------------------------------- where things stand
  async function state() {
    const r = await S.api(API + "/wizard");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the timetable.")); return; }
    W = r.body;
    $("tw-readonly").hidden = W.can_change;
    mark("periods", W.week ? "ok" : "warn", W.week ? W.days.length + " days × " + W.teaching_periods + " periods = " + W.week + " a week" : "Set the periods and school days");
    mark("workload", W.no_teacher ? "warn" : W.sections ? "ok" : "", W.no_teacher ? W.no_teacher + " subjects with periods have no teacher" : "Every subject has a teacher");
    mark("loads", W.over_week.length || W.no_load ? "warn" : "ok", W.over_week.length ? "More periods than the week has: " + W.over_week.join(", ") : W.no_load ? W.no_load + " subjects have no periods a week yet" : "Every subject has its periods");
    mark("busy", W.steps.busy ? "ok" : "", W.steps.busy ? W.steps.busy + " teachers with busy periods" : "Optional");
    mark("draft", W.draft_id ? "warn" : "", W.draft_id ? "A draft is waiting to be published" : "");
    $("tw-week").textContent = W.week ? "The week has " + W.week + " teaching periods for each section." : "";
    $("tw-days").innerHTML = ALL_DAYS.map(function (d, i) {
      return '<label class="check"><input type="checkbox" value="' + i + '"' + (W.days.indexOf(i) >= 0 ? " checked" : "") + (canChange() ? "" : " disabled") + "> " + d + "</label>";
    }).join("");
    $("tw-max").value = W.teacher_max_per_day; $("tw-same").value = W.same_subject_per_day;
    ["tw-max", "tw-same", "tw-save-rules", "tw-save-loads", "tw-save-busy", "tw-clear-busy", "tw-make", "tw-publish", "tw-again", "tw-throw"].forEach(function (id) { $(id).disabled = !canChange(); });
    drawCheck();
  }
  $("tw-save-rules").addEventListener("click", async function () {
    const days = Array.prototype.map.call($("tw-days").querySelectorAll("input:checked"), function (i) { return Number(i.value); });
    if (!days.length) { S.toast("Choose at least one school day."); return; }
    const r = await S.api(API + "/settings", { method: "PUT", json: { days: days, teacher_max_per_day: Number($("tw-max").value || 0), same_subject_per_day: Number($("tw-same").value || 1) } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast("Saved."); state();
  });
  document.addEventListener("click", function (e) { const b = e.target.closest("[data-go]"); if (b) { S.tab(b.getAttribute("data-go")); window.scrollTo(0, 0); } });

  // ---------------------------------------------------------------- 2 Teachers
  async function workload() {
    const r = await S.api(API + "/workload");
    if (!r.ok) return;
    wl = r.body;
    const keep = $("tw-sec").value;
    $("tw-sec").innerHTML = wl.sections.map(function (s) { return '<option value="' + s.id + '">' + esc(s.label) + "</option>"; }).join("");
    if (keep) $("tw-sec").value = keep;
    drawSection();
    $("tw-load-note").textContent = wl.week + " periods in the week";
    $("tw-load-rows").innerHTML = wl.teachers.map(function (t) {
      const pct = t.can_take ? Math.min(100, Math.round(100 * t.lessons / t.can_take)) : 0;
      const tone = t.lessons > t.can_take ? "low" : pct >= 85 ? "mid" : "ok";
      return "<tr><td><b>" + esc(t.name) + '</b></td><td class="num">' + t.sections + '</td><td class="num">' + t.lessons + " <small class=\"hint\">of " + t.can_take + '</small></td><td class="num">' + (t.busy || "-") +
        '</td><td><div class="pc-cell" title="' + (t.lessons > t.can_take ? "More lessons than this teacher can take" : pct + "% of what they can take") + '"><span class="pc-meter ' + tone + '"><i style="width:' + Math.min(pct, 100) + '%"></i></span><b>' + pct + "%</b></div></td></tr>";
    }).join("") || '<tr><td colspan="5" class="hint">No teachers yet: add them on Employees with the Teacher role.</td></tr>';
  }
  function drawSection() {
    const s = wl && wl.sections.find(function (x) { return x.id === $("tw-sec").value; });
    if (!s) { $("tw-sec-rows").innerHTML = '<tr><td colspan="3" class="hint">No sections in the current session yet.</td></tr>'; return; }
    $("tw-sec-rows").innerHTML = s.subjects.map(function (x) {
      return "<tr><td><b>" + esc(x.name) + '</b></td><td><select data-subject="' + x.id + '"' + (canChange() ? "" : " disabled") + '><option value="">No teacher</option>' +
        wl.teachers.map(function (t) { return '<option value="' + t.id + '"' + (t.id === x.teacher_id ? " selected" : "") + ">" + esc(t.name) + "</option>"; }).join("") +
        '</select></td><td class="num">' + (x.per_week || '<span class="sd-dim">not set</span>') + (x.doubles ? " <small class=\"hint\">(" + x.doubles + " double)</small>" : "") + "</td></tr>";
    }).join("") || '<tr><td colspan="3" class="hint">This class has no subjects yet (Subjects page).</td></tr>';
  }
  $("tw-sec").addEventListener("change", drawSection);
  $("tw-sec-rows").addEventListener("change", async function (e) {
    const sel = e.target.closest("select[data-subject]"); if (!sel) return;
    const r = await S.api("/api/v1/teaching", { method: "PUT", json: { section_id: $("tw-sec").value, subject_id: sel.getAttribute("data-subject"), teacher_id: sel.value || null } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast("Saved."); await workload(); state();
  });

  // ---------------------------------------------------------------- 3 Periods a week
  async function loads() {
    const r = await S.api(API + "/loads");
    if (!r.ok) return;
    const b = r.body;
    $("tw-loads-week").textContent = b.week + " periods in the week";
    $("tw-classes").innerHTML = b.classes.map(function (c) {
      return '<section class="ss-group tw-class"><h3>' + esc(c.label) + ' <small class="hint">' + c.sections + (c.sections === 1 ? " section" : " sections") + '</small><span class="tw-total" data-week="' + b.week + '"></span></h3>' +
        '<table class="dash-table no-stack"><thead><tr><th>Subject</th><th class="num">A week</th><th class="num">Doubles</th></tr></thead><tbody>' +
        c.subjects.map(function (x) {
          return '<tr data-subject="' + x.id + '"><td>' + esc(x.name) + '</td><td class="num"><input type="number" min="0" max="20" inputmode="numeric" data-k="per_week" value="' + x.per_week + '"' + (canChange() ? "" : " disabled") +
            '></td><td class="num"><input type="number" min="0" max="10" inputmode="numeric" data-k="doubles" value="' + x.doubles + '"' + (canChange() ? "" : " disabled") + "></td></tr>";
        }).join("") + "</tbody></table></section>";
    }).join("") || '<p class="hint">No classes with sections and subjects in the current session yet.</p>';
    totals(); loadsDirty = false; $("tw-loads-dirty").hidden = true;
  }
  function totals() {
    $("tw-classes").querySelectorAll(".tw-class").forEach(function (c) {
      let n = 0;
      c.querySelectorAll('input[data-k="per_week"]').forEach(function (i) { n += Number(i.value || 0); });
      const t = c.querySelector(".tw-total"), week = Number(t.getAttribute("data-week"));
      t.textContent = n + " of " + week; t.className = "tw-total " + (n > week ? "bad" : n === week ? "full" : "");
    });
  }
  $("tw-classes").addEventListener("input", function () { totals(); loadsDirty = true; $("tw-loads-dirty").hidden = false; });
  $("tw-save-loads").addEventListener("click", async function () {
    const items = Array.prototype.map.call($("tw-classes").querySelectorAll("tr[data-subject]"), function (tr) {
      return { subject_id: tr.getAttribute("data-subject"), per_week: Number(tr.querySelector('[data-k="per_week"]').value || 0), doubles: Number(tr.querySelector('[data-k="doubles"]').value || 0) };
    });
    const r = await S.api(API + "/loads", { method: "PUT", json: { items: items } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(r.body.changed ? "Saved." : "Nothing was changed."); loadsDirty = false; $("tw-loads-dirty").hidden = true; state();
  });
  window.addEventListener("beforeunload", function (e) { if (loadsDirty) { e.preventDefault(); e.returnValue = ""; } });

  // ---------------------------------------------------------------- 4 Free times
  async function needFrame() {
    if (frame) return frame;
    const p = await S.api(API + "/periods");
    frame = p.ok ? p.body.periods : [];
    return frame;
  }
  async function busyStep() {
    if (!wl) await workload();
    await needFrame();
    const keep = $("tw-teacher").value;
    $("tw-teacher").innerHTML = wl.teachers.map(function (t) { return '<option value="' + t.id + '">' + esc(t.name) + (t.busy ? " (" + t.busy + " busy)" : "") + "</option>"; }).join("");
    if (keep) $("tw-teacher").value = keep;
    drawBusy();
  }
  async function drawBusy() {
    const t = $("tw-teacher").value;
    if (!t) { $("tw-busy").innerHTML = ""; return; }
    const r = await S.api(API + "/busy?teacher_id=" + t);
    busyCells = {};
    if (r.ok) r.body.cells.forEach(function (c) { busyCells[c.weekday + "|" + c.period_id] = true; });
    const days = W.days;
    $("tw-busy").innerHTML = "<thead><tr><th>Period</th>" + days.map(function (d) { return "<th>" + ALL_DAYS[d].slice(0, 3) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      frame.map(function (p) {
        if (p.is_break) return '<tr class="tt-break"><th scope="row">' + esc(p.name) + '</th><td colspan="' + days.length + '">' + esc(p.name) + "</td></tr>";
        return '<tr><th scope="row">' + esc(p.name) + "<small>" + p.starts + "–" + p.ends + "</small></th>" + days.map(function (d) {
          const k = d + "|" + p.id, on = !!busyCells[k];
          return '<td><button type="button" class="tw-cell' + (on ? " busy" : "") + '" data-k="' + k + '" aria-pressed="' + on + '"' + (canChange() ? "" : " disabled") + ">" + (on ? "Busy" : "Free") + "</button></td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody>";
  }
  $("tw-teacher").addEventListener("change", drawBusy);
  $("tw-busy").addEventListener("click", function (e) {
    const b = e.target.closest("button[data-k]"); if (!b) return;
    const k = b.getAttribute("data-k"), on = !busyCells[k];
    if (on) busyCells[k] = true; else delete busyCells[k];
    b.classList.toggle("busy", on); b.setAttribute("aria-pressed", on ? "true" : "false"); b.textContent = on ? "Busy" : "Free";
  });
  $("tw-clear-busy").addEventListener("click", function () { busyCells = {}; $("tw-busy").querySelectorAll("button.busy").forEach(function (b) { b.classList.remove("busy"); b.textContent = "Free"; b.setAttribute("aria-pressed", "false"); }); });
  $("tw-save-busy").addEventListener("click", async function () {
    const cells = Object.keys(busyCells).map(function (k) { const p = k.split("|"); return { weekday: Number(p[0]), period_id: p[1] }; });
    const r = await S.api(API + "/busy", { method: "PUT", json: { teacher_id: $("tw-teacher").value, cells: cells } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(r.body.busy ? r.body.busy + " busy periods saved." : "Free all week."); await workload(); busyStep(); state();
  });

  // ---------------------------------------------------------------- 5 Make & publish
  function drawCheck() {
    if (!W) return;
    const rows = [
      [W.week > 0, "Periods and school days", W.week ? W.week + " teaching periods a week" : "Set them in step 1", "periods"],
      [!W.no_teacher, "A teacher for every subject", W.no_teacher ? W.no_teacher + " subjects with periods have no teacher (they are placed without one)" : "Done", "workload"],
      [!W.no_load && !W.over_week.length, "Periods a week", W.over_week.length ? "Too many for the week: " + W.over_week.join(", ") : W.no_load ? W.no_load + " subjects at 0 (not placed)" : "Done", "loads"],
      [true, "Free times", W.steps.busy ? W.steps.busy + " teachers have busy periods" : "Everyone free all week (optional)", "busy"]];
    $("tw-check").innerHTML = rows.map(function (r) {
      return '<li class="' + (r[0] ? "ok" : "warn") + '"><button type="button" class="link-btn" data-go="' + r[3] + '">' + esc(r[1]) + "</button><small>" + esc(r[2]) + "</small></li>";
    }).join("");
  }
  async function draftStep() {
    if (!wl) await workload();
    $("tw-pick").innerHTML = wl.sections.map(function (s) {
      return '<label class="check"><input type="checkbox" value="' + s.id + '"' + (s.total ? " checked" : " disabled") + "> " + esc(s.label) + ' <small class="hint">' + (s.total ? s.total + " a week" : "no periods set") + "</small></label>";
    }).join("");
    if (W && W.draft_id) showDraft(W.draft_id); else $("tw-draft").hidden = true;
  }
  $("tw-all").addEventListener("click", function () { $("tw-pick").querySelectorAll("input:not(:disabled)").forEach(function (i) { i.checked = true; }); });
  $("tw-none").addEventListener("click", function () { $("tw-pick").querySelectorAll("input").forEach(function (i) { i.checked = false; }); });
  async function makeDraft() {
    const ids = Array.prototype.map.call($("tw-pick").querySelectorAll("input:checked"), function (i) { return i.value; });
    if (!ids.length) { S.toast("Tick at least one section."); return; }
    $("tw-make").disabled = true; $("tw-again").disabled = true; $("tw-making").hidden = false;
    const r = await S.api(API + "/drafts", { method: "POST", json: { section_ids: ids } });
    $("tw-make").disabled = false; $("tw-again").disabled = false; $("tw-making").hidden = true;
    if (!r.ok) { S.toast(S.message(r.body, "Not made.")); return; }
    S.toast(r.body.missing ? "Draft made: " + r.body.missing + " periods could not be placed." : "Draft made: every lesson is placed.");
    await state(); showDraft(r.body.id);
  }
  $("tw-make").addEventListener("click", makeDraft);
  $("tw-again").addEventListener("click", makeDraft);
  async function showDraft(id) {
    const r = await S.api(API + "/drafts/" + id);
    if (!r.ok) { $("tw-draft").hidden = true; return; }
    draftData = r.body;
    $("tw-draft").hidden = false;
    $("tw-draft-meta").textContent = "Made " + S.dates.dmy(draftData.made_at.slice(0, 10)) + (draftData.made_by ? " by " + draftData.made_by : "");
    const left = draftData.unplaced.reduce(function (n, u) { return n + u.missing; }, 0);
    $("tw-draft-ok").hidden = left > 0;
    $("tw-draft-ok").textContent = "Every lesson of " + draftData.sections.length + " sections is placed (" + draftData.slots.length + " periods). Look it over, then publish.";
    $("tw-draft-left").hidden = !left;
    $("tw-draft-left").innerHTML = left ? "<b>" + left + " periods could not be placed.</b> You can publish it as it is and place them by hand on Weekly view, or change a rule and make it again.<ul>" +
      draftData.unplaced.map(function (u) { return "<li><b>" + esc(u.subject) + "</b> in " + esc(u.section) + (u.teacher ? " (" + esc(u.teacher) + ")" : "") + ": " + u.missing + " left out. " + esc(u.why) + "</li>"; }).join("") + "</ul>" : "";
    const keep = $("tw-draft-sec").value;
    $("tw-draft-sec").innerHTML = draftData.sections.map(function (s) { return '<option value="' + s.id + '">' + esc(s.label) + "</option>"; }).join("");
    if (keep && draftData.sections.some(function (s) { return s.id === keep; })) $("tw-draft-sec").value = keep;
    drawDraftGrid();
  }
  function drawDraftGrid() {
    const sec = $("tw-draft-sec").value, at = {};
    draftData.slots.forEach(function (x) { if (x.section_id === sec) at[x.weekday + "|" + x.period_id] = x; });
    $("tw-draft-grid").innerHTML = "<thead><tr><th>Period</th>" + draftData.days.map(function (d) { return "<th>" + esc(d.name) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      draftData.periods.map(function (p) {
        if (p.is_break) return '<tr class="tt-break"><th scope="row">' + esc(p.name) + "<small>" + p.starts + "–" + p.ends + '</small></th><td colspan="' + draftData.days.length + '">' + esc(p.name) + "</td></tr>";
        return '<tr><th scope="row">' + esc(p.name) + "<small>" + p.starts + "–" + p.ends + "</small></th>" + draftData.days.map(function (d) {
          const c = at[d.n + "|" + p.id];
          return "<td>" + (c ? "<b>" + esc(c.subject) + "</b><small>" + esc(c.teacher || "No teacher") + "</small>" : '<span class="sd-dim">–</span>') + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody>";
  }
  $("tw-draft-sec").addEventListener("change", drawDraftGrid);
  $("tw-publish").addEventListener("click", async function () {
    if (!draftData) return;
    if (!window.confirm("Publish? The week of these " + draftData.sections.length + " sections is replaced by this draft. Teachers, students and parents see it at once.")) return;
    const r = await S.api(API + "/drafts/" + draftData.id + "/publish", { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not published.")); return; }
    S.toast("Published: " + r.body.periods + " periods in " + r.body.sections + " sections."); draftData = null; $("tw-draft").hidden = true; state();
  });
  $("tw-throw").addEventListener("click", async function () {
    if (!draftData) return;
    const r = await S.api(API + "/drafts/" + draftData.id, { method: "DELETE" });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    S.toast("Draft thrown away."); draftData = null; $("tw-draft").hidden = true; state();
  });

  // ---------------------------------------------------------------- the views
  function dayOptions(sel) { sel.innerHTML = W.days.map(function (d) { return '<option value="' + d + '">' + ALL_DAYS[d] + "</option>"; }).join(""); const t = new Date().getDay() - 1; if (W.days.indexOf(t) >= 0) sel.value = String(t); }
  async function side() {
    if (!$("tw-side-day").options.length) dayOptions($("tw-side-day"));
    const r = await S.api(API + "/day?weekday=" + $("tw-side-day").value);
    if (!r.ok) return;
    const b = r.body;
    $("tw-side").innerHTML = "<thead><tr><th>Section</th>" + b.periods.map(function (p) { return "<th" + (p.is_break ? ' class="tt-break"' : "") + ">" + esc(p.name) + "<small>" + p.starts + "</small></th>"; }).join("") + "</tr></thead><tbody>" +
      b.sections.map(function (s) {
        return '<tr><th scope="row">' + esc(s.label) + "</th>" + s.cells.map(function (c, i) {
          if (b.periods[i].is_break) return '<td class="tt-break"></td>';
          return "<td>" + (c ? "<b>" + esc(c.subject) + "</b><small>" + esc(c.teacher || "") + "</small>" : '<span class="sd-dim">–</span>') + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody>";
  }
  $("tw-side-day").addEventListener("change", side);
  async function free() {
    if (!$("tw-free-day").options.length) {
      dayOptions($("tw-free-day"));
      await needFrame();
      $("tw-free-period").innerHTML = frame.filter(function (p) { return !p.is_break; }).map(function (p) { return '<option value="' + p.id + '">' + esc(p.name) + " (" + p.starts + ")</option>"; }).join("");
    }
    if (!$("tw-free-period").value) { $("tw-free-teachers").innerHTML = '<p class="hint">No periods yet.</p>'; return; }
    const r = await S.api(API + "/free?weekday=" + $("tw-free-day").value + "&period_id=" + $("tw-free-period").value);
    if (!r.ok) return;
    const t = r.body.teachers.slice().sort(function (a, b) { return a.lessons_today - b.lessons_today; });
    $("tw-free-teachers").innerHTML = t.length ? '<ul class="hm-list">' + t.map(function (x) { return "<li><span>" + esc(x.name) + '</span><span class="hint">' + x.lessons_today + " lessons that day</span></li>"; }).join("") + "</ul>" : '<p class="hint">Nobody is free then.</p>';
    $("tw-free-secs").innerHTML = r.body.sections.length ? '<ul class="hm-list">' + r.body.sections.map(function (s) { return "<li><span>" + esc(s) + "</span></li>"; }).join("") + "</ul>" : '<p class="hint">Every section has a lesson then.</p>';
  }
  $("tw-free-day").addEventListener("change", free);
  $("tw-free-period").addEventListener("change", free);
  async function clashes() {
    const r = await S.api(API + "/clashes");
    if (!r.ok) return;
    $("tc-count").textContent = r.body.count; $("tc-count").hidden = !r.body.count;
    $("tw-clashes").innerHTML = r.body.items.length ? r.body.items.map(function (x) { return '<li><span class="status-pill ' + (x.kind === "count" ? "pending" : "dropped") + '">' + esc({ double: "Two places", busy: "Busy", day_load: "Too many", count: "Count", teacher: "Teacher", day: "Closed day" }[x.kind] || x.kind) + "</span><span>" + esc(x.text) + "</span></li>"; }).join("")
      : '<li><span class="status-pill active">No clashes</span><span>The published timetable keeps every rule.</span></li>';
  }
  $("tw-clash-again").addEventListener("click", clashes);

  // ---------------------------------------------------------------- tabs
  async function onTab(name) {
    if (!W) await state();
    if (name === "workload") workload();
    if (name === "loads" && !loadsDirty) loads();
    if (name === "busy") busyStep();
    if (name === "draft") draftStep();
    if (name === "side") side();
    if (name === "free") free();
    if (name === "clashes") clashes();
  }
  document.addEventListener("school:tab", function (e) { onTab(e.detail); });
  (async function start() { await state(); onTab((location.hash || "#periods").slice(1)); clashes(); })();
})();
