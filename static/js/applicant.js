(function () {
  "use strict";
  // One applicant, from the first inquiry to admission (/admissions/new, /admissions/<id>), over /api/v1/admissions.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("ap").getAttribute("data-applicant");
  const API = "/api/v1/admissions";
  let opts = null, a = null, photo = "", anyway = false, step = 1;
  const FM = S.form, STEPS = 5;

  const F = { full_name: "ap-name", gender: "ap-gender", date_of_birth: "ap-dob", b_form: "ap-bform", religion: "ap-religion", nationality: "ap-nationality",
    blood_group: "ap-blood", medical_notes: "ap-medical", previous_school: "ap-pschool", previous_class: "ap-pclass", previous_result: "ap-presult",
    guardian_cnic: "ap-cnic", father_name: "ap-father", guardian_relation: "ap-relation", guardian_name: "ap-gname", mother_name: "ap-mother",
    mother_cnic: "ap-mcnic", mobile: "ap-mobile", mobile2: "ap-mobile2", address: "ap-address", how_heard: "ap-heard", notes: "ap-notes",
    existing_admission_no: "ap-own" };

  function digits(v) { return (v || "").replace(/\D/g, ""); }
  ["ap-cnic", "ap-bform", "ap-mcnic"].forEach(function (id) {
    const el = $(id);
    el.addEventListener("input", function () {
      const d = digits(el.value).slice(0, 13);
      el.value = d.length > 12 ? d.slice(0, 5) + "-" + d.slice(5, 12) + "-" + d.slice(12) : d.length > 5 ? d.slice(0, 5) + "-" + d.slice(5) : d;
    });
  });
  function options(sel, items, first) {
    sel.innerHTML = (first ? '<option value="">' + esc(first) + "</option>" : "") + items.map(function (i) { return '<option value="' + esc(i.id) + '">' + esc(i.name) + "</option>"; }).join("");
  }
  function cls() { return opts.classes.find(function (c) { return c.id === $("ap-class").value; }); }
  function onClass() {
    const c = cls();
    const keep = $("ap-group").value;
    options($("ap-group"), c ? c.groups : [], "Choose");
    $("ap-group").value = keep;
    $("ap-group-box").hidden = !(c && c.groups.length);
    $("ap-group").required = !!(c && c.groups.length);
    $("ap-matric-box").hidden = !(c && c.merit);
    FM.marks($("ap-form"));
  }
  $("ap-class").addEventListener("change", onClass);
  function onRelation() { $("ap-gname-box").hidden = $("ap-relation").value === "Father"; }
  $("ap-relation").addEventListener("change", onRelation);

  function showPhoto(src) { $("ap-photo-img").src = src; $("ap-photo-img").hidden = !src; $("ap-photo-none").hidden = !!src; }
  $("ap-photo").addEventListener("change", async function () {
    const f = $("ap-photo").files[0]; if (!f) return;
    const fd = new FormData(); fd.append("file", f);
    let r; try { r = await fetch("/api/v1/students/photos", { method: "POST", body: fd, credentials: "same-origin" }); } catch (e) { S.toast("No connection."); return; }
    const body = await r.json().catch(function () { return null; });
    if (!r.ok) { S.toast(S.message(body, "The photo was not accepted.")); $("ap-photo").value = ""; return; }
    photo = body.photo; showPhoto(URL.createObjectURL(f)); $("ap-photo-label").textContent = "Change photo";
    S.toast(ID ? "Photo ready: press Save changes to keep it." : "Photo ready.");
  });

  $("ap-cnic").addEventListener("change", async function () {
    $("ap-family-found").hidden = true;
    if (digits($("ap-cnic").value).length !== 13) return;
    const r = await S.api("/api/v1/students/families/lookup?cnic=" + encodeURIComponent($("ap-cnic").value));
    if (!r.ok || !r.body.family) return;
    const f = r.body.family;
    ["father_name", "guardian_relation", "guardian_name", "mother_name", "mother_cnic", "mobile", "mobile2", "address"].forEach(function (k) { if (!$(F[k]).value || k === "guardian_relation") $(F[k]).value = f[k] || ""; });
    $("ap-family-found").textContent = "Family of " + f.father_name + " is already here: " + f.children.map(function (c) { return c.admission_no + " " + c.full_name; }).join(", ") + ".";
    $("ap-family-found").hidden = false;
  });

  function body() {
    const b = { session_id: $("ap-session").value, class_id: $("ap-class").value, group_id: $("ap-group").value || null, campus_id: $("ap-campus").value, photo: photo };
    Object.keys(F).forEach(function (k) { b[k] = $(F[k]).value.trim(); });
    const m = $("ap-mobt").value, t = $("ap-mtot").value;
    b.matric_obtained = m === "" ? null : Number(m); b.matric_total = t === "" ? null : Number(t);
    return b;
  }
  // ---------------------------------------------------------------- a new inquiry: five short steps, as admitting a student
  function showStep(n) {
    step = n;
    $("ap-form").querySelectorAll("[data-step]").forEach(function (el) { el.hidden = Number(el.getAttribute("data-step")) !== n; });
    $("ap-steps").querySelectorAll("li").forEach(function (li) {
      const k = Number(li.getAttribute("data-go"));
      li.className = k < n ? "done" : k === n ? "now" : "";
      li.setAttribute("aria-current", k === n ? "step" : "false");
    });
    $("ap-back").hidden = n === 1; $("ap-next").hidden = n === STEPS; $("ap-save").hidden = n !== STEPS;
    S.showError($("ap-error"), "");
    if (n === STEPS) review();
    window.scrollTo(0, 0);
  }
  function stepProblem(n) { let bad = null; $("ap-form").querySelectorAll('[data-step="' + n + '"]').forEach(function (sec) { bad = FM.check(sec) || bad; }); return bad; }
  $("ap-next").addEventListener("click", function () { if (!stepProblem(step)) showStep(step + 1); });
  $("ap-back").addEventListener("click", function () { showStep(step - 1); });
  $("ap-steps").addEventListener("click", function (e) {
    const li = e.target.closest("li[data-go]"); if (!li) return;
    const n = Number(li.getAttribute("data-go"));
    for (let k = step; k < n; k++) { if (stepProblem(k)) { if (k !== step) { showStep(k); stepProblem(k); } return; } }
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
      [1, "Applying for", [["Session", "ap-session"], ["Class", "ap-class"], ["Group", "ap-group"], ["Campus", "ap-campus"], ["Already a student here", "ap-own"], ["How they heard", "ap-heard"], ["Notes", "ap-notes"]]],
      [2, "Student", [["Full name", "ap-name"], ["Gender", "ap-gender"], ["Date of birth", "ap-dob"], ["B-Form number", "ap-bform"], ["Religion", "ap-religion"], ["Nationality", "ap-nationality"], ["Blood group", "ap-blood"], ["Medical notes", "ap-medical"]]],
      [3, "Family", [["Mobile number", "ap-mobile"], ["Father's / guardian's CNIC", "ap-cnic"], ["Father's name", "ap-father"], ["Guardian is the student's", "ap-relation"], ["Guardian's name", "ap-gname"],
        ["Second contact number", "ap-mobile2"], ["Mother's name", "ap-mother"], ["Mother's CNIC", "ap-mcnic"], ["Home address", "ap-address"]]],
      [4, "Previous school", [["School", "ap-pschool"], ["Last class there", "ap-pclass"], ["Result / board roll no.", "ap-presult"], ["Matric marks obtained", "ap-mobt"], ["Matric total marks", "ap-mtot"]]],
    ];
    $("ap-review").innerHTML = groups.map(function (g) {
      const rows = g[2].map(function (f) { const v = shown(f[1]); return v ? "<div><dt>" + esc(f[0]) + "</dt><dd>" + esc(v) + "</dd></div>" : ""; }).join("");
      const pic = g[0] === 2 && photo ? '<img class="stx-review-photo" alt="Applicant\'s photo" src="' + esc($("ap-photo-img").src) + '">' : "";
      return '<section class="stx-review-group"><header><h3>' + esc(g[1]) + '</h3><button type="button" class="link-btn" data-go="' + g[0] + '">Change</button></header>' +
        pic + "<dl>" + (rows || '<div><dd class="hint">Nothing written yet.</dd></div>') + "</dl></section>";
    }).join("") + (missingNow().length ? '<p class="notice">Before the test the form needs: ' + esc(missingNow().join(", ")) + ". You can save now and add these later.</p>" : "");
  }
  function missingNow() {
    const need = [["photo", !photo], ["date of birth", !$("ap-dob").value], ["B-Form", !$("ap-bform").value.trim()], ["father's / guardian's CNIC", !$("ap-cnic").value.trim()], ["father's name", !$("ap-father").value.trim()]];
    return need.filter(function (n) { return n[1]; }).map(function (n) { return n[0]; });
  }
  $("ap-review").addEventListener("click", function (e) { const b = e.target.closest("[data-go]"); if (b) showStep(Number(b.getAttribute("data-go"))); });

  $("ap-form").addEventListener("submit", async function (e) {
    e.preventDefault(); S.showError($("ap-error"), "");
    if (!ID && step !== STEPS) { $("ap-next").click(); return; }
    let bad = null;
    if (ID) { $("ap-form").querySelectorAll("[data-step]").forEach(function (sec) { if (!sec.hidden) bad = bad || FM.check(sec); }); }
    else { for (let k = 1; k < STEPS && !bad; k++) { bad = stepProblem(k); if (bad) { showStep(k); stepProblem(k); } } }
    if (bad) return;
    $("ap-save").disabled = true;
    const r = await S.api(API + "/applicants" + (ID ? "/" + ID : ""), { method: ID ? "PUT" : "POST", json: body() });
    $("ap-save").disabled = false;
    if (!r.ok) { S.showError($("ap-error"), S.message(r.body, "Not saved.")); return; }
    if (!ID) { location.href = "/admissions/" + r.body.id; return; }
    S.toast(r.body.changed.length ? "Saved." : "Nothing was changed."); load();
  });

  // ---------------------------------------------------------------- steps
  async function act(path, json, ok) {
    const r = await S.api(API + "/applicants/" + ID + path, { method: "POST", json: json });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return null; }
    if (ok) S.toast(ok);
    await load(); return r.body;
  }
  $("ap-complete").addEventListener("click", function () { act("/complete", undefined, "The form is complete."); });
  $("ap-reopen").addEventListener("click", function () { act("/reopen", undefined, "Opened again."); });
  $("ap-close").addEventListener("click", function () {
    const why = $("ap-close-reason").value.trim();
    if (why.length < 3) { S.toast("Write why the applicant is not admitted."); return; }
    act("/close", { reason: why }, "Closed.");
  });
  $("ap-marks-save").addEventListener("click", async function () {
    const t = $("ap-test").value, i = $("ap-int").value;
    const r = await S.api(API + "/applicants/" + ID + "/marks", { method: "PUT", json: { test_marks: t === "" ? null : Number(t), interview_marks: i === "" ? null : Number(i) } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast("Marks saved."); load();
  });

  function sectionsFor() {
    return opts.sections.filter(function (s) { return s.session_id === a.session_id && s.class_id === a.class_id && (!a.group_id || s.group === a.group); });
  }
  function onSection() {
    const s = opts.sections.find(function (x) { return x.id === $("ap-section").value; });
    $("ap-section-hint").textContent = s ? (s.capacity ? s.students + " of " + s.capacity + " places taken" : s.students + " students") : "";
    anyway = false; $("ap-admit-anyway").hidden = true;
  }
  $("ap-section").addEventListener("change", onSection);
  async function admit() {
    S.showError($("ap-admit-error"), "");
    const r = await S.api(API + "/applicants/" + ID + "/admit", { method: "POST", json: { section_id: $("ap-section").value, over_capacity: anyway } });
    if (!r.ok) {
      S.showError($("ap-admit-error"), S.message(r.body, "Not admitted."));
      $("ap-admit-anyway").hidden = !(r.body && r.body.error && r.body.error.details && r.body.error.details.section_full);
      return;
    }
    done(r.body); load();
  }
  $("ap-admit").addEventListener("click", function () { if (!$("ap-section").value) { S.toast("Choose the section."); return; } admit(); });
  $("ap-admit-anyway").addEventListener("click", function () { anyway = true; admit(); });

  function loginHtml(l, title) {
    if (!l) return "";
    return '<div class="login-card"><strong>' + esc(title) + "</strong><span>" + esc(l.who) + "</span><span>Username: <b>" + esc(l.username) + "</b></span>" +
      (l.password ? '<span>First password: <b class="mono">' + esc(l.password) + "</b></span><small>They choose their own password at the first sign-in.</small>"
                  : "<small>Already has a sign-in: same username and password as before.</small>") + "</div>";
  }
  function done(b) {
    $("ap-done").hidden = false;
    $("ap-done-title").textContent = "Admitted: " + b.admission_no;
    $("ap-done-text").textContent = b.existing ? (b.moved_now ? "Moved to " + b.section + ", roll no. " + b.roll_no + "." : "Admitted to " + b.section + ": they move there at promotion to the next session.")
      : a.full_name + ", " + b.section + ", roll no. " + b.roll_no + "." + (b.siblings.length ? " Family: " + b.siblings.join(", ") + "." : "");
    $("ap-done-logins").innerHTML = loginHtml(b.parent_sign_in, "Parent's sign-in") + loginHtml(b.student_sign_in, "Student's sign-in") +
      (b.parent_sign_in || b.student_sign_in ? '<p class="hint">Print this or write it down now: the first password is shown only once.</p>' : "");
    $("ap-done-open").href = "/students/" + b.id;
    $("ap-adm-challan").setAttribute("data-student", b.id);
    $("ap-adm-challan").hidden = !opts.makes_challans || !!b.existing;
    window.scrollTo(0, 0);
  }
  $("ap-print").addEventListener("click", function () { window.print(); });
  $("ap-adm-challan").addEventListener("click", async function () {
    const r = await S.api("/api/v1/fees/challans/admission/" + $("ap-adm-challan").getAttribute("data-student"), { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Not made.")); return; }
    try { sessionStorage.setItem("challan_print_ids", JSON.stringify([r.body.id])); sessionStorage.removeItem("challan_print_mine"); } catch (e) { return; }
    location.href = "/fees/challans/print";
  });

  function pct(v) { return v == null ? "-" : v + "%"; }
  async function load() {
    const r = await S.api(API + "/applicants/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the applicant.")); return; }
    a = r.body;
    $("ap-session").value = a.session_id; $("ap-class").value = a.class_id; onClass(); $("ap-group").value = a.group_id || ""; $("ap-campus").value = a.campus_id;
    Object.keys(F).forEach(function (k) { $(F[k]).value = a[k] == null ? "" : a[k]; });
    $("ap-mobt").value = a.matric_obtained == null ? "" : a.matric_obtained; $("ap-mtot").value = a.matric_total == null ? "" : a.matric_total;
    document.querySelectorAll('[data-kind="mobile"]').forEach(function (el) { el.value = S.phone(el.value); });
    onRelation();
    photo = "";
    const src = a.has_photo ? API + "/applicants/" + ID + "/photo?v=" + Date.now() : "";
    showPhoto(src); $("ap-head-photo").src = src; $("ap-head-photo").hidden = !src;
    $("ap-head").hidden = false;
    $("ap-head-name").textContent = a.full_name;
    const p = (a.full_name || "").trim().split(/\s+/);
    $("ap-head-initials").textContent = src ? "" : (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase();
    $("ap-photo-label").textContent = src ? "Change photo" : "Choose photo";
    $("ap-head-meta").textContent = a.application_no + " · " + a["class"] + (a.group ? " " + a.group : "") + " · " + a.session + (opts.campuses.length > 1 ? " · " + a.campus : "");
    const tone = { INQUIRY: "pending", FORM: "pending", TESTED: "approved", ADMITTED: "active", CLOSED: "dropped" }[a.step] || "";
    $("ap-head-chips").innerHTML = '<span class="status-pill ' + tone + '">' + esc(opts.steps[a.step]) + "</span>" +
      (a.mobile ? '<span class="ss-chip">' + esc(S.phone(a.mobile)) + "</span>" : "") + (a.closed_reason ? '<span class="ss-chip">' + esc(a.closed_reason) + "</span>" : "");
    const open = a.step === "INQUIRY" || a.step === "FORM" || a.step === "TESTED";
    $("ap-missing").hidden = !(a.step === "INQUIRY" && a.missing.length);
    $("ap-missing").textContent = "Still needed for a complete form: " + a.missing.join(", ") + ".";
    $("ap-complete").hidden = a.step !== "INQUIRY";
    $("ap-slip").hidden = !(a.test_total || a.interview_total) || a.step === "INQUIRY"; $("ap-slip").href = "/admissions/" + ID + "/slip";
    $("ap-student").hidden = !a.student_id; $("ap-student").href = "/students/" + a.student_id;
    $("ap-reopen").hidden = a.step !== "CLOSED";
    $("ap-close-box").hidden = !open;
    const res = a.result, boxes = [];
    if (a.test_total) boxes.push(["Entry test", a.test_marks == null ? "-" : a.test_marks + " / " + a.test_total, pct(res.test_percent)]);
    if (a.interview_total) boxes.push(["Interview", a.interview_marks == null ? "-" : a.interview_marks + " / " + a.interview_total, pct(res.interview_percent)]);
    if (a.merit_class) boxes.push(["Matric", a.matric_total ? a.matric_obtained + " / " + a.matric_total : "-", pct(res.matric_percent)]);
    if (a.merit_class) boxes.push(["Merit score", res.merit_score == null ? "-" : res.merit_score, "Matric 50 · test 30 · interview 20"]);
    $("ap-result").innerHTML = boxes.map(function (b) { return "<div><small>" + esc(b[0]) + "</small><b>" + esc(b[1]) + '</b><small class="hint">' + esc(b[2]) + "</small></div>"; }).join("") +
      (res.problems.length ? '<div class="bad"><small>Cannot be admitted</small><b>' + esc(res.problems.join(", ")) + "</b></div>" : "");
    $("ap-result").hidden = !boxes.length;
    const marking = (a.step === "FORM" || a.step === "TESTED") && (a.test_total || a.interview_total);
    $("ap-marks-card").hidden = !marking;
    $("ap-test-box").hidden = !a.test_total; $("ap-int-box").hidden = !a.interview_total;
    $("ap-test-total").textContent = a.test_total ? "(out of " + a.test_total + ")" : ""; $("ap-int-total").textContent = a.interview_total ? "(out of " + a.interview_total + ")" : "";
    $("ap-test").value = a.test_marks == null ? "" : a.test_marks; $("ap-int").value = a.interview_marks == null ? "" : a.interview_marks;
    $("ap-admit-card").hidden = !res.can_admit;
    if (res.can_admit) {
      options($("ap-section"), sectionsFor().map(function (s) { return { id: s.id, name: s.label + (opts.campuses.length > 1 ? " · " + s.campus : "") }; }), "Choose");
      onSection();
    }
    $("ap-save").textContent = "Save changes";
    $("ap-form").querySelectorAll("input, select, button").forEach(function (el) { el.disabled = !open; });
    $("ap-bar").hidden = !open; $("ap-photo-label").hidden = !open;
  }

  (async function start() {
    const r = await S.api(API + "/options");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    opts = r.body;
    options($("ap-session"), opts.sessions.map(function (s) { return { id: s.id, name: s.name + (s.current ? " (current)" : " (next)") }; }));
    options($("ap-class"), opts.classes, "Choose");
    options($("ap-campus"), opts.campuses);
    $("ap-blood").insertAdjacentHTML("beforeend", opts.blood_groups.map(function (g) { return "<option>" + g + "</option>"; }).join(""));
    options($("ap-relation"), opts.relations.map(function (x) { return { id: x, name: x }; }));
    if (!opts.sessions.length) { $("ap-error").hidden = false; $("ap-error").textContent = "There is no current session yet (School setup)."; }
    if (ID) {
      $("ap-check").remove(); $("ap-save").hidden = false;
      await load();
    } else {
      $("ap-steps").hidden = false; onClass(); onRelation(); showStep(1);
    }
    FM.marks($("ap-form"));
  })();
})();
