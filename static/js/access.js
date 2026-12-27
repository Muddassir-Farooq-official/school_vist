(function () {
  "use strict";
  // Access control over /api/v1/access: Roles (built-in and custom, each area None / View / Change), People (custom
  // roles and own access, until a date), Who can…, History with undo.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/access";
  let ov = null, editing = null, people = [], person = null;
  const LBL = { view: "View", change: "Change", none: "None", role: "By role" };

  function areaLabel(k) { const a = ov.areas.find(function (x) { return x.key === k; }); return a ? a.label : k; }
  function summary(areas) {
    const ks = Object.keys(areas || {});
    return ks.length ? ks.map(function (k) { return areaLabel(k) + (areas[k] === "change" ? "" : " (view)"); }).join(", ") : "Nothing yet";
  }

  // ---------------------------------------------------------------- roles
  async function load() {
    const r = await S.api(API);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    ov = r.body;
    $("ac-builtin").innerHTML = ov.builtin.map(function (b) {
      return '<li><button type="button" class="ac-role" data-built="' + b.code + '"><strong>' + esc(b.name) + "</strong><small>" + b.people + (b.people === 1 ? " person" : " people") + "</small></button></li>";
    }).join("");
    $("ac-custom").innerHTML = ov.roles.map(function (x) {
      return '<li><button type="button" class="ac-role' + (editing && editing.id === x.id ? " on" : "") + '" data-role="' + x.id + '"><strong>' + esc(x.name) + "</strong><small>" + esc(summary(x.areas)) + " · " + x.people + (x.people === 1 ? " person" : " people") + "</small></button></li>";
    }).join("") || '<li class="hint">None yet. Press <b>New role</b>, or start from a ready-made one.</li>';
    $("ac-templates").innerHTML = '<span class="hint">Start from:</span>' + ov.templates.map(function (t, i) { return '<button type="button" class="ss-chip ac-tpl" data-tpl="' + i + '">' + esc(t.name) + "</button>"; }).join("");
    $("aw-area").innerHTML = ov.areas.map(function (a) { return '<option value="' + a.key + '">' + esc(a.label) + "</option>"; }).join("");
  }
  function areaRows(levels) {
    $("ac-areas").innerHTML = ov.areas.map(function (a) {
      const v = levels[a.key] || "none";
      return "<tr><td><b>" + esc(a.label) + "</b><small class=\"hint ac-hint\">" + esc(a.hint) + '</small></td><td><div class="ac-lvls">' + ["none", "view", "change"].map(function (l) {
        const off = l === "change" && a.view_only;
        return '<label class="ac-lvl' + (off ? " off" : "") + '"><input type="radio" name="lv-' + a.key + '" value="' + l + '"' + (v === l ? " checked" : "") + (off ? " disabled" : "") + "> " + LBL[l] + "</label>";
      }).join("") + "</div></td></tr>";
    }).join("");
  }
  function openRole(x) {
    editing = x;
    $("ac-built").hidden = true; $("ac-edit").hidden = false;
    $("ac-edit-title").textContent = x ? x.name : "New role";
    $("ac-name").value = x ? x.name : ""; $("ac-desc").value = x ? x.description : "";
    $("ac-templates").hidden = !!x; $("ac-remove").hidden = !x; $("ac-members-box").hidden = !x;
    areaRows(x ? x.areas : {});
    if (x) members(x.id);
    document.querySelectorAll("#ac-custom .ac-role").forEach(function (b) { b.classList.toggle("on", !!x && b.getAttribute("data-role") === x.id); });
  }
  async function members(id) {
    const r = await S.api(API + "/roles/" + id + "/members");
    $("ac-members").innerHTML = r.ok && r.body.items.length ? r.body.items.map(function (m) { return "<li><span>" + esc(m.name) + '</span><span class="hint">' + esc(m.code) + "</span></li>"; }).join("") : '<li class="hint">Nobody has it yet.</li>';
  }
  $("ac-new").addEventListener("click", function () { openRole(null); $("ac-name").focus(); });
  $("ac-builtin").addEventListener("click", function (e) {
    const b = e.target.closest("[data-built]"); if (!b) return;
    const x = ov.builtin.find(function (y) { return y.code === b.getAttribute("data-built"); });
    $("ac-edit").hidden = true; $("ac-built").hidden = false;
    $("ac-built-title").textContent = x.name;
    $("ac-built-areas").innerHTML = x.areas.map(function (k) { return "<li><span>" + esc(areaLabel(k)) + '</span><span class="status-pill active">Change</span></li>'; }).join("") || '<li class="hint">Only their own pages (their week, messages, pay slips).</li>';
  });
  $("ac-custom").addEventListener("click", function (e) { const b = e.target.closest("[data-role]"); if (b) openRole(ov.roles.find(function (y) { return y.id === b.getAttribute("data-role"); })); });
  $("ac-templates").addEventListener("click", function (e) {
    const b = e.target.closest("[data-tpl]"); if (!b) return;
    const t = ov.templates[Number(b.getAttribute("data-tpl"))];
    $("ac-name").value = t.name; $("ac-desc").value = t.description; areaRows(t.areas);
  });
  function levels() {
    const out = {};
    ov.areas.forEach(function (a) { const c = document.querySelector('input[name="lv-' + a.key + '"]:checked'); if (c && c.value !== "none") out[a.key] = c.value; });
    return out;
  }
  $("ac-save").addEventListener("click", async function () {
    const body = { name: $("ac-name").value.trim(), description: $("ac-desc").value.trim(), areas: levels() };
    if (body.name.length < 2) { S.form.error($("ac-name"), "Give the role a name."); return; }
    S.form.error($("ac-name"), "");
    const r = await S.api(API + "/roles" + (editing ? "/" + editing.id : ""), { method: editing ? "PUT" : "POST", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(editing ? "Saved. It works at once for everyone with this role." : "Role made. Give it to people on the People tab.");
    const id = editing ? editing.id : r.body.id;
    await load(); openRole(ov.roles.find(function (y) { return y.id === id; }));
  });
  $("ac-remove").addEventListener("click", async function () {
    if (!editing || !window.confirm("Remove the role " + editing.name + "? Its people lose what it gave them (you can undo it on History).")) return;
    const r = await S.api(API + "/roles/" + editing.id, { method: "DELETE" });
    if (!r.ok) { S.toast(S.message(r.body, "Not removed.")); return; }
    S.toast("Removed."); editing = null; $("ac-edit").hidden = true; load();
  });

  // ---------------------------------------------------------------- people
  async function loadPeople() {
    const r = await S.api(API + "/people");
    if (!r.ok) return;
    people = r.body.items; drawPeople();
  }
  function drawPeople() {
    const q = $("ap-q").value.trim().toLowerCase();
    $("ap-list").innerHTML = people.filter(function (p) { return !q || p.name.toLowerCase().indexOf(q) >= 0 || p.code.toLowerCase().indexOf(q) >= 0; }).map(function (p) {
      const extra = p.office_roles.concat(p.own ? ["own access"] : []);
      return '<li><button type="button" class="ac-role' + (person && person.id === p.id ? " on" : "") + '" data-person="' + p.id + '"><strong>' + esc(p.name) + "</strong><small>" + esc(p.code + " · " + (p.roles.join(", ") || "no built-in role") + (extra.length ? " + " + extra.join(", ") : "")) + "</small></button></li>";
    }).join("") || '<li class="hint">Nobody found.</li>';
  }
  $("ap-q").addEventListener("input", drawPeople);
  $("ap-list").addEventListener("click", function (e) { const b = e.target.closest("[data-person]"); if (b) openPerson(b.getAttribute("data-person")); });
  async function openPerson(id) {
    const r = await S.api(API + "/people/" + id);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    person = r.body; drawPeople();
    $("ap-edit").hidden = false;
    $("ap-name").textContent = person.name; $("ap-roles").textContent = person.code + " · " + (person.roles.join(", ") || "no built-in role");
    const me = (people.find(function (p) { return p.id === id; }) || {}).is_me;
    const locked = person.is_admin ? "A school admin has every area already; their access is not changed here." : me ? "Nobody changes their own access." : "";
    $("ap-locked").hidden = !locked; $("ap-locked").textContent = locked; $("ap-form").hidden = !!locked;
    if (locked) return;
    $("ap-office").innerHTML = ov.roles.map(function (x) {
      return '<label class="check"><input type="checkbox" value="' + x.id + '"' + (person.office_roles.indexOf(x.id) >= 0 ? " checked" : "") + "> " + esc(x.name) + ' <small class="hint">' + esc(summary(x.areas)) + "</small></label>";
    }).join("") || '<p class="hint">No custom roles yet (Roles tab).</p>';
    $("ap-areas").innerHTML = person.areas.map(function (a) {
      const own = person.own[a.key] || {}, now = a.level || (a.builtin.length ? "role" : "");
      const view_only = (ov.areas.find(function (x) { return x.key === a.key; }) || {}).view_only;
      return '<tr data-area="' + a.key + '"><td><b>' + esc(a.label) + "</b></td><td>" + (now ? '<span class="status-pill ' + (now === "change" ? "active" : now === "role" ? "" : "pending") + '">' + LBL[now] + "</span>" : '<span class="sd-dim">–</span>') +
        "</td><td><small>" + esc(a.builtin.concat(a.from).join(", ") || "-") + '</small></td><td><select data-k="level"><option value="">As the roles give</option><option value="view"' + (own.level === "view" ? " selected" : "") + ">View</option>" +
        (view_only ? "" : '<option value="change"' + (own.level === "change" ? " selected" : "") + ">Change</option>") + '<option value="none"' + (own.level === "none" ? " selected" : "") + ">None (take away)</option></select></td>" +
        '<td><input type="date" data-k="until" value="' + esc(own.until || "") + '" aria-label="Until"></td></tr>';
    }).join("");
  }
  $("ap-save").addEventListener("click", async function () {
    if (!person) return;
    const own = {};
    $("ap-areas").querySelectorAll("tr[data-area]").forEach(function (tr) {
      const lvl = tr.querySelector('[data-k="level"]').value;
      if (lvl) own[tr.getAttribute("data-area")] = { level: lvl, until: tr.querySelector('[data-k="until"]').value || null };
    });
    const office = Array.prototype.map.call($("ap-office").querySelectorAll("input:checked"), function (i) { return i.value; });
    const r = await S.api(API + "/people/" + person.id, { method: "PUT", json: { office_roles: office, own: own } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast("Saved. It works at once."); await loadPeople(); openPerson(person.id); load();
  });

  // ---------------------------------------------------------------- who can, history
  async function who() {
    const r = await S.api(API + "/who?area=" + $("aw-area").value);
    if (!r.ok) return;
    $("aw-rows").innerHTML = r.body.items.map(function (x) {
      return "<tr><td><b>" + esc(x.name) + '</b> <small class="hint">' + esc(x.code) + '</small></td><td><span class="status-pill ' + (x.level === "change" ? "active" : "pending") + '">' + LBL[x.level] + "</span></td><td>" + esc(x.from.join(", ")) + "</td></tr>";
    }).join("") || '<tr><td colspan="3" class="hint">Nobody but school admins.</td></tr>';
  }
  $("aw-area").addEventListener("change", who);
  async function history() {
    const r = await S.api(API + "/history");
    if (!r.ok) return;
    $("ah-rows").innerHTML = r.body.items.map(function (x) {
      return '<li><span><b>' + esc(x.summary) + "</b><small>" + esc(S.dates.dmy(x.at.slice(0, 10)) + " " + x.at.slice(11, 16) + (x.by ? " · " + x.by : "") + (x.undone ? " · undone" : "")) + "</small></span>" +
        (x.can_undo ? '<button type="button" class="btn small" data-undo="' + x.id + '">Undo</button>' : '<span class="status-pill">Undone</span>') + "</li>";
    }).join("") || '<li class="hint">No changes yet.</li>';
  }
  $("ah-rows").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-undo]"); if (!b || !window.confirm("Put this change back as it was?")) return;
    const r = await S.api(API + "/history/" + b.getAttribute("data-undo") + "/undo", { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not undone.")); return; }
    S.toast("Undone."); history(); load(); loadPeople();
  });

  document.addEventListener("school:tab", function (e) {
    if (e.detail === "people") loadPeople();
    if (e.detail === "who") who();
    if (e.detail === "history") history();
  });
  (async function start() {
    await load();
    const t = (location.hash || "").slice(1);
    if (t === "people") loadPeople();
    if (t === "who") who();
    if (t === "history") history();
  })();
})();
