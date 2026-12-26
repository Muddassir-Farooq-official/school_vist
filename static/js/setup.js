(function () {
  "use strict";
  // School setup (school admins): six tabs over /api/v1/setup. Every change is saved straight away and the page reloads
  // its data, so what is shown is always what is stored.
  const S = window.School;
  const API = "/api/v1/setup";
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let data = null, sectionsSession = null;

  async function call(path, method, json) {
    const r = await S.api(API + path, { method: method, json: json });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return null; }
    return r.body || {};
  }
  async function load() {
    const r = await S.api(API + (sectionsSession ? "?session_id=" + sectionsSession : ""));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the setup.")); return; }
    data = r.body;
    draw();
  }
  function after(saved, text) { if (saved) { if (text) S.toast(text); load(); } }

  // ------------------------------------------------------------ tabs
  document.querySelectorAll("[data-tab]").forEach(function (b) {
    b.addEventListener("click", function () {
      document.querySelectorAll("[data-tab]").forEach(function (x) { x.setAttribute("aria-selected", x === b ? "true" : "false"); });
      document.querySelectorAll("[data-panel]").forEach(function (p) { p.hidden = p.getAttribute("data-panel") !== b.getAttribute("data-tab"); });
      if (history.replaceState) history.replaceState(null, "", "#" + b.getAttribute("data-tab"));
    });
  });
  // /admin/setup#sections (from the home page's checklist) opens that tab
  const wanted = document.querySelector('[data-tab="' + (location.hash || "").slice(1) + '"]');
  if (wanted) wanted.click();

  function draw() {
    $("su-missing").hidden = !data.missing.length;
    $("su-missing").textContent = data.missing.length ? "Still to set up: " + data.missing.join("; ") + "." : "";
    drawSchool(); drawCampuses(); drawSessions(); drawClasses(); drawSubjects(); drawSections();
  }

  // ------------------------------------------------------------ 1. the school
  const SC = { name: "sc-name", short_name: "sc-short", registration_no: "sc-reg", board: "sc-board", address: "sc-address", city: "sc-city",
    phone: "sc-phone", email: "sc-email", website: "sc-web", principal_name: "sc-principal" };
  function drawSchool() {
    Object.keys(SC).forEach(function (k) { if (document.activeElement !== $(SC[k])) $(SC[k]).value = (data.school && data.school[k]) || ""; });
    $("sc-students-sign-in").checked = !!(data.school && data.school.students_sign_in);
    const logo = data.school && data.school.logo;
    $("sc-logo").hidden = !logo; $("sc-logo-remove").hidden = !logo;
    if (logo) $("sc-logo").src = "/school-logo?v=" + encodeURIComponent(logo);
    drawColour();
  }
  // the school's colour: the logo's own colour, a few ready ones, or any colour
  const READY = ["#1d4ed8", "#0f766e", "#15803d", "#7c3aed", "#be123c", "#c2410c", "#0e7490", "#111827"];
  let colour = "";
  function drawColour() {
    const sc = data.school || {};
    colour = sc.brand_color || "";
    const opts = (sc.logo_colour ? [["", sc.logo_colour, "The logo's colour"]] : [["", "#2563eb", "Blue (no logo yet)"]])
      .concat(READY.filter(function (c) { return c !== sc.logo_colour; }).map(function (c) { return [c, c, c]; }));
    $("sc-swatches").innerHTML = opts.map(function (o) {
      return '<button type="button" class="swatch" data-colour="' + o[0] + '" style="background:' + o[1] + '" title="' + esc(o[2]) + '" aria-label="' + esc(o[2]) + '" aria-pressed="' + (colour === o[0] ? "true" : "false") + '"></button>';
    }).join("") + '<label class="colour-pick"><input type="color" id="sc-colour-any" value="' + (colour || sc.colour || "#2563eb") + '" aria-label="Any colour"> Any colour</label>';
    $("sc-colour-hint").textContent = (colour ? "Chosen: " + colour + "." : sc.logo_colour ? "The logo's colour is used." : "Blue is used until you choose.") +
      " Buttons, links and the menu use it, for everyone who signs in. Press Save to keep a change.";
  }
  $("sc-swatches").addEventListener("click", function (e) {
    const b = e.target.closest("[data-colour]"); if (!b) return;
    colour = b.getAttribute("data-colour");
    $("sc-swatches").querySelectorAll(".swatch").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    document.documentElement.style.setProperty("--accent", b.style.background);
  });
  $("sc-swatches").addEventListener("input", function (e) {
    if (e.target.id !== "sc-colour-any") return;
    colour = e.target.value;
    $("sc-swatches").querySelectorAll(".swatch").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
    document.documentElement.style.setProperty("--accent", colour);
  });
  $("sc-logo-file").addEventListener("change", async function () {
    const f = $("sc-logo-file").files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    let r; try { r = await fetch("/api/v1/setup/logo", { method: "POST", body: fd, credentials: "same-origin" }); } catch (e) { S.toast("No connection."); return; }
    const body = await r.json().catch(function () { return null; });
    $("sc-logo-file").value = "";
    if (!r.ok) { S.toast(S.message(body, "The logo was not accepted.")); return; }
    S.toast("Logo saved."); load();
  });
  $("sc-logo-remove").addEventListener("click", async function () { after(await call("/logo", "DELETE"), "Logo removed."); });
  $("sc-save").addEventListener("click", async function () {
    const body = {}; Object.keys(SC).forEach(function (k) { body[k] = $(SC[k]).value.trim(); });
    body.students_sign_in = $("sc-students-sign-in").checked;
    body.brand_color = colour;
    const ok = await call("/school", "PUT", body);
    after(ok, "School details saved.");
    if (ok) setTimeout(function () { location.reload(); }, 700);       // every shade of the new colour comes from the server
  });

  // ------------------------------------------------------------ 2. campuses
  function drawCampuses() {
    $("cp-list").innerHTML = data.campuses.map(function (c) {
      return '<div class="item" data-campus="' + c.id + '"><div class="grid3">' +
        '<div><label>Name</label><input data-k="name" maxlength="100" value="' + esc(c.name) + '"></div>' +
        '<div><label>Address</label><input data-k="address" maxlength="250" value="' + esc(c.address) + '"></div>' +
        '<div><label>Phone</label><input data-k="phone" maxlength="40" value="' + esc(c.phone) + '"></div></div>' +
        '<div class="row"><label class="row"><input type="checkbox" data-k="is_active"' + (c.is_active ? " checked" : "") + ' style="width:auto"> Open</label>' +
        '<button type="button" class="btn small" data-save>Save</button><button type="button" class="btn small danger" data-remove>Remove</button></div></div>';
    }).join("") || '<p class="hint">No campuses yet.</p>';
  }
  $("cp-list").addEventListener("click", async function (e) {
    const box = e.target.closest("[data-campus]"); if (!box) return;
    const id = box.getAttribute("data-campus");
    const v = function (k) { return box.querySelector('[data-k="' + k + '"]'); };
    if (e.target.matches("[data-save]")) {
      after(await call("/campuses/" + id, "PATCH", { name: v("name").value, address: v("address").value, phone: v("phone").value, is_active: v("is_active").checked }), "Campus saved.");
    } else if (e.target.matches("[data-remove]")) {
      if (!confirm("Remove the campus " + v("name").value + "?")) return;
      after(await call("/campuses/" + id, "DELETE"), "Campus removed.");
    }
  });
  $("cp-add").addEventListener("click", async function () {
    const saved = await call("/campuses", "POST", { name: $("cp-name").value, address: $("cp-address").value, phone: $("cp-phone").value });
    if (saved) { $("cp-name").value = $("cp-address").value = $("cp-phone").value = ""; }
    after(saved, "Campus added.");
  });

  // ------------------------------------------------------------ 3. sessions
  function fmt(iso) { const d = new Date(iso + "T00:00:00"); return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); }
  function drawSessions() {
    $("ss-list").innerHTML = data.sessions.map(function (s) {
      return '<div class="item" data-session="' + s.id + '"><div class="item-head"><div><strong>' + esc(s.name) + "</strong> " +
        (s.is_current ? '<span class="badge">Current</span>' : "") + '<br><small class="hint">' + fmt(s.starts_on) + " to " + fmt(s.ends_on) + "</small></div>" +
        '<div class="row">' + (s.is_current ? "" : '<button type="button" class="btn small" data-current>Make current</button>') + "</div></div>" +
        '<div class="grid3"><div><label>Starts</label><input type="date" data-k="starts_on" value="' + s.starts_on + '"></div>' +
        '<div><label>Ends</label><input type="date" data-k="ends_on" value="' + s.ends_on + '"></div>' +
        '<div><label>Name</label><input data-k="name" maxlength="20" value="' + esc(s.name) + '"></div></div>' +
        '<button type="button" class="btn small" data-save>Save dates</button></div>';
    }).join("") || '<p class="hint">No sessions yet. The first one you add becomes current.</p>';
  }
  $("ss-list").addEventListener("click", async function (e) {
    const box = e.target.closest("[data-session]"); if (!box) return;
    const id = box.getAttribute("data-session");
    const v = function (k) { return box.querySelector('[data-k="' + k + '"]').value; };
    if (e.target.matches("[data-current]")) after(await call("/sessions/" + id + "/current", "POST"), "Current session changed.");
    else if (e.target.matches("[data-save]")) after(await call("/sessions/" + id, "PATCH", { name: v("name"), starts_on: v("starts_on"), ends_on: v("ends_on") }), "Session saved.");
  });
  $("ss-add").addEventListener("click", async function () {
    if (!$("ss-start").value || !$("ss-end").value) { S.toast("Choose the first and last day of the session."); return; }
    after(await call("/sessions", "POST", { name: $("ss-name").value, starts_on: $("ss-start").value, ends_on: $("ss-end").value }), "Session added.");
  });

  // ------------------------------------------------------------ 4. classes and groups
  function drawClasses() {
    if (!$("cl-stage").options.length) $("cl-stage").innerHTML = data.stages.map(function (s) { return '<option value="' + s.code + '">' + esc(s.label) + "</option>"; }).join("");
    const n = data.classes.length;
    $("cl-list").innerHTML = data.classes.map(function (c, i) {
      const next = '<option value="">Leaves school after this class</option>' + data.classes.filter(function (o) { return o.id !== c.id; }).map(function (o) {
        return '<option value="' + o.id + '"' + (o.id === c.next_class_id ? " selected" : "") + ">Moves up to " + esc(o.name) + "</option>"; }).join("");
      return '<div class="item" data-class="' + c.id + '"><div class="item-head"><strong>' + (i + 1) + ". " + esc(c.name) + "</strong>" +
        '<div class="row"><button type="button" class="btn small" data-up' + (i === 0 ? " disabled" : "") + ' aria-label="Move up">&#8593;</button>' +
        '<button type="button" class="btn small" data-down' + (i === n - 1 ? " disabled" : "") + ' aria-label="Move down">&#8595;</button></div></div>' +
        '<div class="grid3"><div><label>Name</label><input data-k="name" maxlength="40" value="' + esc(c.name) + '"></div>' +
        '<div><label>Kind</label><select data-k="stage">' + data.stages.map(function (s) { return '<option value="' + s.code + '"' + (s.code === c.stage ? " selected" : "") + ">" + esc(s.label) + "</option>"; }).join("") + "</select></div>" +
        '<div><label>At promotion</label><select data-k="next">' + next + "</select></div></div>" +
        '<div class="row"><button type="button" class="btn small" data-save>Save</button><button type="button" class="btn small danger" data-remove>Remove</button></div>' +
        '<div class="chips">' + c.groups.map(function (g) { return '<span class="chip" data-group="' + g.id + '">' + esc(g.name) +
          '<button type="button" data-rename aria-label="Rename ' + esc(g.name) + '">&#9998;</button><button type="button" data-ungroup aria-label="Remove ' + esc(g.name) + '">&times;</button></span>'; }).join("") +
        '<button type="button" class="btn small" data-addgroup>+ Group</button></div></div>';
    }).join("") || '<p class="hint">No classes yet. Add them lowest first, e.g. Playgroup, Nursery, Prep, Class 1 ...</p>';
  }
  $("cl-list").addEventListener("click", async function (e) {
    const box = e.target.closest("[data-class]"); if (!box) return;
    const id = box.getAttribute("data-class");
    const v = function (k) { return box.querySelector('[data-k="' + k + '"]').value; };
    const ids = data.classes.map(function (c) { return c.id; });
    const i = ids.indexOf(id);
    if (e.target.matches("[data-up],[data-down]")) {
      const j = e.target.matches("[data-up]") ? i - 1 : i + 1;
      ids[i] = ids[j]; ids[j] = id;
      if (confirm("Reorder the classes? Each class will move up to the one after it at promotion.")) after(await call("/classes/order", "PUT", { class_ids: ids }), "Order saved.");
    } else if (e.target.matches("[data-save]")) {
      const next = v("next");
      after(await call("/classes/" + id, "PATCH", { name: v("name"), stage: v("stage"), next_class_id: next || null, leaves_school: !next }), "Class saved.");
    } else if (e.target.matches("[data-remove]")) {
      if (confirm("Remove the class " + v("name") + " with its groups and subjects?")) after(await call("/classes/" + id, "DELETE"), "Class removed.");
    } else if (e.target.matches("[data-addgroup]")) {
      const name = prompt("Name of the new group (e.g. Science, Pre-Medical):");
      if (name && name.trim()) after(await call("/classes/" + id + "/groups", "POST", { name: name.trim() }), "Group added.");
    } else if (e.target.matches("[data-rename]")) {
      const g = e.target.closest("[data-group]");
      const name = prompt("New name for this group:", g.firstChild.textContent);
      if (name && name.trim()) after(await call("/groups/" + g.getAttribute("data-group"), "PATCH", { name: name.trim() }), "Group renamed.");
    } else if (e.target.matches("[data-ungroup]")) {
      const g = e.target.closest("[data-group]");
      if (confirm("Remove the group " + g.firstChild.textContent + " and its own subjects?")) after(await call("/groups/" + g.getAttribute("data-group"), "DELETE"), "Group removed.");
    }
  });
  $("cl-add").addEventListener("click", async function () {
    const saved = await call("/classes", "POST", { name: $("cl-name").value, stage: $("cl-stage").value });
    if (saved) $("cl-name").value = "";
    after(saved, "Class added.");
  });

  // ------------------------------------------------------------ 5. subjects
  function drawSubjects() {
    const sel = $("sb-class"), keep = sel.value;
    sel.innerHTML = data.classes.map(function (c) { return '<option value="' + c.id + '">' + esc(c.name) + "</option>"; }).join("");
    if (keep && data.classes.some(function (c) { return c.id === keep; })) sel.value = keep;
    const c = data.classes.find(function (x) { return x.id === sel.value; });
    $("sb-addrow").disabled = !c;
    if (!c) { $("sb-rows").innerHTML = '<tr><td colspan="6" class="hint">Add classes first.</td></tr>'; return; }
    $("sb-rows").innerHTML = c.subjects.map(function (s) { return subjectRow(c, s); }).join("") || '<tr><td colspan="6" class="hint">No subjects yet.</td></tr>';
  }
  function subjectRow(c, s) {
    s = s || { id: "", name: "", group_id: null, total_marks: 100, pass_marks: 33, practical_marks: 0 };
    const groups = '<option value="">' + (c.groups.length ? "Every group" : "The whole class") + "</option>" + c.groups.map(function (g) {
      return '<option value="' + g.id + '"' + (g.id === s.group_id ? " selected" : "") + ">" + esc(g.name) + "</option>"; }).join("");
    return '<tr data-subject="' + s.id + '"><td data-label="Subject" class="wide-cell"><input data-k="name" maxlength="60" value="' + esc(s.name) + '" aria-label="Subject"></td>' +
      '<td data-label="For" class="wide-cell"><select data-k="group">' + groups + "</select></td>" +
      '<td data-label="Total"><input class="num" type="number" min="1" data-k="total" value="' + s.total_marks + '" aria-label="Total marks"></td>' +
      '<td data-label="Pass"><input class="num" type="number" min="0" data-k="pass" value="' + s.pass_marks + '" aria-label="Pass marks"></td>' +
      '<td data-label="Practical"><input class="num" type="number" min="0" data-k="practical" value="' + s.practical_marks + '" aria-label="Practical marks"></td>' +
      '<td class="row"><button type="button" class="btn small" data-save>Save</button>' + (s.id ? '<button type="button" class="btn small danger" data-remove>Remove</button>' : "") + "</td></tr>";
  }
  $("sb-class").addEventListener("change", drawSubjects);
  $("sb-addrow").addEventListener("click", function () {
    const c = data.classes.find(function (x) { return x.id === $("sb-class").value; });
    const empty = $("sb-rows").querySelector("td[colspan]"); if (empty) empty.parentNode.remove();
    $("sb-rows").insertAdjacentHTML("beforeend", subjectRow(c, null));
  });
  $("sb-rows").addEventListener("click", async function (e) {
    const tr = e.target.closest("[data-subject]"); if (!tr) return;
    const id = tr.getAttribute("data-subject");
    const v = function (k) { return tr.querySelector('[data-k="' + k + '"]').value; };
    if (e.target.matches("[data-save]")) {
      const body = { name: v("name"), group_id: v("group") || null, total_marks: Number(v("total")), pass_marks: Number(v("pass")), practical_marks: Number(v("practical")) };
      after(id ? await call("/subjects/" + id, "PATCH", body) : await call("/classes/" + $("sb-class").value + "/subjects", "POST", body), "Subject saved.");
    } else if (e.target.matches("[data-remove]")) {
      if (confirm("Remove the subject " + v("name") + "?")) after(await call("/subjects/" + id, "DELETE"), "Subject removed.");
    }
  });

  // ------------------------------------------------------------ 6. sections
  const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  function drawSections() {
    const sel = $("sx-session");
    sel.innerHTML = data.sessions.map(function (s) { return '<option value="' + s.id + '">' + esc(s.name) + (s.is_current ? " (current)" : "") + "</option>"; }).join("");
    sel.value = data.sections_session_id || "";
    const others = data.sessions.filter(function (s) { return s.id !== sel.value; });
    $("sx-copy-box").hidden = !others.length || data.sections.length > 0;
    $("sx-copy").innerHTML = others.map(function (s) { return '<option value="' + s.id + '">' + esc(s.name) + "</option>"; }).join("");
    if (!data.sessions.length || !data.campuses.length || !data.classes.length) {
      $("sx-table").innerHTML = '<tbody><tr><td class="hint">Add a campus, a session and the classes first.</td></tr></tbody>'; return;
    }
    const rows = [];
    data.classes.forEach(function (c) {
      if (c.groups.length) c.groups.forEach(function (g) { rows.push({ c: c, g: g, label: c.name + " \u00b7 " + g.name }); });
      else rows.push({ c: c, g: null, label: c.name });
    });
    $("sx-table").innerHTML = "<thead><tr><th>Class</th>" + data.campuses.map(function (k) { return "<th>" + esc(k.name) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      rows.map(function (r) {
        return "<tr><td>" + esc(r.label) + "</td>" + data.campuses.map(function (k) {
          const n = data.sections.filter(function (x) { return x.class_id === r.c.id && x.campus_id === k.id && x.group_id === (r.g ? r.g.id : null); }).length;
          return '<td><input class="cell-num" type="number" min="0" max="26" value="' + n + '" data-class="' + r.c.id + '" data-group="' + (r.g ? r.g.id : "") + '" data-campus="' + k.id +
            '" aria-label="Sections of ' + esc(r.label) + " at " + esc(k.name) + '"><span class="letters">' + (n ? LETTERS.slice(0, n).split("").join(", ") : "none") + "</span></td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody>";
  }
  $("sx-session").addEventListener("change", function () { sectionsSession = $("sx-session").value; load(); });
  $("sx-table").addEventListener("change", async function (e) {
    const inp = e.target.closest("input[data-campus]"); if (!inp) return;
    const n = Math.max(0, Math.min(26, Number(inp.value) || 0));
    after(await call("/sections", "PUT", { session_id: $("sx-session").value, campus_id: inp.getAttribute("data-campus"), class_id: inp.getAttribute("data-class"),
      group_id: inp.getAttribute("data-group") || null, count: n }), "Sections saved.");
  });
  $("sx-copy-btn").addEventListener("click", async function () {
    const r = await call("/sessions/" + $("sx-session").value + "/copy-sections", "POST", { from_session_id: $("sx-copy").value });
    after(r, r ? r.copied + " sections copied." : "");
  });

  load();
})();
