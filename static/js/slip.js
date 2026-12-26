(function () {
  "use strict";
  // The applicant's printable test slip: the school, the candidate, the class, and when and where the test is.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("sl").getAttribute("data-applicant");
  $("sl-print").addEventListener("click", function () { window.print(); });
  $("sl-back").href = "/admissions/" + ID;
  (async function () {
    const [r, sc] = await Promise.all([S.api("/api/v1/admissions/applicants/" + ID), S.api("/api/v1/school")]);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const a = r.body, school = sc.ok ? sc.body : {};
    $("sl-school").textContent = school.name || "";
    if (school.logo) { $("sl-logo").src = "/school-logo"; $("sl-logo").hidden = false; }
    $("sl-school-meta").textContent = [school.address, school.city, school.phone].filter(Boolean).join(" · ");
    $("sl-photo").src = a.has_photo ? "/api/v1/admissions/applicants/" + ID + "/photo" : ""; $("sl-photo").hidden = !a.has_photo;
    const rows = [["Application no.", a.application_no], ["Name", a.full_name], ["Father's name", a.father_name], ["Class", a["class"] + (a.group ? " " + a.group : "")],
      ["Session", a.session], ["Campus", a.campus], ["Test", a.test_when || "The school will tell you"], ["Place", a.test_place || "-"]];
    if (a.interview_total) rows.push(["Interview", "After the test (the school will tell you the time)"]);
    $("sl-rows").innerHTML = rows.map(function (x) { return "<dt>" + esc(x[0]) + "</dt><dd>" + esc(x[1]) + "</dd>"; }).join("");
    $("sl-card").hidden = false;
  })();
})();
