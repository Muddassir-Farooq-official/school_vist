(function () {
  "use strict";
  // Add a member of staff, or open one: the record, roles, a new first password, leaving and coming back.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let ID = $("sp").getAttribute("data-id");
  let opts = null, rec = null;
  function ini(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  function roles() { return Array.prototype.map.call($("f-roles").querySelectorAll("input:checked"), function (i) { return i.value; }); }
  function headBox() {
    const on = $("f-signs").checked;
    $("f-roles").hidden = !on; $("f-signs-hint").hidden = on;
    $("f-head-box").hidden = !on || roles().indexOf("CAMPUS_HEAD") < 0;
  }
  function cred(who, code, pw) {
    $("pw-who").textContent = who; $("pw-code").textContent = code; $("pw-pass").textContent = pw;
    $("sp-pw").hidden = false; $("sp-pw").scrollIntoView({ behavior: "smooth", block: "center" });
  }
  function kpi(tone, label, value, sub) { return '<div class="kpi" data-tone="' + tone + '"><span class="kpi-label">' + esc(label) + '</span><strong class="kpi-value">' + esc(value) + '</strong><span class="kpi-sub">' + esc(sub) + "</span></div>"; }

  function fill(r) {
    rec = r;
    $("sp-head").hidden = false;
    $("sp-ini").textContent = ini(r.name); $("sp-name").textContent = r.name;
    $("sp-sub").textContent = r.code + (r.designation ? " · " + r.designation : "") + (!r.signs_in ? " · no sign-in" : r.signed_in ? " · last signed in " + S.dates.dmy(r.signed_in.slice(0, 10)) : " · has not signed in yet");
    $("sp-title").textContent = "Record";
    $("f-name").value = r.name; $("f-code").value = r.code; $("f-code").disabled = true; $("f-code-hint").textContent = "Their username; it does not change.";
    $("f-designation").value = r.designation; $("f-qualification").value = r.qualification; $("f-cnic").value = r.cnic; $("f-mobile").value = r.mobile ? S.phone(r.mobile) : "";
    $("f-gender").value = r.gender; $("f-joined").value = r.joined_on || ""; $("f-campus").value = r.campus_id || ""; $("f-quota").value = r.leave_quota; $("f-address").value = r.address;
    $("f-roles").querySelectorAll("input").forEach(function (i) { i.checked = r.roles.indexOf(i.value) >= 0; });
    $("f-signs").checked = r.signs_in;
    if (r.head_of_campus) $("f-head").value = r.head_of_campus;
    headBox();
    $("f-save").textContent = "Save the changes";
    $("sp-left").hidden = !r.left_on;
    $("sp-left").textContent = r.left_on ? "Left on " + S.dates.dmy(r.left_on) + (r.left_reason ? " (" + r.left_reason + ")" : "") + ". Their sign-in is stopped." : "";
    const a = r.attendance;
    $("sp-att").innerHTML = kpi("red", "Absent", a.absent, "days this session") + kpi("orange", "Late", a.late, "every " + a.lates_per_day + " = 1 absent day") +
      kpi("teal", "Leave taken", a.leave, "of " + a.quota + " paid") + kpi("green", "Paid leave left", a.quota_left, "days this session");
    $("sp-att").hidden = false;
    const can = r.can_change;
    $("sp-form").querySelectorAll("input,select,button").forEach(function (el) { if (el.id !== "f-code") el.disabled = !can; });
    $("sp-actions").innerHTML = can ? (r.active ? (r.is_me ? "" : (r.signs_in ? '<button type="button" class="secondary-btn" data-act="pw">New first password</button>' : "") + '<button type="button" class="btn danger" data-act="left">They left</button>')
      : '<button type="button" class="role-btn" data-act="back">Bring them back</button>') : "";
    $("f-save").hidden = !can;
  }

  $("f-roles").addEventListener("change", headBox);
  $("f-signs").addEventListener("change", headBox);
  $("sp-form").addEventListener("submit", async function (e) {
    e.preventDefault();
    if (S.form.check($("sp-form"))) return;
    const signs = $("f-signs").checked;
    if (signs && !roles().length) { S.form.error($("f-roles").querySelector("input"), "Choose at least one role."); return; }
    const body = { full_name: $("f-name").value.trim(), code: $("f-code").value.trim(), designation: $("f-designation").value.trim(), qualification: $("f-qualification").value.trim(),
      cnic: $("f-cnic").value, mobile: $("f-mobile").value, gender: $("f-gender").value, joined_on: $("f-joined").value || null, campus_id: $("f-campus").value || null,
      leave_quota: Number($("f-quota").value || 0), address: $("f-address").value.trim(), signs_in: signs, roles: signs ? roles() : [],
      head_of_campus: signs && roles().indexOf("CAMPUS_HEAD") >= 0 ? $("f-head").value || null : null };
    $("f-save").disabled = true;
    const r = await S.api(ID ? "/api/v1/staff/" + ID : "/api/v1/staff", { method: ID ? "PUT" : "POST", json: body });
    $("f-save").disabled = false;
    if (!r.ok) {
      const f = r.body && r.body.error && r.body.error.details && r.body.error.details.field;
      if (f === "code") S.form.error($("f-code"), S.message(r.body)); else S.showError(S.message(r.body, "Not saved."));
      return;
    }
    if (ID) { S.toast("Saved."); await start(); if (r.body.password) cred(body.full_name, r.body.code, r.body.password); return; }
    history.replaceState(null, "", "/staff/" + r.body.id);
    ID = r.body.id;
    await start();
    if (r.body.password) cred(body.full_name, r.body.code, r.body.password); else S.toast("Added.");
  });
  $("sp-actions").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-act]"); if (!b) return;
    const act = b.getAttribute("data-act");
    if (act === "left") { $("sp-leave").hidden = false; $("lv-on").value = new Date().toISOString().slice(0, 10); $("lv-on").focus(); return; }
    const r = await S.api("/api/v1/staff/" + ID + (act === "pw" ? "/password" : "/back"), { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    if (r.body.password) cred(rec.name, r.body.code, r.body.password); else S.toast("Done.");
    if (act === "back") start();
  });
  $("lv-cancel").addEventListener("click", function () { $("sp-leave").hidden = true; });
  $("lv-save").addEventListener("click", async function () {
    if (!$("lv-on").value) { S.form.error($("lv-on"), "Choose the last day."); return; }
    const r = await S.api("/api/v1/staff/" + ID + "/left", { method: "POST", json: { left_on: $("lv-on").value, reason: $("lv-why").value.trim() } });
    if (!r.ok) { S.form.error($("lv-on"), S.message(r.body, "Not saved.")); return; }
    $("sp-leave").hidden = true; S.toast("Recorded." + (r.body.sections_freed ? " Their sections need a new class teacher." : "")); start();
  });
  $("pw-done").addEventListener("click", function () { $("sp-pw").hidden = true; });
  $("pw-print").addEventListener("click", function () { document.body.classList.add("print-cred"); window.print(); document.body.classList.remove("print-cred"); });

  async function start() {
    if (!opts) {
      const o = await S.api("/api/v1/staff/options");
      if (!o.ok) { S.toast(S.message(o.body, "Could not load.")); return; }
      opts = o.body;
      $("f-campus").innerHTML = '<option value="">Every campus</option>' + opts.campuses.map(function (c) { return '<option value="' + c.id + '">' + esc(c.name) + "</option>"; }).join("");
      $("f-head").innerHTML = opts.campuses.map(function (c) { return '<option value="' + c.id + '">' + esc(c.name) + "</option>"; }).join("");
      $("f-roles").innerHTML = opts.roles.map(function (r) { return '<label class="sp-role"><input type="checkbox" value="' + r.code + '"' + (r.code === "TEACHER" && !ID ? " checked" : "") + "> " + esc(r.name) + "</label>"; }).join("");
      S.form.marks($("sp-form"));
    }
    if (!ID) { $("f-code").value = opts.next_code; return; }
    const r = await S.api("/api/v1/staff/" + ID);
    if (!r.ok) { S.showError(S.message(r.body, "Could not load.")); return; }
    fill(r.body);
  }
  start();
})();
