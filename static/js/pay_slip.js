(function () {
  "use strict";
  // One pay slip, or every slip of a month, to print (A5 each).
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const SLIP = $("pq").getAttribute("data-slip"), RUN = $("pq").getAttribute("data-run");
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function monthName(m) { const p = m.split("-"); return MONTHS[Number(p[1]) - 1] + " " + p[0]; }
  function line(label, n, cls) { return '<tr class="' + (cls || "") + '"><td>' + esc(label) + '</td><td class="num">' + rs(n) + "</td></tr>"; }
  function paper(s, month, state, school) {
    const earn = line("Basic salary", s.basic) + (s.allowances || []).map(function (a) { return line(a.name, a.amount); }).join("") + line("Gross", s.gross, "pq-sum");
    const cut = (s.joining_cut ? line("Not here the whole month (" + s.days_employed + " of " + s.days_in_month + " days)", s.joining_cut) : "") +
      (s.absence_cut ? line("Unpaid days: " + s.cut_days + " (" + [s.absent ? s.absent + " absent" : "", s.unpaid_leave ? s.unpaid_leave + " leave beyond quota" : "", s.late >= 3 ? s.late + " late" : ""].filter(Boolean).join(", ") + ")", s.absence_cut) : "") +
      (s.tax ? line("Income tax", s.tax) : "") + (s.fund ? line(s.fund_name || "Fund", s.fund) : "") + (s.advance_cut ? line("Advance recovered", s.advance_cut) : "") +
      (s.others || []).map(function (o) { return line(o.name, o.amount); }).join("") + line("Total deductions", s.deductions, "pq-sum");
    return '<article class="pq-paper">' + (state === "DRAFT" ? '<p class="rc-void">DRAFT: not final yet</p>' : "") +
      '<header class="cp-head">' + (school.logo ? '<img src="/school-logo" alt="">' : "") + "<div><h2>" + esc(school.name || "") + "</h2><p>" + esc([school.address, school.phone].filter(Boolean).join(" · ")) + "</p></div>" +
      '<span class="rc-label">Pay slip</span></header><h3>' + esc(monthName(month)) + "</h3>" +
      '<dl class="cp-meta"><div class="wide"><dt>Name</dt><dd><b>' + esc(s.name) + "</b> (" + esc(s.code) + ")" + (s.designation ? ", " + esc(s.designation) : "") + "</dd></div>" +
      "<div><dt>Attendance</dt><dd>" + s.absent + " absent · " + s.late + " late · " + s.leave + " leave</dd></div><div><dt>Paid by</dt><dd>" + esc(s.pay_by_label) + (s.bank_account ? " · " + esc(s.bank_account) : "") + "</dd></div></dl>" +
      '<div class="pq-cols"><table class="pq-t"><thead><tr><th>Earnings</th><th class="num">Rs</th></tr></thead><tbody>' + earn + '</tbody></table><table class="pq-t"><thead><tr><th>Deductions</th><th class="num">Rs</th></tr></thead><tbody>' + cut + "</tbody></table></div>" +
      '<p class="pq-net">Net pay <b>' + rs(s.net) + "</b></p>" + (s.note ? '<p class="hint">' + esc(s.note) + "</p>" : "") +
      '<footer class="pq-foot"><span>' + (s.paid_on ? "Paid on " + esc(S.dates.dmy(s.paid_on)) : "Received by: ____________________") + "</span><span>Accounts: ____________________</span></footer></article>";
  }
  (async function () {
    const info = await S.api("/api/v1/school");
    const school = info.ok ? info.body : {};
    let items, month, state;
    if (SLIP) {
      const r = await S.api("/api/v1/payroll/slips/" + SLIP);
      if (!r.ok) { S.showError(S.message(r.body, "Could not load.")); return; }
      items = [r.body]; month = r.body.month; state = r.body.state;
      try { const ref = new URL(document.referrer); if (ref.origin === location.origin) $("pq-back").href = ref.pathname; else $("pq-back").href = "/my-pay"; } catch (e) { $("pq-back").href = "/my-pay"; }
    } else {
      const r = await S.api("/api/v1/payroll/runs/" + RUN + "/slips");
      if (!r.ok) { S.showError(S.message(r.body, "Could not load.")); return; }
      items = r.body.items; month = r.body.month; state = r.body.state;
      $("pq-back").href = "/payroll/" + RUN;
    }
    $("pq-pages").innerHTML = items.map(function (s) { return paper(s, month, state, school); }).join("") || '<p class="empty-state card">No slips.</p>';
  })();
  $("pq-print").addEventListener("click", function () { window.print(); });
})();
