(function () {
  "use strict";
  // Report cards: one student's, or every student's of a section (?section=), one A4 page each.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const EXAM = $("rp").getAttribute("data-exam"), ONE = $("rp").getAttribute("data-student"), SEC = new URLSearchParams(location.search).get("section");
  function nth(n) { const t = n % 100, e = n % 10; return n + (t > 10 && t < 14 ? "th" : e === 1 ? "st" : e === 2 ? "nd" : e === 3 ? "rd" : "th"); }

  function card(c) {
    const r = c.result;
    return '<article class="rp-card"><header class="rp-head">' + (c.school.has_logo ? '<img src="/school-logo" alt="">' : "") + "<div><h1>" + esc(c.school.name) + "</h1><p>" +
      esc([c.school.address, c.school.phone].filter(Boolean).join(" · ")) + "</p></div></header>" +
      '<h2 class="rp-title">Report card · ' + esc(c.exam.name) + " · " + esc(c.session) + "</h2>" +
      '<dl class="rp-who"><div><dt>Student</dt><dd><b>' + esc(c.student.name) + "</b></dd></div><div><dt>Father</dt><dd>" + esc(c.student.father) + "</dd></div>" +
      "<div><dt>Class</dt><dd>" + esc(c.student["class"]) + "</dd></div><div><dt>Roll no.</dt><dd>" + esc(c.student.roll_no || "-") + "</dd></div>" +
      "<div><dt>Admission no.</dt><dd>" + esc(c.student.admission_no) + "</dd></div>" + (c.attendance ? "<div><dt>Attendance</dt><dd>" + (c.attendance.percent == null ? "-" : c.attendance.percent + "%") + " (" + (c.attendance.present + c.attendance.late) + " of " + c.attendance.marked + " days)</dd></div>" : "") + "</dl>" +
      '<table class="rp-table"><thead><tr><th>Subject</th><th class="num">Total</th><th class="num">Pass</th><th class="num">Obtained</th><th class="num">%</th><th>Grade</th></tr></thead><tbody>' +
      r.cells.map(function (x) {
        const pc = x.marks == null ? "" : Math.round(x.marks * 1000 / x.total) / 10;
        return "<tr" + (x.marks != null && !x.passed ? ' class="rp-fail"' : "") + "><td>" + esc(x.subject) + (x.counted ? "" : " <small>(not counted)</small>") + '</td><td class="num">' + x.total + '</td><td class="num">' + x.pass +
          '</td><td class="num">' + (x.absent ? "Absent" : x.marks == null ? "-" : x.marks) + '</td><td class="num">' + pc + "</td><td>" + esc(x.grade) + "</td></tr>";
      }).join("") + '</tbody><tfoot><tr><th>Total</th><th class="num">' + r.total + '</th><th></th><th class="num">' + r.obtained + '</th><th class="num">' + (r.percent == null ? "-" : r.percent) + "</th><th>" + esc(r.grade) + "</th></tr></tfoot></table>" +
      '<div class="rp-sum"><div><small>Result</small><b class="' + (r.result === "Pass" ? "ok" : "bad") + '">' + esc(r.result) + "</b></div><div><small>Position in section</small><b>" + (r.position ? nth(r.position) + " of " + c.of : "-") + "</b></div>" +
      "<div><small>Grade</small><b>" + esc(r.grade) + "</b></div><div><small>Percentage</small><b>" + (r.percent == null ? "-" : r.percent + "%") + "</b></div></div>" +
      (r.remark ? '<p class="rp-remark"><b>Class teacher\'s remark:</b> ' + esc(r.remark) + "</p>" : "") +
      '<p class="rp-scale">' + c.scale.map(function (s) { return esc(s.grade) + " " + s.min + "%+"; }).join(" · ") + "</p>" +
      '<footer class="rp-sign"><span>Class teacher<br><small>' + esc(c.class_teacher) + "</small></span><span>Principal</span><span>Parent</span></footer></article>";
  }
  (async function () {
    let ids = ONE ? [ONE] : [];
    if (!ONE && SEC) {
      const r = await S.api("/api/v1/exams/" + EXAM + "/results?section_id=" + SEC);
      if (!r.ok) { $("rp-note").textContent = S.message(r.body, "Could not load."); return; }
      ids = r.body.rows.map(function (x) { return x.id; });
    }
    const cards = [];
    for (const id of ids) {
      const r = await S.api("/api/v1/exams/" + EXAM + "/report/" + id);
      if (r.ok) cards.push(card(r.body)); else { $("rp-note").textContent = S.message(r.body, "Could not load."); }
    }
    $("rp-cards").innerHTML = cards.join("");
    if (cards.length) $("rp-note").textContent = cards.length + (cards.length === 1 ? " report card" : " report cards") + ", one A4 page each.";
  })();
  $("rp-print").addEventListener("click", function () { window.print(); });
})();
