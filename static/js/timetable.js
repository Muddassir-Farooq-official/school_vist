(function () {
  "use strict";
  // The timetable: a teacher's own week, a section's week (school admins change it cell by cell), a child's week; the periods.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ROLES = $("tt").getAttribute("data-roles").split(",");
  const OFFICE = ["ADMIN", "PRINCIPAL", "CAMPUS_HEAD"].some(function (r) { return ROLES.indexOf(r) >= 0; });
  const TEACHER = ROLES.indexOf("TEACHER") >= 0;
  let week = null, periods = null;

  function draw(w, editable, mine) {
    week = w;
    const today = new Date().getDay() - 1;
    $("tt-empty").hidden = w.rows.length > 0;
    $("tt-empty").textContent = "No periods yet." + (OFFICE ? " A school admin sets them above." : "");
    $("tt-grid").innerHTML = w.rows.length ? "<thead><tr><th>Period</th>" + w.days.map(function (d, i) { return "<th" + (i === today ? ' class="tt-today"' : "") + ">" + esc(d) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      w.rows.map(function (p) {
        if (p.is_break) return '<tr class="tt-break"><th scope="row">' + esc(p.name) + "<small>" + p.starts + "–" + p.ends + '</small></th><td colspan="' + w.days.length + '">' + esc(p.name) + "</td></tr>";
        return '<tr><th scope="row">' + esc(p.name) + "<small>" + p.starts + "–" + p.ends + "</small></th>" + p.cells.map(function (c, d) {
          const body = c ? "<b>" + esc(c.subject) + "</b><small>" + esc(mine ? c.section : c.teacher || "No teacher yet") + "</small>" : '<span class="sd-dim">–</span>';
          return "<td" + (d === today ? ' class="tt-today"' : "") + ">" + (editable ? '<select data-day="' + d + '" data-period="' + p.id + '" aria-label="' + esc(w.days[d] + " period " + p.name) + '"><option value="">Free</option>' +
            w.subjects.map(function (s) { return '<option value="' + s.id + '"' + (c && c.subject_id === s.id ? " selected" : "") + ">" + esc(s.name + (s.teacher ? " · " + s.teacher : "")) + "</option>"; }).join("") + "</select>" : body) + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody>" : "";
  }
  async function show() {
    const v = $("tt-who").value;
    if (v === "me") {
      const r = await S.api("/api/v1/timetable/me");
      if (!r.ok) return;
      $("tt-hint").textContent = r.body.lessons + " lessons a week.";
      draw(r.body, false, true);
    } else if (v) {
      const r = await S.api("/api/v1/timetable/sections/" + v);
      if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
      $("tt-hint").textContent = r.body.can_change ? "Choose the subject of each period; its teacher comes from Subject teachers. A teacher cannot be in two places at once." : "";
      draw(r.body, r.body.can_change, false);
    }
    $("tt-pick").hidden = $("tt-who-box").hidden && !$("tt-hint").textContent;
  }
  $("tt-who").addEventListener("change", show);
  $("tt-grid").addEventListener("change", async function (e) {
    const sel = e.target.closest("select[data-day]"); if (!sel) return;
    const r = await S.api("/api/v1/timetable/sections/" + $("tt-who").value, { method: "PUT", json: { weekday: Number(sel.getAttribute("data-day")), period_id: sel.getAttribute("data-period"), subject_id: sel.value || null } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); show(); return; }
    S.toast("Saved.");
  });

  // ---------------------------------------------------------------- the periods (school admins)
  function periodRow(p) {
    return '<tr><td><input data-k="name" maxlength="30" value="' + esc(p.name) + '"></td><td><input data-k="starts" type="time" value="' + esc(p.starts) + '"></td><td><input data-k="ends" type="time" value="' + esc(p.ends) +
      '"></td><td><input data-k="is_break" type="checkbox"' + (p.is_break ? " checked" : "") + ' aria-label="Break"></td><td><button type="button" class="btn small danger" data-drop>Remove</button></td>' + (p.id ? '<td hidden data-id="' + p.id + '"></td>' : "") + "</tr>";
  }
  $("tp-add").addEventListener("click", function () {
    const last = periods && periods.length ? periods[periods.length - 1].ends : "08:00";
    $("tp-rows").insertAdjacentHTML("beforeend", periodRow({ name: String($("tp-rows").children.length + 1), starts: last, ends: last, is_break: false }));
  });
  $("tp-rows").addEventListener("click", function (e) { if (e.target.closest("[data-drop]")) e.target.closest("tr").remove(); });
  $("tp-save").addEventListener("click", async function () {
    const rows = Array.prototype.map.call($("tp-rows").querySelectorAll("tr"), function (tr) {
      const v = function (k) { return tr.querySelector('[data-k="' + k + '"]'); }, id = tr.querySelector("[data-id]");
      return { id: id ? id.getAttribute("data-id") : null, name: v("name").value.trim(), starts: v("starts").value, ends: v("ends").value, is_break: v("is_break").checked };
    });
    const r = await S.api("/api/v1/timetable/periods", { method: "PUT", json: { periods: rows } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast("Periods saved."); start();
  });

  async function start() {
    const p = await S.api("/api/v1/timetable/periods");
    if (p.ok) {
      periods = p.body.periods;
      $("tt-periods").hidden = !p.body.can_change;
      $("tp-rows").innerHTML = periods.map(periodRow).join("");
    }
    const opts = [];
    if (TEACHER) opts.push(["me", "My week"]);
    if (OFFICE || TEACHER) {
      const r = await S.api("/api/v1/attendance/day");
      if (r.ok) r.body.sections.forEach(function (x) { opts.push([x.id, x.label + " · " + x.campus]); });
      if (TEACHER && !OFFICE) {
        const d = await S.api("/api/v1/diary/sections");
        if (d.ok) d.body.sections.forEach(function (x) { if (!opts.some(function (o) { return o[0] === x.id; })) opts.push([x.id, x.label]); });
      }
    } else {
      const r = await S.api("/api/v1/diary-mine");
      if (r.ok) r.body.children.forEach(function (c) { opts.push([c.section_id, c.name + " · " + c.section]); });
    }
    const keep = $("tt-who").value;
    $("tt-who").innerHTML = opts.map(function (o) { return '<option value="' + o[0] + '">' + esc(o[1]) + "</option>"; }).join("");
    if (keep) $("tt-who").value = keep;
    $("tt-who-box").hidden = opts.length < 2;
    if (opts.length) show(); else { $("tt-empty").hidden = false; $("tt-empty").textContent = "Nothing to show yet."; }
  }
  start();
})();
