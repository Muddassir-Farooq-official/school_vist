(function () {
  "use strict";

  // Student: GET /api/v1/exams/me/datesheets, /me/admit-card/{id}, /me/admit-card/{id}/pdf
  const VA = window.VistAdmin;
  const esc = VA.escapeHtml;

  async function load() {
    const holder = document.getElementById("ex-list");
    const r = await VA.fetchJson("/api/v1/exams/me/datesheets");
    if (!r.ok) { holder.innerHTML = '<p class="home-empty">Could not load your exams.</p>'; return; }
    if (!r.body.length) { holder.innerHTML = '<p class="empty-state">No datesheet has been published for your courses yet.</p>'; return; }
    holder.innerHTML = "";
    for (const s of r.body) {
      const card = await VA.fetchJson("/api/v1/exams/me/admit-card/" + s.id);
      const c = card.ok ? card.body : { papers: [], withheld: [] };
      const elig = {};
      c.papers.forEach(function (p) { elig[p.id] = p; });
      const sec = document.createElement("section");
      sec.className = "sh-card";
      sec.innerHTML = '<div class="sh-card-head"><h2>' + esc(s.name + " \u2014 " + s.term_label) + "</h2></div>" +
        (c.withheld.length ? '<p class="dash-alert error">Your admit card is withheld until you clear: ' + esc(c.withheld.join("; ")) + ".</p>" : "") +
        '<table class="dash-table"><thead><tr><th>Date</th><th>Time</th><th>Course</th><th>Room</th><th>Status</th></tr></thead><tbody>' +
        s.papers.map(function (p) {
          const e = elig[p.id];
          return "<tr><td>" + esc(VA.formatDateLong ? VA.formatDateLong(p.exam_date) : p.exam_date) + "</td><td>" + esc(p.start_time + "\u2013" + p.end_time) +
            "</td><td>" + esc(p.course_code + " " + p.course_title) + "</td><td>" + esc(p.room) + "</td><td>" +
            (e && !e.eligible ? '<strong>Not eligible</strong> (' + esc(e.reason) + ")" : "Eligible") + "</td></tr>";
        }).join("") + "</tbody></table>" +
        '<p><a class="role-btn" href="/api/v1/exams/me/admit-card/' + s.id + '/pdf" target="_blank" rel="noopener">Download admit card</a></p>';
      holder.appendChild(sec);
    }
  }

  document.addEventListener("vistadmin:ready", function () { load(); });
})();