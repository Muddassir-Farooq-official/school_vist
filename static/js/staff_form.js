(function () {
  "use strict";
  // Add an employee, or open one as vist_lms's employee sheet: Overview, Pay & advances, Edit details, Job, status & access.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let ID = $("sp").getAttribute("data-id");
  let opts = null, rec = null, tab = "overview", changedHere = false;
  const EMBED = new URLSearchParams(location.search).get("embed") === "1" && window.parent !== window;
  const tell = function (type, extra) { if (EMBED) window.parent.postMessage(Object.assign({ type: type }, extra || {}), location.origin); };
  const close = function () { tell("student-sheet:close", { changed: changedHere }); };
  if (EMBED) {
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });
    const x = $("sp-embed-close"); if (x) x.addEventListener("click", close);
    document.querySelectorAll("#sp-pay-links a, #sp-act-att").forEach(function (a) { a.target = "_top"; });
  }
  function ini(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function roles() { return Array.prototype.map.call($("f-roles").querySelectorAll("input:checked:not([data-office])"), function (i) { return i.value; }); }
  function officeRoles() { return Array.prototype.map.call($("f-roles").querySelectorAll("input[data-office]:checked"), function (i) { return i.value; }); }
  function headBox() { const on = $("f-signs").checked; $("f-roles").hidden = !on; $("f-signs-hint").hidden = on; }
  function cred(who, code, pw) {
    $("pw-who").textContent = who; $("pw-code").textContent = code; $("pw-pass").textContent = pw;
    $("sp-pw").hidden = false; $("sp-pw").scrollIntoView({ behavior: "smooth", block: "center" });
  }
  function dl(rows) {
    const out = rows.filter(function (r) { return r[1] != null && r[1] !== ""; }).map(function (r) { return "<div><dt>" + esc(r[0]) + "</dt><dd>" + esc(r[1]) + "</dd></div>"; }).join("");
    return out || '<div><dd class="hint">Nothing written yet.</dd></div>';
  }
  function kpi(label, value, sub, bad) { return '<div class="ss-kpi' + (bad ? " bad" : "") + '"><span>' + esc(label) + "</span><strong>" + esc(value) + "</strong><small>" + esc(sub || "") + "</small></div>"; }

  // ---------------------------------------------------------------- tabs (the address keeps the tab: /staff/<id>#pay)
  const TABS = ["overview", "pay", "edit", "access"];
  function showTab(t) {
    tab = TABS.indexOf(t) >= 0 ? t : "overview";
    document.querySelectorAll("#sp [data-tab]").forEach(function (el) {
      if (el.classList.contains("ss-tab")) { const on = el.getAttribute("data-tab") === tab; el.classList.toggle("active", on); el.setAttribute("aria-selected", on ? "true" : "false"); }
      else if (!el.closest(".sp-blocks") || el.classList.contains("sp-blocks")) el.hidden = el.getAttribute("data-tab") !== tab;
    });
    $("sp-bar").hidden = !(rec && rec.can_change && (tab === "edit" || tab === "access"));
    $("f-save").textContent = tab === "access" ? "Save the access" : "Save changes";
    if (tab === "pay") drawPay();
    if (location.hash !== "#" + tab) history.replaceState(null, "", location.pathname + location.search + (tab === "overview" ? "" : "#" + tab));
  }
  $("sp-tabs").addEventListener("click", function (e) { const b = e.target.closest(".ss-tab"); if (b) showTab(b.getAttribute("data-tab")); });
  $("sp-act-print").addEventListener("click", function () { window.print(); });
  $("sp-act-access").addEventListener("click", function () { showTab("access"); });
  $("sp-close").addEventListener("click", function (e) { if (EMBED) { e.preventDefault(); close(); } });

  // ---------------------------------------------------------------- one employee
  function fill(r) {
    rec = r;
    $("sp-head").hidden = false;
    $("sp-ini").textContent = ini(r.name); $("sp-name").textContent = r.name;
    document.title = r.name + " · " + document.title.split(" · ").pop();
    $("sp-sub").textContent = r.code + (r.designation ? " · " + r.designation : "") + (r.class_teacher_of ? " · class teacher" : "");
    const status = r.left_on ? '<span class="status-pill dropped">Left ' + esc(S.dates.dmy(r.left_on)) + "</span>" : '<span class="status-pill active">Working</span>';
    $("sp-chips").innerHTML = status + (r.gender ? '<span class="ss-chip">' + (r.gender === "F" ? "Female" : "Male") + "</span>" : "") +
      (r.joined_on ? '<span class="ss-chip">Joined ' + esc(S.dates.dmy(r.joined_on)) + "</span>" : "") +
      '<span class="ss-chip">' + (!r.signs_in ? "No sign-in" : r.signed_in ? "Last signed in " + esc(S.dates.dmy(r.signed_in.slice(0, 10))) : "Has not signed in yet") + "</span>";
    // the form
    $("f-name").value = r.name; $("f-code").value = r.code; $("f-code").disabled = true; $("f-code-hint").textContent = "Their username; it does not change.";
    $("f-designation").value = r.designation; $("f-qualification").value = r.qualification; $("f-cnic").value = r.cnic; $("f-mobile").value = r.mobile ? S.phone(r.mobile) : "";
    $("f-gender").value = r.gender; $("f-joined").value = r.joined_on || ""; $("f-quota").value = r.leave_quota; $("f-address").value = r.address;
    $("f-roles").querySelectorAll("input").forEach(function (i) { i.checked = (i.hasAttribute("data-office") ? r.office_roles || [] : r.roles).indexOf(i.value) >= 0; });
    $("f-signs").checked = r.signs_in;
    headBox();
    $("sp-left").hidden = !r.left_on || tab !== "edit";
    $("sp-left").textContent = r.left_on ? "Left on " + S.dates.dmy(r.left_on) + (r.left_reason ? " (" + r.left_reason + ")" : "") + ". Their sign-in is stopped." : "";
    $("sp-form").querySelectorAll("input,select,button").forEach(function (el) { if (el.id !== "f-code") el.disabled = !r.can_change; });
    // Overview
    const a = r.attendance;
    $("ov-kpis").innerHTML = kpi("Absent", a.absent, "days this session", a.absent > 0) + kpi("Late", a.late, "every " + a.lates_per_day + " = 1 absent day") +
      kpi("Leave taken", a.leave, "of " + a.quota + " paid") + kpi("Paid leave left", a.quota_left, "days this session", a.quota_left <= 0);
    $("ov-job").innerHTML = dl([["Employee code", r.code], ["Designation", r.designation], ["Joined on", r.joined_on ? S.dates.dmy(r.joined_on) : ""],
      ["Roles", r.roles.concat(r.office_roles || []).map(function (x) { return opts.names[x] || x; }).join(", ") || "Support staff"], ["Class teacher of", r.class_teacher_of ? r.class_teacher_of + (r.class_teacher_of === 1 ? " section" : " sections") : ""],
      ["Paid leave a session", r.leave_quota + " days"], ["Left on", r.left_on ? S.dates.dmy(r.left_on) + (r.left_reason ? " · " + r.left_reason : "") : ""]]);
    $("ov-personal").innerHTML = dl([["Gender", r.gender === "F" ? "Female" : r.gender === "M" ? "Male" : ""], ["CNIC", r.cnic], ["Qualification", r.qualification], ["Also a parent", r.parent_too ? "Yes" : ""]]);
    $("ov-contact").innerHTML = dl([["Mobile", r.mobile ? S.phone(r.mobile) : ""], ["Address", r.address], ["Sign-in", r.signs_in ? r.code : "No sign-in (support staff)"]]);
    // Job, status & access
    const can = r.can_change;
    $("sp-status-card").hidden = false;
    $("sp-status-text").textContent = r.active ? "Working. When they leave, record it here: their sign-in stops at once and their record is kept." : $("sp-left").textContent;
    $("sp-status-actions").innerHTML = !can ? '<span class="hint">Only a school admin changes this.</span>' : r.active ? (r.is_me ? '<span class="hint">You cannot record that you left.</span>' : '<button type="button" class="btn danger" data-act="left">They left</button>')
      : '<button type="button" class="role-btn" data-act="back">Bring them back</button>';
    $("sp-pass-card").hidden = !r.signs_in;
    $("sp-pass-actions").innerHTML = can && r.active && !r.is_me ? '<button type="button" class="secondary-btn" data-act="pw">Give a new first password</button>' : '<span class="hint">' + (r.is_me ? "Change your own password from the menu." : can ? "They have left." : "Only a school admin changes this.") + "</span>";
    payShown = false;
    showTab(tab);
  }

  // ---------------------------------------------------------------- Pay & advances (school admins and accounts)
  let payShown = false;
  async function drawPay() {
    if (payShown || !ID) return;
    payShown = true;
    const all = await Promise.all([S.api("/api/v1/payroll/salaries/" + ID), S.api("/api/v1/payroll/advances")]);
    const sal = all[0], adv = all[1];
    if (!sal.ok) {
      $("pay-kpis").innerHTML = ""; $("pay-salary").innerHTML = dl([["Salary", S.message(sal.body, "Only school admins and accounts see pay.")]]); $("pay-allow").innerHTML = dl([]);
      $("pay-adv").innerHTML = ""; $("pay-links").hidden = true; return;
    }
    const s = sal.body, allow = s.allowances.reduce(function (t, x) { return t + x.amount; }, 0);
    const fund = s.fund_percent ? Math.round(s.basic * s.fund_value / 100) : s.fund_value;
    const mine = adv.ok ? adv.body.items.filter(function (x) { return x.user_id === ID; }) : [];
    const owed = mine.reduce(function (t, x) { return t + x.left; }, 0);
    $("pay-kpis").innerHTML = kpi("Basic salary", rs(s.basic), s.basic ? "a month" : "not set yet", !s.basic) + kpi("Allowances", rs(allow), s.allowances.length + " a month") +
      kpi("Gross", rs(s.basic + allow), "before deductions") + kpi("Advance to recover", rs(owed), mine.length ? mine.length + " given" : "none", owed > 0);
    $("pay-salary").innerHTML = dl([["Basic", rs(s.basic)], ["Income tax a month", s.tax ? rs(s.tax) : ""], [s.fund_name || "Fund", fund ? rs(fund) + (s.fund_percent ? " (" + s.fund_value + "% of basic)" : "") : ""],
      ["Paid by", s.pay_by_options[s.pay_by] || s.pay_by], ["Bank account", s.bank_account]]);
    $("pay-allow").innerHTML = dl(s.allowances.map(function (x) { return [x.name, rs(x.amount)]; }));
    $("pay-adv").innerHTML = mine.length ? mine.map(function (x) {
      return '<article class="ss-card"><div><strong>' + rs(x.amount) + " on " + esc(S.dates.dmy(x.given_on)) + "</strong><small>" + rs(x.instalment) + " a month · " + rs(x.recovered) + " recovered" + "</small>" +
        (x.note ? "<small>" + esc(x.note) + "</small>" : "") + '</div><span class="status-pill ' + (x.left ? "pending" : "active") + '">' + (x.left ? rs(x.left) + " left" : "Recovered") + "</span></article>";
    }).join("") : '<p class="ss-empty">No advances given.</p>';
  }

  // ---------------------------------------------------------------- save (Edit details and the access use one record)
  $("f-roles").addEventListener("change", headBox);
  $("f-signs").addEventListener("change", headBox);
  $("sp-form").addEventListener("submit", async function (e) {
    e.preventDefault();
    const bad = S.form.check($("sp-form"));
    if (bad) { if (ID) showTab("edit"); bad.focus(); return; }
    const signs = $("f-signs").checked;
    if (signs && !roles().length && !officeRoles().length) { if (ID) showTab("access"); S.form.error($("f-roles").querySelector("input"), "Choose at least one role."); return; }
    const body = { full_name: $("f-name").value.trim(), code: $("f-code").value.trim(), designation: $("f-designation").value.trim(), qualification: $("f-qualification").value.trim(),
      cnic: $("f-cnic").value, mobile: $("f-mobile").value, gender: $("f-gender").value, joined_on: $("f-joined").value || null,
      leave_quota: Number($("f-quota").value || 0), address: $("f-address").value.trim(), signs_in: signs, roles: signs ? roles() : [],
      office_roles: signs ? officeRoles() : [] };
    $("f-save").disabled = true;
    const r = await S.api(ID ? "/api/v1/staff/" + ID : "/api/v1/staff", { method: ID ? "PUT" : "POST", json: body });
    $("f-save").disabled = false;
    if (!r.ok) {
      const f = r.body && r.body.error && r.body.error.details && r.body.error.details.field;
      if (f === "code") S.form.error($("f-code"), S.message(r.body)); else S.toast(S.message(r.body, "Not saved."));
      return;
    }
    changedHere = true; tell("student-sheet:changed");
    if (ID) { S.toast("Saved."); await start(); if (r.body.password) cred(body.full_name, r.body.code, r.body.password); return; }
    history.replaceState(null, "", "/staff/" + r.body.id + (EMBED ? "?embed=1" : ""));
    ID = r.body.id;
    const head = document.querySelector(".sf-embed-head"); if (head) head.remove();
    await start();
    if (r.body.password) cred(body.full_name, r.body.code, r.body.password); else S.toast("Added.");
  });
  $("sp").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-act]"); if (!b) return;
    const act = b.getAttribute("data-act");
    if (act === "left") { $("sp-leave").hidden = false; $("sp-status-actions").hidden = true; $("lv-on").value = new Date().toISOString().slice(0, 10); $("lv-on").focus(); return; }
    const r = await S.api("/api/v1/staff/" + ID + (act === "pw" ? "/password" : "/back"), { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    if (r.body.password) cred(rec.name, r.body.code, r.body.password); else S.toast("Done.");
    if (act === "back") { changedHere = true; start(); }
  });
  $("lv-cancel").addEventListener("click", function () { $("sp-leave").hidden = true; $("sp-status-actions").hidden = false; });
  $("lv-save").addEventListener("click", async function () {
    if (!$("lv-on").value) { S.form.error($("lv-on"), "Choose the last day."); return; }
    const r = await S.api("/api/v1/staff/" + ID + "/left", { method: "POST", json: { left_on: $("lv-on").value, reason: $("lv-why").value.trim() } });
    if (!r.ok) { S.form.error($("lv-on"), S.message(r.body, "Not saved.")); return; }
    $("sp-leave").hidden = true; $("sp-status-actions").hidden = false; changedHere = true;
    S.toast("Recorded." + (r.body.sections_freed ? " Their sections need a new class teacher." : "")); start();
  });
  $("pw-done").addEventListener("click", function () { $("sp-pw").hidden = true; });
  $("pw-print").addEventListener("click", function () { document.body.classList.add("print-cred"); window.print(); document.body.classList.remove("print-cred"); });

  async function start() {
    if (!opts) {
      const o = await S.api("/api/v1/staff/options");
      if (!o.ok) { S.toast(S.message(o.body, "Could not load.")); return; }
      opts = o.body; opts.names = {};
      opts.roles.forEach(function (r) { opts.names[r.code] = r.name; });
      opts.office_roles.forEach(function (r) { opts.names[r.id] = r.name; });
      $("f-roles").innerHTML = opts.roles.map(function (r) { return '<label class="sp-role"><input type="checkbox" value="' + r.code + '"' + (r.code === "TEACHER" && !ID ? " checked" : "") + "> " + esc(r.name) + "</label>"; }).join("") +
        (opts.office_roles.length ? '<span class="sp-role-sep">Custom roles (Access control)</span>' + opts.office_roles.map(function (r) {
          return '<label class="sp-role" title="' + esc(r.description) + '"><input type="checkbox" data-office value="' + r.id + '"> ' + esc(r.name) + "</label>"; }).join("") : "");
      S.form.marks($("sp-form"));
    }
    if (!ID) {         // a new employee: every box on one page, as vist_lms's Add employee
      $("f-code").value = opts.next_code;
      document.querySelectorAll("#sp-status-card, #sp-pass-card, #sp .ss-panel").forEach(function (el) { el.hidden = true; });
      document.querySelectorAll("#sp-form [data-tab]").forEach(function (el) { el.hidden = false; });
      $("sp-bar").hidden = false;
      return;
    }
    const r = await S.api("/api/v1/staff/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    fill(r.body);
  }
  if (ID) tab = (location.hash || "").slice(1) || "overview";
  start();
})();
