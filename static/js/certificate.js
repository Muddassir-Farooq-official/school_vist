(function () {
  "use strict";
  // A certificate on the school's letterhead. Printing counts the print: the first is the original, later ones say DUPLICATE.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("ct").getAttribute("data-cert");
  const M = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  function day(iso) { if (!iso) return ""; const p = iso.split("-"); return Number(p[2]) + " " + M[Number(p[1]) - 1] + " " + p[0]; }
  let c = null;

  function draw() {
    const d = c.data, he = d.gender === "F" ? "She" : "He", his = d.gender === "F" ? "Her" : "His", rel = d.gender === "F" ? "daughter" : "son";
    const s = c.school;
    $("ct-school").textContent = s.name;
    $("ct-school-meta").textContent = [s.address, s.city].filter(Boolean).join(", ") + [s.phone && " · " + s.phone, s.email && " · " + s.email].filter(Boolean).join("") +
      (s.registration_no ? " · Reg. no. " + s.registration_no : "");
    $("ct-logo").hidden = !c.logo; if (c.logo) $("ct-logo").src = "/school-logo";
    $("ct-title").textContent = c.label;
    $("ct-serial").textContent = "No. " + c.serial;
    $("ct-date").textContent = "Date: " + day(c.issued_on);
    let body;
    if (c.kind === "SLC") {
      body = "<p>Certified that <b>" + esc(d.name) + "</b>, " + rel + " of <b>" + esc(d.father_name) + "</b>, Admission No. <b>" + esc(d.admission_no) +
        "</b>, was a bona fide student of this school from <b>" + esc(day(d.admitted_on)) + "</b> to <b>" + esc(day(d.left_on)) + "</b>.</p>" +
        "<p>" + his + " date of birth, as entered in the school's admission register, is <b>" + esc(day(d.date_of_birth)) + "</b> (" + esc(d.date_of_birth_words) + ").</p>" +
        "<p>" + he + " bore a <b>" + esc(d.conduct.toLowerCase()) + "</b> moral character while at the school. We wish " + (d.gender === "F" ? "her" : "him") + " success.</p>";
      $("ct-table").innerHTML = [["Admitted to", d.admitted_class], ["Left from", d.class_now], ["Last exam passed", d.last_exam], ["Conduct", d.conduct], ["Reason for leaving", d.reason]]
        .map(function (r) { return "<dt>" + esc(r[0]) + "</dt><dd>" + esc(r[1] || "-") + "</dd>"; }).join("");
    } else {
      const leftNote = d.left_on ? "from <b>" + esc(day(d.admitted_on)) + "</b> to <b>" + esc(day(d.left_on)) + "</b>" : "since <b>" + esc(day(d.admitted_on)) + "</b> and is studying in <b>" + esc(d.class_now) + "</b>";
      body = "<p>Certified that <b>" + esc(d.name) + "</b>, " + rel + " of <b>" + esc(d.father_name) + "</b>, Admission No. <b>" + esc(d.admission_no) +
        "</b>, has been a student of this school " + leftNote + ".</p><p>To the best of our knowledge " + he.toLowerCase() + " bears a <b>" + esc(d.conduct.toLowerCase()) +
        "</b> moral character. " + he + " has not taken part in anything against the law or the school's discipline.</p>";
      $("ct-table").innerHTML = "";
    }
    $("ct-body").innerHTML = body;
    $("ct-qr").innerHTML = c.qr_svg;            // made by the server from the certificate's own address
    $("ct-url").textContent = c.verify_url.replace(/^https?:\/\//, "");
    $("ct-principal").textContent = s.principal_name || "";
    $("ct-dup").hidden = !c.duplicate;
    $("ct-note").textContent = c.duplicate ? "Printed before (" + (c.prints === 1 ? "once" : c.prints + " times") + "): this print says DUPLICATE." : "Not printed yet: the first print is the original.";
    $("ct-paper").hidden = false;
  }
  $("ct-print").addEventListener("click", async function () {
    const r = await S.api("/api/v1/certificates/" + ID + "/print", { method: "POST" });
    if (!r.ok) { S.toast(S.message(r.body, "Could not print.")); return; }
    c.duplicate = r.body.duplicate; c.prints = r.body.prints; draw();
    window.print();
    c.duplicate = true; draw();                  // the next print is a duplicate
  });
  (async function () {
    const r = await S.api("/api/v1/certificates/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the certificate.")); return; }
    c = r.body; draw();
    $("ct-back").href = "/students/" + c.student_id;
  })();
})();
