(function () {
  "use strict";
  // Each person's home page, from /api/v1/home: the setup checklist, numbers, admissions waiting, tests to mark,
  // children's cards and recent activity, as their roles allow.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ICON = {
    fees: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/><path d="M18 12a2 2 0 0 0 0 4h4v-4Z"/></svg>',
    attendance: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/><path d="m9 16 2 2 4-4"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
    students: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
    home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>',
    grid: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>',
    file: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>',
    camera: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/><circle cx="12" cy="13" r="3"/></svg>'
  };
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const HIDE_KEY = "school_setup_hidden_until";

  function greet(name) {
    const h = new Date().getHours();
    return (h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening") + ", " + (name || "").split(" ")[0];
  }
  function today() { const d = new Date(); return DAYS[d.getDay()] + ", " + d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear(); }
  function when(iso) {
    const d = new Date(iso), mins = Math.round((Date.now() - d.getTime()) / 60000);
    if (mins < 1) return "just now"; if (mins < 60) return mins + " min ago";
    if (mins < 1440) return Math.round(mins / 60) + " h ago";
    return d.getDate() + " " + MONTHS[d.getMonth()];
  }
  function kpi(tone, icon, label, value, sub, href) {
    return '<a class="kpi" data-tone="' + tone + '" href="' + href + '"><span class="kpi-icon">' + ICON[icon] + '</span><span class="kpi-label">' + esc(label) +
      '</span><strong class="kpi-value">' + esc(value) + '</strong><span class="kpi-sub">' + esc(sub) + "</span></a>";
  }
  function row(label, sub, n, href) {
    return "<li><span>" + (href ? '<a href="' + href + '">' + esc(label) + "</a>" : "<b>" + esc(label) + "</b>") + (sub ? "<small>" + esc(sub) + "</small>" : "") +
      '</span><span class="hm-count' + (n ? "" : " zero") + '">' + esc(n) + "</span></li>";
  }

  function drawSetup(s) {
    let until = 0; try { until = Number(localStorage.getItem(HIDE_KEY) || 0); } catch (e) { until = 0; }
    if (!s || s.done === s.total || until > Date.now()) return;
    const next = s.steps.find(function (x) { return !x.done; });
    const box = $("hm-setup");
    box.innerHTML = '<div class="og-setup-head"><div><h2 class="panel-title">Set up your school: ' + s.done + " of " + s.total + " done</h2>" +
      '<p class="cc-meta">Do these in order. Each one ticks itself when it is done.' + (next ? " Next: <strong>" + esc(next.title) + "</strong>." : "") + "</p></div>" +
      '<button type="button" class="link-btn" id="hm-setup-hide">Hide for 7 days</button></div>' +
      '<div class="og-progress"><i style="width:' + Math.round(100 * s.done / s.total) + '%"></i></div><ol class="og-steps">' +
      s.steps.map(function (x) {
        return '<li class="' + (x.done ? "ok" : "todo") + (next && x.key === next.key ? " next" : "") + '"><div><strong>' + esc(x.title) + "</strong><small>" + esc(x.text) + "</small></div>" +
          (x.done ? '<span class="og-done">Done</span>' : '<span class="og-acts"><a class="role-btn small-btn" href="' + esc(x.link) + '">Do it</a><button type="button" class="link-btn" data-how="' + esc(x.key) + '">Show me how</button></span>') +
          '<p class="og-how" id="how-' + esc(x.key) + '" hidden>' + esc(x.how) + "</p></li>";
      }).join("") + "</ol>";
    box.hidden = false;
    box.addEventListener("click", function (e) {
      const how = e.target.closest("[data-how]");
      if (how) { const p = $("how-" + how.getAttribute("data-how")); p.hidden = !p.hidden; how.textContent = p.hidden ? "Show me how" : "Hide"; }
      if (e.target.id === "hm-setup-hide") { try { localStorage.setItem(HIDE_KEY, String(Date.now() + 7 * 86400000)); } catch (err) { /* not remembered */ } box.hidden = true; }
    });
  }

  document.addEventListener("click", async function (e) {
    if (e.target.id === "hm-push-on") { const st = await window.School.push.enable(); $("hm-push").hidden = st === "on" || st === "blocked"; if (st === "on") window.School.toast("Notifications are on."); }
    if (e.target.id === "hm-push-later") { try { localStorage.setItem("school_push_later", String(Date.now() + 14 * 86400000)); } catch (x) { /* not kept */ } $("hm-push").hidden = true; }
  });
  function resLine(c) {
    if (!c.results || !c.results.length) return "";
    const r = c.results[0], nth = function (n) { const t = n % 100, e = n % 10; return n + (t > 10 && t < 14 ? "th" : e === 1 ? "st" : e === 2 ? "nd" : e === 3 ? "rd" : "th"); };
    return '<span class="hm-fee">' + esc(r.exam) + ": <b>" + (r.percent == null ? "-" : r.percent + "%") + " " + esc(r.grade) + "</b>" + (r.position ? " · " + nth(r.position) + " in the section" : "") +
      ' · <a href="/report-card/' + r.exam_id + "/" + c.id + '">Report card</a></span>';
  }
  function attLine(a) {
    if (!a || !a.month || !a.month.marked) return a && a.today ? '<span class="hm-fee">Today: <b>' + esc(a.today_label) + "</b></span>" : "";
    return '<span class="hm-fee' + (a.today === "A" ? " late" : "") + '">Attendance in ' + esc(a.month_name.split(" ")[0]) + ": <b>" + a.month.percent + "%</b>" +
      (a.month.absent ? " · " + a.month.absent + " absent" : "") + (a.today ? " · today <b>" + esc(a.today_label) + "</b>" : "") + "</span>";
  }
  function feeLine(f) {
    if (!f) return "";
    const money = function (n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); };
    if (!f.owed) return f.paid_month ? '<span class="hm-fee ok">Fees paid: ' + esc(f.paid_month) + "</span>" : "";
    return '<span class="hm-fee' + (f.late ? " late" : "") + '">' + (f.late ? "Late: " : "To pay: ") + "<b>" + money(f.owed) + "</b>" +
      (f.late ? (f.fine_today ? " + fine " + money(f.fine_today) : "") : " by " + esc(window.School.dates.dmy(f.due_on))) + "</span>" +
      '<button type="button" class="btn small hm-fee-print" data-challan="' + f.challan_id + '">Print the challan</button>';
  }
  document.addEventListener("click", function (e) {
    const b = e.target.closest(".hm-fee-print"); if (!b) return;
    try { sessionStorage.setItem("challan_print_ids", JSON.stringify([b.getAttribute("data-challan")])); sessionStorage.setItem("challan_print_mine", "1"); } catch (x) { return; }
    location.href = "/fees/challans/print";
  });

  function draw(d) {
    $("hm-greet").textContent = greet(d.name);
    $("hm-date").textContent = today();
    let shown = 0;
    drawSetup(d.setup);
    if (d.numbers) {
      const n = d.numbers;
      if (n.session) { $("hm-session").textContent = "Session " + n.session; $("hm-session").hidden = false; }
      $("hm-kpis").innerHTML = kpi("blue", "students", "Students", n.students, "studying now", "/students") +
        kpi("purple", "home", "Families", n.families, "one parent sign-in each", "/students") +
        kpi("teal", "grid", "Sections", n.sections, n.session ? "in " + n.session : "no current session", "/admin/setup#sections") +
        kpi("green", "plus", "Admitted this month", n.new_this_month, "new students", "/students") +
        kpi("orange", "file", "Applicants waiting", d.admissions ? d.admissions.inquiries + d.admissions.forms + d.admissions.tested : 0, "inquiries, forms and tested", "/admissions") +
        kpi("red", "camera", "Photos missing", n.no_photo, n.no_photo ? "add them on each student's page" : "every student has one", "/students?no_photo=1");
      $("hm-kpis").hidden = false;
      $("hm-campus-rows").innerHTML = n.campuses.map(function (c) {
        return "<tr><td>" + esc(c.name) + '</td><td class="num">' + c.students + '</td><td class="num">' + c.girls + '</td><td class="num">' + (c.students - c.girls) + "</td></tr>";
      }).join("") || '<tr><td colspan="4" class="empty-state">No campuses yet.</td></tr>';
      $("hm-campus").hidden = false; shown += 1;
    }
    if (d.fees) {
      const f = d.fees, money = function (n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); };
      $("hm-fees").innerHTML = kpi("green", "fees", "Received today", money(f.today), "cash and bank", "/fees/payments") +
        kpi("blue", "fees", "Received in " + f.month_name.split(" ")[0], money(f.month), "this month so far", "/fees/payments?month=1") +
        kpi("orange", "file", "Still to come", money(f.owed), "on open challans", "/fees/challans?status=UNPAID") +
        kpi("red", "clock", "Late", f.defaulters, f.defaulters === 1 ? "challan past its due date" : "challans past their due date", "/fees/defaulters");
      $("hm-fees").hidden = false;
      if (d.roles.indexOf("ACCOUNTS") !== -1 && d.roles.indexOf("ADMIN") === -1) $("hm-kpis").parentNode.insertBefore($("hm-fees"), $("hm-kpis"));
    }
    if (d.attendance) {
      const t = d.attendance;
      $("hm-att").innerHTML = t.closed ? kpi("teal", "attendance", "Today", "Closed", t.closed, "/attendance") :
        kpi("teal", "attendance", "At school today", t.percent == null ? "-" : t.percent + "%", "of the roll calls taken", "/attendance") +
        kpi("red", "attendance", "Absent today", t.absent, "students", "/attendance") +
        kpi("orange", "clock", "Roll calls not taken", t.not_taken_count, t.not_taken.length ? t.not_taken.slice(0, 3).join(", ") + (t.not_taken_count > 3 ? " …" : "") : "all taken", "/attendance") +
        kpi("green", "attendance", "Roll calls taken", t.taken + " of " + t.sections, "sections", "/attendance");
      const st = d.staff_today;
      if (st && !st.closed) {
        $("hm-att").innerHTML += st.taken ? kpi("blue", "students", "Staff here", (st.staff - st.absent - st.leave) + " of " + st.staff, st.absent + " absent · " + st.leave + " leave · " + st.late + " late", "/staff/attendance")
          : kpi("orange", "students", "Staff attendance", "Not taken", st.staff + " staff today", "/staff/attendance");
      }
      $("hm-att").hidden = false;
    }
    if (d.roll_calls) {
      $("hm-rc-list").innerHTML = d.roll_calls.map(function (x) {
        return "<li><span><b>" + esc(x.label) + "</b><small>" + x.students + " students</small></span>" + (x.closed ? '<span class="status-pill cancelled">' + esc(x.closed) + "</span>" :
          x.taken ? '<span class="status-pill active">Taken</span>' : '<a class="role-btn small-btn" href="/attendance?section=' + x.id + '">Take it</a>') + "</li>";
      }).join("") || '<li><span class="empty-state">You are not the class teacher of a section. The school admin chooses class teachers.</span></li>';
      $("hm-rc").hidden = false; shown += 1;
    }
    if (d.lessons && d.lessons.length) {
      $("hm-les-list").innerHTML = d.lessons.map(function (x) {
        return "<li><span><b>" + esc(x.subject) + " · " + esc(x.section) + "</b><small>Period " + esc(x.period) + ", " + x.starts + "–" + x.ends + '</small></span><a class="link-btn" href="/diary?section=' + x.section_id + '">Diary</a></li>';
      }).join("");
      $("hm-les").hidden = false; shown += 1;
    }
    if (d.admissions) {
      const a = d.admissions;
      $("hm-adm-list").innerHTML = row("New inquiries", "the form still has gaps", a.inquiries, "/admissions?step=INQUIRY") +
        row("Waiting for test marks", "the form is complete", a.waiting_marks, "/admissions/marking") +
        row("Ready to admit", "form complete or tested", a.forms - a.waiting_marks + a.tested, "/admissions?step=TESTED") +
        row("Offered a Class 11 seat", "within the seats, not admitted yet", a.offered, "/admissions/merit") +
        row("Admitted from applications", "", a.admitted, "/admissions?step=ADMITTED");
      $("hm-adm").hidden = false; shown += 1;
    }
    if (d.teacher) {
      const t = d.teacher;
      $("hm-teach-list").innerHTML = t.classes.map(function (c) {
        return row(c["class"] + " (" + c.session + ")", [c.when, c.place].filter(Boolean).join(" · ") || c.applicants + " applicants", c.to_mark, "/admissions/marking");
      }).join("") || '<li><span class="empty-state">No admission tests to mark. The school admin chooses the examiners for each class.</span></li>';
      $("hm-teach").hidden = false; shown += 1;
    }
    if (d.children && window.School.push && window.School.push.supported()) {
      let later = 0; try { later = Number(localStorage.getItem("school_push_later") || 0); } catch (e) { later = 0; }
      window.School.push.state().then(function (st) { if (st === "off" && later < Date.now()) $("hm-push").hidden = false; });
    }
    if (d.children) {
      const own = d.roles.indexOf("STUDENT") !== -1 && d.roles.indexOf("PARENT") === -1;
      $("hm-kids-h").lastChild.textContent = own ? " Your record" : " Your children";
      $("hm-kids-list").innerHTML = d.children.map(function (c) {
        const pic = c.has_photo ? '<img src="/api/v1/home/photo/' + c.id + '" alt="" loading="lazy" />' : '<span class="hm-kid-none" aria-hidden="true">' + esc(c.name.charAt(0)) + "</span>";
        return '<div class="hm-kid">' + pic + "<div><b>" + esc(c.name) + "</b><span>" + esc(c["class"] ? c["class"] + " · Section " + c.section : c.status_label) +
          (c.roll_no ? " · Roll no. " + c.roll_no : "") + "</span><span>Admission no. " + esc(c.admission_no) + (c.campus ? " · " + esc(c.campus) : "") + "</span>" +
          (c.status !== "ACTIVE" ? '<span class="dash-chip warn">' + esc(c.status_label) + "</span>" : "") + attLine(c.attendance) + (c.diary_today ? '<span class="hm-fee">Diary today: <b>' + c.diary_today + (c.diary_today === 1 ? " entry" : " entries") + '</b> · <a href="/diary">Read it</a></span>' : "") + feeLine(c.fees) + resLine(c) + "</div></div>";
      }).join("") || '<p class="empty-state">No children are linked to your sign-in yet. Ask the school office.</p>';
      $("hm-kids").hidden = false; shown += 1;
    }
    if (d.activity && d.activity.length) {
      $("hm-act-list").innerHTML = d.activity.map(function (x) {
        return "<li><span>" + esc(x.summary) + "<small>" + esc(x.who) + '</small></span><span class="hm-act-when">' + esc(when(x.at)) + "</span></li>";
      }).join("");
      $("hm-act").hidden = false; shown += 1;
    }
    $("hm-none").hidden = shown > 0 || !$("hm-setup").hidden;
  }

  (async function () {
    const r = await S.api("/api/v1/home");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load your home page.")); return; }
    draw(r.body);
  })();
})();
