(function () {
  "use strict";
  // Admit a student in five steps (/students/new), or see and change one in tabs (/students/<id>), over /api/v1/students.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("sf").getAttribute("data-student");
  let opts = null, student = null, photo = "", overCapacity = false, step = 1, tab = "profile";
  const F = S.form;

  const STUDENT = { full_name: "sf-name", gender: "sf-gender", date_of_birth: "sf-dob", b_form: "sf-bform", religion: "sf-religion",
    nationality: "sf-nationality", blood_group: "sf-blood", medical_notes: "sf-medical", previous_school: "sf-pschool",
    previous_class: "sf-pclass", previous_result: "sf-presult" };
  const FAMILY = { guardian_cnic: "sf-cnic", father_name: "sf-father", guardian_relation: "sf-relation", guardian_name: "sf-gname",
    mother_name: "sf-mother", mother_cnic: "sf-mcnic", mobile: "sf-mobile", mobile2: "sf-mobile2", address: "sf-address" };

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function day(iso) { const p = (iso || "").split("-"); return p.length === 3 ? Number(p[2]) + " " + MONTHS[Number(p[1]) - 1] + " " + p[0] : iso; }
  function digits(v) { return (v || "").replace(/\D/g, ""); }
  function cnicShape(el) {         // 12345-1234567-1 while typing
    el.addEventListener("input", function () {
      const d = digits(el.value).slice(0, 13);
      el.value = d.length > 12 ? d.slice(0, 5) + "-" + d.slice(5, 12) + "-" + d.slice(12) : d.length > 5 ? d.slice(0, 5) + "-" + d.slice(5) : d;
    });
  }
  ["sf-cnic", "sf-bform", "sf-mcnic"].forEach(function (id) { cnicShape($(id)); });

  function place() { return opts.sections.find(function (s) { return s.id === $("sf-section").value; }); }
  function onPlace() {
    const p = place();
    $("sf-section-hint").textContent = p ? (p.capacity ? p.students + " of " + p.capacity + " places taken" : p.students + " students") + (opts.campuses.length > 1 ? " · " + p.campus : "") : "";
    const first = !!(p && p.class_id === opts.first_class_id);
    $("sf-prev-hint").textContent = ID ? "" : !p ? "Needed for every class except the school's first." : first ? "Not needed for the school's first class: leave it empty if they did not go to school before." : "Needed: the student is joining " + p.label + ".";
    $("sf-pschool").required = !ID && !!p && !first;
    F.marks($("sf-form"));
    overCapacity = false; $("sf-anyway").hidden = true;
  }
  $("sf-section").addEventListener("change", onPlace);
  function onRelation() {
    const father = $("sf-relation").value === "Father";
    $("sf-gname-box").hidden = father; $("sf-gname").required = !father; F.marks($("sf-form"));
  }
  $("sf-relation").addEventListener("change", onRelation);

  // ---------------------------------------------------------------- the photo goes up as soon as it is chosen
  function showPhoto(src) { $("sf-photo-img").src = src; $("sf-photo-img").hidden = !src; $("sf-photo-none").hidden = !!src; }
  $("sf-photo").addEventListener("change", async function () {
    const f = $("sf-photo").files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    S.toast("Sending the photo…");
    let r;
    try { r = await fetch("/api/v1/students/photos", { method: "POST", body: fd, credentials: "same-origin" }); } catch (e) { S.toast("No connection."); return; }
    const body = await r.json().catch(function () { return null; });
    if (!r.ok) { S.toast(S.message(body, "The photo was not accepted.")); $("sf-photo").value = ""; return; }
    photo = body.photo; showPhoto(URL.createObjectURL(f)); F.error($("sf-photo"), ""); $("sf-photo-label").textContent = "Change photo";
    S.toast(ID ? "Photo ready: press Save changes to keep it." : "Photo ready.");
  });

  // ---------------------------------------------------------------- the family, by CNIC
  $("sf-cnic").addEventListener("change", async function () {
    $("sf-family-found").hidden = true;
    if (digits($("sf-cnic").value).length !== 13) return;
    if (student && digits(student.family.guardian_cnic) === digits($("sf-cnic").value)) return;
    const r = await S.api("/api/v1/students/families/lookup?cnic=" + encodeURIComponent($("sf-cnic").value));
    if (!r.ok || !r.body.family) return;
    const f = r.body.family;
    Object.keys(FAMILY).forEach(function (k) { if (k !== "guardian_cnic") $(FAMILY[k]).value = f[k] || ""; });
    onRelation();
    const kids = f.children.map(function (c) { return c.admission_no + " " + c.full_name; }).join(", ");
    $("sf-family-found").textContent = "Family of " + f.father_name + " is already here" + (kids ? ": " + kids : "") + ". Their details are filled in; change anything that is new.";
    $("sf-family-found").hidden = false;
  });

  // ---------------------------------------------------------------- save
  function body() {
    const st = {}, fa = {};
    Object.keys(STUDENT).forEach(function (k) { st[k] = $(STUDENT[k]).value.trim(); });
    Object.keys(FAMILY).forEach(function (k) { fa[k] = $(FAMILY[k]).value.trim(); });
    st.photo = photo;
    const b = { student: st, family: fa, section_id: $("sf-section").value, over_capacity: overCapacity };
    if (!ID) b.admitted_on = $("sf-date").value || null;
    return b;
  }
  // ---------------------------------------------------------------- the five steps of a new admission
  const STEPS = 5;
  function sectionsOf(n) { return Array.prototype.slice.call($("sf-form").querySelectorAll('[data-step="' + n + '"]')); }
  function showStep(n) {
    step = n;
    $("sf-form").querySelectorAll("[data-step]").forEach(function (el) { el.hidden = Number(el.getAttribute("data-step")) !== n; });
    $("sf-steps").querySelectorAll("li").forEach(function (li) {
      const k = Number(li.getAttribute("data-go"));
      li.className = k < n ? "done" : k === n ? "now" : "";
      li.setAttribute("aria-current", k === n ? "step" : "false");
    });
    $("sf-back").hidden = n === 1;
    $("sf-next").hidden = n === STEPS;
    $("sf-save").hidden = n !== STEPS;
    if (n !== STEPS) $("sf-anyway").hidden = true;
    S.showError($("sf-error"), "");
    if (n === STEPS) review();
    window.scrollTo(0, 0);
  }
  function stepProblem(n) {
    let bad = null;
    sectionsOf(n).forEach(function (sec) { bad = F.check(sec) || bad; });
    if (n === 2 && !photo && !bad) { F.error($("sf-photo"), "Add the student's photo."); bad = $("sf-photo"); $("sf-photo-label").focus(); }
    return bad;
  }
  $("sf-next").addEventListener("click", function () { if (!stepProblem(step)) showStep(step + 1); });
  $("sf-back").addEventListener("click", function () { showStep(step - 1); });
  $("sf-steps").addEventListener("click", function (e) {
    const li = e.target.closest("li[data-go]"); if (!li) return;
    const n = Number(li.getAttribute("data-go"));
    if (n < step) { showStep(n); return; }
    for (let k = step; k < n; k++) {
      if (stepProblem(k)) { if (k !== step) { showStep(k); stepProblem(k); } return; }
    }
    showStep(n);
  });

  function shown(id) {
    const el = $(id), box = el.closest("[hidden]");
    if (box && box !== el.closest("[data-step]")) return "";      // a box this class or guardian does not use
    if (el.tagName === "SELECT") return el.value ? el.selectedOptions[0].textContent : "";
    if (el.getAttribute("data-dmy")) return S.dates.dmy(el.value);
    if (el.getAttribute("data-kind") === "mobile") return S.phone(el.value.trim());
    return el.value.trim();
  }
  function review() {
    const groups = [
      [1, "Class", [["Class and section", "sf-section"], ["Date of admission", "sf-date"]]],
      [2, "Student", [["Full name", "sf-name"], ["Gender", "sf-gender"], ["Date of birth", "sf-dob"], ["B-Form number", "sf-bform"], ["Religion", "sf-religion"],
        ["Nationality", "sf-nationality"], ["Blood group", "sf-blood"], ["Medical notes", "sf-medical"]]],
      [3, "Family", [["Father's / guardian's CNIC", "sf-cnic"], ["Father's name", "sf-father"], ["Guardian is the student's", "sf-relation"], ["Guardian's name", "sf-gname"],
        ["Mobile number", "sf-mobile"], ["Second contact number", "sf-mobile2"], ["Mother's name", "sf-mother"], ["Mother's CNIC", "sf-mcnic"], ["Home address", "sf-address"]]],
      [4, "Previous school", [["School", "sf-pschool"], ["Last class there", "sf-pclass"], ["Result / board roll no.", "sf-presult"]]],
    ];
    $("sf-review").innerHTML = groups.map(function (g) {
      const rows = g[2].map(function (f) { const v = shown(f[1]); return v ? "<div><dt>" + esc(f[0]) + "</dt><dd>" + esc(v) + "</dd></div>" : ""; }).join("");
      const pic = g[0] === 2 && $("sf-photo-img").src ? '<img class="stx-review-photo" alt="Student\'s photo" src="' + esc($("sf-photo-img").src) + '">' : "";
      return '<section class="stx-review-group"><header><h3>' + esc(g[1]) + '</h3><button type="button" class="link-btn" data-go="' + g[0] + '">Change</button></header>' +
        pic + "<dl>" + (rows || '<div><dd class="hint">Nothing written.</dd></div>') + "</dl></section>";
    }).join("");
  }
  $("sf-review").addEventListener("click", function (e) { const b = e.target.closest("[data-go]"); if (b) showStep(Number(b.getAttribute("data-go"))); });

  // a mistake the server found: write it under the box it is about, on the step or tab where that box is
  const WHERE = [[/photo/i, "sf-photo"], [/B-Form/, "sf-bform"], [/date of birth/i, "sf-dob"], [/blood group/i, "sf-blood"], [/mother's CNIC/i, "sf-mcnic"],
    [/CNIC/, "sf-cnic"], [/second contact/i, "sf-mobile2"], [/mobile/i, "sf-mobile"], [/guardian's name/i, "sf-gname"], [/relation/i, "sf-relation"],
    [/previous school/i, "sf-pschool"], [/full_name/, "sf-name"], [/father_name/, "sf-father"]];
  function placeError(text) {
    const hit = WHERE.find(function (w) { return w[0].test(text); });
    if (!hit) { S.showError($("sf-error"), text); return; }
    const el = $(hit[1]), sec = el.closest("[data-step]");
    if (ID) showTab(sec.getAttribute("data-tab")); else showStep(Number(sec.getAttribute("data-step")));
    F.error(el, text.replace(/^Check [^:]+: /, ""));
    (el.type === "file" ? $("sf-photo-label") : el).focus();
  }

  // ---------------------------------------------------------------- save
  function allProblem() {          // one student: check every box of Profile and Family, opening the tab of the first mistake
    let bad = null;
    ["profile", "family"].forEach(function (t) {
      if (bad) return;
      showTab(t, true);
      $("sf-form").querySelectorAll('[data-tab="' + t + '"]').forEach(function (sec) { bad = F.check(sec) || bad; });
    });
    if (!bad) showTab(tab, true);
    return bad;
  }
  async function save() {
    S.showError($("sf-error"), "");
    if (ID ? allProblem() : [1, 2, 3, 4].some(function (k) { if (stepProblem(k)) { showStep(k); stepProblem(k); return true; } return false; })) return;
    $("sf-save").disabled = true; $("sf-save").setAttribute("aria-busy", "true");
    const r = await S.api("/api/v1/students" + (ID ? "/" + ID : ""), { method: ID ? "PUT" : "POST", json: body() });
    $("sf-save").disabled = false; $("sf-save").removeAttribute("aria-busy");
    if (!r.ok) {
      const full = r.body && r.body.error && r.body.error.details && r.body.error.details.section_full;
      if (full) { S.showError($("sf-error"), S.message(r.body)); $("sf-anyway").hidden = false; $("sf-anyway").textContent = ID ? "Move anyway" : "Admit anyway"; return; }
      placeError(S.message(r.body, "Not saved."));
      return;
    }
    if (ID) { S.toast(r.body.changed.length ? "Saved." : "Nothing was changed."); photo = ""; load(); return; }
    done(r.body);
  }
  $("sf-form").addEventListener("submit", function (e) { e.preventDefault(); if (ID || step === STEPS) save(); else $("sf-next").click(); });
  $("sf-anyway").addEventListener("click", function () { overCapacity = true; save(); });

  function loginHtml(l, title) {
    if (!l) return "";
    return '<div class="login-card"><strong>' + esc(title) + "</strong><span>" + esc(l.who) + "</span>" +
      "<span>Username: <b>" + esc(l.username) + "</b></span>" +
      (l.password ? "<span>First password: <b class=\"mono\">" + esc(l.password) + "</b></span><small>They choose their own password at the first sign-in.</small>"
                  : "<small>Already has a sign-in: same username and password as before.</small>") + "</div>";
  }
  function done(b) {
    $("sf-form").hidden = true; $("sf-steps").hidden = true;
    $("sf-done").hidden = false;
    $("sf-done-title").textContent = "Admitted: " + b.admission_no;
    $("sf-done-text").textContent = $("sf-name").value.trim() + ", " + b.section + ", roll no. " + b.roll_no + "." +
      (b.siblings.length ? " Family: " + b.siblings.join(", ") + "." : "");
    $("sf-done-logins").innerHTML = loginHtml(b.parent_sign_in, "Parent's sign-in") + loginHtml(b.student_sign_in, "Student's sign-in") +
      (b.parent_sign_in || b.student_sign_in ? '<p class="hint">Print this or write it down now: the first password is shown only once.</p>' : "");
    $("sf-open").href = "/students/" + b.id;
    $("sf-adm-challan").setAttribute("data-student", b.id);
    $("sf-adm-challan").hidden = !opts.makes_challans;
    window.scrollTo(0, 0);
  }
  $("sf-print").addEventListener("click", function () { window.print(); });

  // ---------------------------------------------------------------- one student: its details and sign-ins
  function drawLogins() {
    const rows = [["parent", "Parent", student.parent_username]];
    if (opts.students_sign_in) rows.push(["student", "Student", student.student_sign_in]);
    $("sf-logins").innerHTML = rows.map(function (r) {
      return '<div class="login-row"><span>' + r[1] + "'s sign-in: " + (r[2] ? "<b>" + esc(r[2]) + "</b>" : "none yet") + "</span>" +
        '<button type="button" class="btn small" data-login="' + r[0] + '">' + (r[2] ? "Give a new first password" : "Make the sign-in") + "</button></div>";
    }).join("") + '<div id="sf-login-new"></div>';
  }
  $("sf-logins").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-login]"); if (!b) return;
    const who = b.getAttribute("data-login");
    const r = await S.api("/api/v1/students/" + ID + "/sign-in", { method: "POST", json: { who: who } });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    await load();
    $("sf-login-new").innerHTML = loginHtml(r.body, who === "parent" ? "Parent's sign-in" : "Student's sign-in") +
      '<p class="hint">Give this to them now: it is shown only once. Their old password no longer works.</p>';
  });

  // ---------------------------------------------------------------- leaving, coming back, certificates
  async function drawLeaving() {
    const active = student.status === "ACTIVE";
    $("sf-leave-active").hidden = !active; $("sf-leave-gone").hidden = active;
    if (!$("lv-on").value) $("lv-on").value = opts.today;
    if (!active) {
      $("lv-gone-text").textContent = (student.status === "LEFT" ? "Left the school" : "Struck off") + " on " + day(student.left_on) + (student.leaving_reason ? ": " + student.leaving_reason : "") + ".";
      $("rd-section").innerHTML = '<option value="">Choose</option>' + opts.sections.map(function (s) { return '<option value="' + s.id + '">' + esc(s.label + (opts.campuses.length > 1 ? " · " + s.campus : "")) + "</option>"; }).join("");
    }
    const r = await S.api("/api/v1/students/" + ID + "/certificates");
    if (!r.ok) return;
    const c = r.body;
    if (!$("lv-conduct").options[1]) {
      $("lv-conduct").insertAdjacentHTML("beforeend", c.conducts.map(function (x) { return "<option>" + esc(x) + "</option>"; }).join(""));
      $("ct-conduct").innerHTML = c.conducts.map(function (x) { return "<option>" + esc(x) + "</option>"; }).join("");
      $("lv-reasons").innerHTML = c.reasons.map(function (x) { return '<option value="' + esc(x) + '">'; }).join("");
    }
    if (c.conduct) $("ct-conduct").value = c.conduct;
    $("ct-exam").value = c.last_exam || $("ct-exam").value;
    $("ct-adm-box").hidden = !!c.admitted_class;
    $("ct-list").innerHTML = c.items.map(function (x) {
      return '<div class="login-row"><span><b>' + esc(x.serial) + "</b> " + esc(x.label) + " · " + esc(day(x.issued_on)) + (x.prints ? " · printed " + (x.prints === 1 ? "once" : x.prints + " times") : " · not printed yet") +
        '</span><a class="btn small" href="/certificates/' + x.id + '">Open to print</a></div>';
    }).join("") || '<p class="hint">None given yet.</p>';
    const kinds = c.items.map(function (x) { return x.kind; });
    Array.prototype.forEach.call($("ct-kind").options, function (o) { o.disabled = kinds.indexOf(o.value) >= 0 || (o.value === "SLC" && student.status !== "LEFT"); });
    const free = Array.prototype.find.call($("ct-kind").options, function (o) { return !o.disabled; });
    $("ct-form").hidden = !free; if (free && $("ct-kind").selectedOptions[0].disabled) $("ct-kind").value = free.value;
    $("ct-exam-box").hidden = $("ct-kind").value !== "SLC";
  }
  $("ct-kind").addEventListener("change", function () { $("ct-exam-box").hidden = $("ct-kind").value !== "SLC"; });
  $("lv-save").addEventListener("click", async function () {
    const body = { status: $("lv-status").value, on: $("lv-on").value, reason: $("lv-reason").value.trim(), conduct: $("lv-conduct").value, last_exam: $("lv-exam").value.trim() };
    if (body.reason.length < 3) { S.toast("Write the reason."); return; }
    const r = await S.api("/api/v1/students/" + ID + "/leave", { method: "POST", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(body.status === "LEFT" ? "Marked as left." : "Struck off."); load();
  });
  async function readmit(anyway) {
    if (!$("rd-section").value) { S.toast("Choose the section."); return; }
    const r = await S.api("/api/v1/students/" + ID + "/readmit", { method: "POST", json: { section_id: $("rd-section").value, over_capacity: !!anyway } });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); $("rd-anyway").hidden = !(r.body && r.body.error && r.body.error.details && r.body.error.details.section_full); return; }
    S.toast("Admitted again: " + r.body.section + ", roll no. " + r.body.roll_no + "."); $("rd-anyway").hidden = true; load();
  }
  $("rd-save").addEventListener("click", function () { readmit(false); });
  $("rd-anyway").addEventListener("click", function () { readmit(true); });
  $("ct-issue").addEventListener("click", async function () {
    const body = { kind: $("ct-kind").value, conduct: $("ct-conduct").value, last_exam: $("ct-exam").value.trim(), admitted_class: $("ct-adm").value.trim() };
    const r = await S.api("/api/v1/students/" + ID + "/certificates", { method: "POST", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not given.")); return; }
    location.href = "/certificates/" + r.body.id;
  });

  // ---------------------------------------------------------------- one student: tabs (the address keeps the tab: /students/<id>#family)
  const TABS = ["profile", "family", "logins", "attendance", "fees", "leaving"];
  function showTab(t, quiet) {
    tab = TABS.indexOf(t) >= 0 ? t : "profile";
    const editable = !student || student.status === "ACTIVE";
    document.querySelectorAll("#sf [data-tab]").forEach(function (el) {
      if (el.classList.contains("ss-tab")) {
        const on = el.getAttribute("data-tab") === tab;
        el.classList.toggle("active", on); el.setAttribute("aria-selected", on ? "true" : "false");
      } else if (el.id !== "sf-check") {
        el.hidden = el.getAttribute("data-tab") !== tab;
      }
    });
    $("sf-bar").hidden = !(editable && (tab === "profile" || tab === "family"));
    $("sf-gone-note").hidden = editable || !(tab === "profile" || tab === "family");
    if (tab === "fees" && student) drawFees();
    if (tab === "attendance" && student) drawAttendance();
    if (!quiet && location.hash !== "#" + tab) history.replaceState(null, "", tab === "profile" ? location.pathname : "#" + tab);
  }
  $("sf-tabs").addEventListener("click", function (e) { const b = e.target.closest(".ss-tab"); if (b) showTab(b.getAttribute("data-tab")); });
  $("sf-tabs").addEventListener("keydown", function (e) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const i = TABS.indexOf(tab) + (e.key === "ArrowRight" ? 1 : -1), t = TABS[(i + TABS.length) % TABS.length];
    showTab(t); document.querySelector('.ss-tab[data-tab="' + t + '"]').focus();
  });

  // ---------------------------------------------------------------- the Fees tab: the coming months, and this student's own terms
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  let feesShown = false;
  function nth(n) { const t = n % 100, e = n % 10; return n + (t > 10 && t < 14 ? "th" : e === 1 ? "st" : e === 2 ? "nd" : e === 3 ? "rd" : "th"); }
  async function drawFees() {
    if (feesShown) return;
    feesShown = true;
    const r = await S.api("/api/v1/fees/students/" + ID);
    if (!r.ok) { $("fe-explain").textContent = S.message(r.body, "Could not load the fees."); return; }
    const f = r.body, t = f.terms;
    const first = f.months[0];
    $("fe-explain").textContent = first.problem ? first.problem : !first.lines.length ? "No fees are set for this class on this campus yet (Fee setup)." :
      "The rest of " + f.session + ". Due by the " + nth(f.rules.due_day) + " of each month." + (f.sibling_place > 0 && f.rules.sibling_percent ? " A younger brother or sister: the sibling discount applies." : "");
    $("fe-rows").innerHTML = f.months.map(function (m) {
      return "<tr><td>" + esc(m.name) + "</td><td>" + (m.lines.map(function (l) { return esc(l.name) + " " + rs(l.amount); }).join("<br>") || "-") + "</td><td>" +
        (m.discount ? esc(m.discount.label) + " −" + rs(m.discount.amount) : "-") + '</td><td class="num"><b>' + rs(m.total) + "</b></td></tr>";
    }).join("");
    $("fe-admission").textContent = f.admission_fees.length ? "Charged once at admission: " + f.admission_fees.map(function (l) { return l.name + " " + rs(l.amount); }).join(", ") + "." : "";
    $("fe-transport").value = t.transport; $("fe-scholar").value = t.scholarship_percent; $("fe-fixed").value = t.fixed_discount;
    $("fe-staff").checked = t.staff_child; $("fe-nosib").checked = t.no_sibling_discount; $("fe-note").value = t.note;
    $("fe-staff-pct").textContent = f.rules.staff_child_percent ? "(" + f.rules.staff_child_percent + "% off the tuition)" : "(no staff child discount is set in Fee setup)";
    $("sf-terms-card").querySelectorAll("input, button").forEach(function (el) { el.disabled = !f.can_change; });
    $("fe-save").hidden = !f.can_change;
    drawChallans();
  }
  async function drawAttendance() {
    const r = await S.api("/api/v1/attendance/students/" + ID);
    if (!r.ok) { $("sf-att-kpis").textContent = S.message(r.body, "Could not load."); return; }
    const a = r.body, pc = function (x) { return x && x.percent != null ? x.percent + "%" : "-"; };
    const tile = function (label, value, sub) { return '<div class="kpi"><span class="kpi-label">' + esc(label) + '</span><strong class="kpi-value">' + esc(value) + '</strong><span class="kpi-sub">' + esc(sub) + "</span></div>"; };
    $("sf-att-kpis").innerHTML = tile("Today", a.today_label || "Not taken", "") + tile(a.month_name, pc(a.month), a.month.marked + " days marked, " + a.month.absent + " absent") +
      (a.session ? tile("This session", pc(a.session), a.session.marked + " days, " + a.session.absent + " absent, " + a.session.late + " late, " + a.session.leave + " leave") : "");
    $("sf-att-away").innerHTML = a.away.length ? '<ul class="hm-list">' + a.away.map(function (x) {
      return "<li><span>" + esc(S.dates.dmy(x.on)) + (x.note ? "<small>" + esc(x.note) + "</small>" : "") + '</span><span class="status-pill ' + (x.mark === "A" ? "dropped" : "cancelled") + '">' + esc(x.label) + "</span></li>";
    }).join("") + "</ul>" : '<p class="hint">Never absent so far.</p>';
    if (student.section_id) $("sf-att-register").href = "/attendance/register?section=" + student.section_id;
  }
  const CHIP = { OPEN: "pending", PART: "suspended", PAID: "paid", CARRIED: "cancelled", CANCELLED: "dropped" };
  function printChallans(ids) {
    try { sessionStorage.setItem("challan_print_ids", JSON.stringify(ids)); sessionStorage.removeItem("challan_print_mine"); } catch (e) { return; }
    location.href = "/fees/challans/print";
  }
  async function drawChallans() {
    const r = await S.api("/api/v1/fees/challans/student/" + ID);
    if (!r.ok) return;
    const b = r.body;
    $("fc-owed").textContent = b.owed ? "Still to pay: " + rs(b.owed) : b.items.length ? "Nothing to pay now." : "";
    $("fc-list").innerHTML = b.items.length ? '<div class="table-wrap"><table class="dash-table"><thead><tr><th>Challan</th><th>Month</th><th>Due</th><th class="num">Asked</th><th class="num">Paid</th><th>Status</th><th></th></tr></thead><tbody>' +
      b.items.map(function (c) {
        return "<tr><td><b>" + esc(c.number) + "</b>" + (c.kind === "ADMISSION" ? '<br><small class="hint">Admission</small>' : "") + "</td><td>" + esc(c.month_name) + "</td><td>" + esc(S.dates.dmy(c.due_on)) +
          '</td><td class="num">' + rs(c.total) + '</td><td class="num">' + (c.paid ? rs(c.paid) : "-") + '</td><td><span class="status-pill ' + (CHIP[c.status] || "") + '">' + esc(c.status_label) + "</span></td><td>" +
          (b.can_change && c.status !== "CANCELLED" ? '<button type="button" class="btn small" data-print-challan="' + c.id + '">Print</button>' : "") + "</td></tr>";
      }).join("") + "</tbody></table></div>" : '<p class="hint">No challans yet. They are made each month on the Challans page.</p>';
    $("fc-admission").hidden = !(b.can_change && b.can_make_admission);
  }
  $("fc-list").addEventListener("click", function (e) { const t = e.target.closest("[data-print-challan]"); if (t) printChallans([t.getAttribute("data-print-challan")]); });
  $("fc-admission").addEventListener("click", async function () {
    const r = await S.api("/api/v1/fees/challans/admission/" + ID, { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not made.")); return; }
    printChallans([r.body.id]);
  });
  $("sf-adm-challan").addEventListener("click", async function () {
    const id = $("sf-adm-challan").getAttribute("data-student");
    const r = await S.api("/api/v1/fees/challans/admission/" + id, { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not made.")); return; }
    printChallans([r.body.id]);
  });

  $("fe-save").addEventListener("click", async function () {
    const body = { transport: Number($("fe-transport").value || 0), scholarship_percent: Number($("fe-scholar").value || 0), fixed_discount: Number($("fe-fixed").value || 0),
      staff_child: $("fe-staff").checked, no_sibling_discount: $("fe-nosib").checked, note: $("fe-note").value.trim() };
    F.clear($("sf-terms-card"));
    if ((body.scholarship_percent || body.fixed_discount || body.staff_child) && body.note.length < 3) { F.error($("fe-note"), "Write why this student gets the discount."); $("fe-note").focus(); return; }
    const r = await S.api("/api/v1/fees/students/" + ID, { method: "PUT", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(r.body.changed.length ? "Saved." : "Nothing was changed."); feesShown = false; drawFees();
  });

  function initials(name) { const p = (name || "").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  function drawSiblings() {
    const sibs = student.family.children.filter(function (c) { return c.id !== student.id; });
    $("sf-sib-count").textContent = sibs.length || "";
    $("sf-sibs").innerHTML = sibs.length ? '<ul class="hm-list">' + sibs.map(function (c) {
      return '<li><a href="/students/' + c.id + '"><span class="sd-avatar sm">' + esc(initials(c.full_name)) + "</span><span><strong>" + esc(c.full_name) + "</strong><small>" +
        esc(c.admission_no + (c.section ? " · " + c.section : "") + (c.status && c.status !== "ACTIVE" ? " · " + (opts.statuses[c.status] || c.status) : "")) + "</small></span></a></li>";
    }).join("") + "</ul>" : '<p class="hint">No brothers or sisters at this school yet. A child admitted with the same CNIC (' + esc(student.family.guardian_cnic) + ") joins this family.</p>";
  }

  async function load() {
    const r = await S.api("/api/v1/students/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the student.")); return; }
    student = r.body;
    Object.keys(STUDENT).forEach(function (k) { $(STUDENT[k]).value = student[k] == null ? "" : student[k]; });
    Object.keys(FAMILY).forEach(function (k) { $(FAMILY[k]).value = student.family[k] || ""; });
    document.querySelectorAll('[data-kind="mobile"]').forEach(function (el) { el.value = S.phone(el.value); });
    onRelation();
    if (student.section_id && !opts.sections.some(function (s) { return s.id === student.section_id; })) {
      $("sf-section").insertAdjacentHTML("afterbegin", '<option value="' + student.section_id + '">' + esc(student.section) + "</option>");
    }
    $("sf-section").value = student.section_id || "";
    onPlace();
    const src = student.has_photo ? "/api/v1/students/" + ID + "/photo?v=" + Date.now() : "";
    showPhoto(src); $("sf-head-photo").src = src; $("sf-head-photo").hidden = !src;
    $("sf-photo-label").textContent = src ? "Change photo" : "Choose photo";
    $("sf-head-initials").textContent = src ? "" : initials(student.full_name);
    $("sf-head").hidden = false;
    $("sf-head-name").textContent = student.full_name;
    document.title = student.full_name + " · " + document.title.split(" · ").pop();
    $("sf-head-sub").textContent = student.admission_no + " · " + (student.section || "no section") + (student.roll_no ? " · roll no. " + student.roll_no : "");
    const chip = { ACTIVE: "active", LEFT: "dropped", STRUCK_OFF: "suspended" }[student.status] || "";
    $("sf-head-chips").innerHTML = '<span class="status-pill ' + chip + '">' + esc(opts.statuses[student.status]) + "</span>" +
      '<span class="ss-chip">Admitted ' + esc(S.dates.dmy(student.admitted_on)) + "</span>" +
      (student.campus && opts.campuses.length > 1 ? '<span class="ss-chip">' + esc(student.campus) + "</span>" : "") +
      (student.family.mobile ? '<span class="ss-chip">' + esc(S.phone(student.family.mobile)) + "</span>" : "");
    drawSiblings();
    drawLogins();
    const editable = student.status === "ACTIVE";
    $("sf-form").querySelectorAll("input, select, button").forEach(function (el) { el.disabled = !editable; });
    $("sf-photo-label").hidden = !editable;
    showTab(tab, true);
    drawLeaving();
  }

  (async function start() {
    const r = await S.api("/api/v1/students/options");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    opts = r.body;
    const multi = opts.campuses.length > 1;
    $("sf-section").innerHTML = '<option value="">Choose</option>' + opts.sections.map(function (s) {
      return '<option value="' + s.id + '">' + esc(s.label + (multi ? " · " + s.campus : "")) + "</option>";
    }).join("");
    $("sf-blood").insertAdjacentHTML("beforeend", opts.blood_groups.map(function (g) { return "<option>" + g + "</option>"; }).join(""));
    $("sf-relation").innerHTML = opts.relations.map(function (g) { return "<option>" + g + "</option>"; }).join("");
    $("sf-date").value = opts.today;
    if (ID) {
      $("sf-save").textContent = "Save changes"; $("sf-date-box").hidden = true; $("sf-date").required = false;
      $("sf-next").hidden = true; $("sf-back").hidden = true; $("sf-save").hidden = false;
      $("sf-check").hidden = true;
      tab = (location.hash || "").slice(1) || "profile";
      showTab(tab, true);
      await load();
    } else {
      $("sf-head").hidden = true; $("sf-steps").hidden = false;
      document.querySelectorAll("#sf-sibs-card, #sf-logins-card, #sf-leave-card, #sf-cert-card, #sf-fee-card, #sf-terms-card, #sf-challans-card, #sf-att-card").forEach(function (el) { el.remove(); });
      if (!opts.sections.length) { $("sf-none").hidden = false; $("sf-form").hidden = true; $("sf-steps").hidden = true; }
      onPlace(); onRelation();
      showStep(1);
    }
  })();
})();
