(function () {
  "use strict";
  // Admit a student (/students/new) or see and change one (/students/<id>), over /api/v1/students.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("sf").getAttribute("data-student");
  let opts = null, student = null, photo = "", overCapacity = false;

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
    $("sf-prev-hint").textContent = ID ? "" : first ? "Not needed for the school's first class." : "Needed for every class except the school's first.";
    overCapacity = false; $("sf-anyway").hidden = true;
  }
  $("sf-section").addEventListener("change", onPlace);
  $("sf-relation").addEventListener("change", function () { $("sf-gname-box").hidden = $("sf-relation").value === "Father"; });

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
    photo = body.photo; showPhoto(URL.createObjectURL(f)); S.toast("Photo ready.");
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
    $("sf-gname-box").hidden = $("sf-relation").value === "Father";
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
  async function save() {
    S.showError($("sf-error"), "");
    if (!$("sf-section").value) { S.showError($("sf-error"), "Choose the class and section."); return; }
    if (!ID && !photo) { S.showError($("sf-error"), "Add the student's photo."); return; }
    $("sf-save").disabled = true;
    const r = await S.api("/api/v1/students" + (ID ? "/" + ID : ""), { method: ID ? "PUT" : "POST", json: body() });
    $("sf-save").disabled = false;
    if (!r.ok) {
      S.showError($("sf-error"), S.message(r.body, "Not saved."));
      const full = r.body && r.body.error && r.body.error.details && r.body.error.details.section_full;
      $("sf-anyway").hidden = !full; $("sf-anyway").textContent = ID ? "Move anyway" : "Admit anyway";
      return;
    }
    if (ID) { S.toast(r.body.changed.length ? "Saved." : "Nothing was changed."); load(); return; }
    done(r.body);
  }
  $("sf-form").addEventListener("submit", function (e) { e.preventDefault(); save(); });
  $("sf-anyway").addEventListener("click", function () { overCapacity = true; save(); });

  function loginHtml(l, title) {
    if (!l) return "";
    return '<div class="login-card"><strong>' + esc(title) + "</strong><span>" + esc(l.who) + "</span>" +
      "<span>Username: <b>" + esc(l.username) + "</b></span>" +
      (l.password ? "<span>First password: <b class=\"mono\">" + esc(l.password) + "</b></span><small>They choose their own password at the first sign-in.</small>"
                  : "<small>Already has a sign-in: same username and password as before.</small>") + "</div>";
  }
  function done(b) {
    $("sf-form").hidden = true;
    $("sf-done").hidden = false;
    $("sf-done-title").textContent = "Admitted: " + b.admission_no;
    $("sf-done-text").textContent = $("sf-name").value.trim() + ", " + b.section + ", roll no. " + b.roll_no + "." +
      (b.siblings.length ? " Family: " + b.siblings.join(", ") + "." : "");
    $("sf-done-logins").innerHTML = loginHtml(b.parent_sign_in, "Parent's sign-in") + loginHtml(b.student_sign_in, "Student's sign-in") +
      (b.parent_sign_in || b.student_sign_in ? '<p class="hint">Print this or write it down now: the first password is shown only once.</p>' : "");
    $("sf-open").href = "/students/" + b.id;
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
    $("sf-leave-card").hidden = false;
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

  async function load() {
    const r = await S.api("/api/v1/students/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the student.")); return; }
    student = r.body;
    Object.keys(STUDENT).forEach(function (k) { $(STUDENT[k]).value = student[k] == null ? "" : student[k]; });
    Object.keys(FAMILY).forEach(function (k) { $(FAMILY[k]).value = student.family[k] || ""; });
    $("sf-gname-box").hidden = $("sf-relation").value === "Father";
    if (student.section_id && !opts.sections.some(function (s) { return s.id === student.section_id; })) {
      $("sf-section").insertAdjacentHTML("afterbegin", '<option value="' + student.section_id + '">' + esc(student.section) + "</option>");
    }
    $("sf-section").value = student.section_id || "";
    onPlace();
    const src = student.has_photo ? "/api/v1/students/" + ID + "/photo?v=" + Date.now() : "";
    showPhoto(src); $("sf-head-photo").src = src; $("sf-head-photo").hidden = !src;
    $("sf-head").hidden = false;
    $("sf-head-name").textContent = student.full_name;
    const sibs = student.family.children.filter(function (c) { return c.id !== student.id; });
    $("sf-head-meta").innerHTML = esc(student.admission_no) + " · " + esc(student.section || "no section") + (student.roll_no ? ", roll no. " + student.roll_no : "") +
      " · " + esc(opts.statuses[student.status]) + " · admitted " + esc(day(student.admitted_on)) +
      (sibs.length ? "<br>Brothers and sisters: " + sibs.map(function (c) { return '<a href="/students/' + c.id + '">' + esc(c.admission_no + " " + c.full_name) + "</a>"; }).join(", ") : "");
    drawLogins();
    const editable = student.status === "ACTIVE";
    $("sf-form").querySelectorAll("input, select, button").forEach(function (el) { el.disabled = !editable; });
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
      $("sf-save").textContent = "Save changes"; $("sf-date-box").hidden = true;
      await load();
    } else {
      if (!opts.sections.length) { $("sf-none").hidden = false; $("sf-form").hidden = true; }
      onPlace();
    }
  })();
})();
