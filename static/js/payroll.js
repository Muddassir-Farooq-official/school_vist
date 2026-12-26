(function () {
  "use strict";
  // Payroll: the months' pay sheets, and one month's sheet (work out again, typed deductions, final, paid, print).
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const RUN = $("py").getAttribute("data-run");
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function monthName(m) { const p = m.split("-"); return MONTHS[Number(p[1]) - 1] + " " + p[0]; }
  function today() { const d = new Date(); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }

  // ---------------------------------------------------------------- the list
  async function list() {
    const r = await S.api("/api/v1/payroll/runs");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    $("py-none").hidden = b.items.length > 0;
    $("py-make").hidden = !b.next_month || b.draft_open;
    if (b.next_month) $("py-make-label").textContent = "Make the pay sheet for " + monthName(b.next_month);
    $("py-make").setAttribute("data-month", b.next_month || "");
    $("py-runs").innerHTML = b.items.map(function (x) {
      return '<tr data-href="/payroll/' + x.id + '" tabindex="0"><td class="st-title"><a href="/payroll/' + x.id + '"><b>' + esc(monthName(x.month)) + "</b></a></td>" +
        '<td class="num">' + x.slips + '</td><td class="num">' + rs(x.gross) + '</td><td class="num"><b>' + rs(x.net) + "</b></td><td>" + x.paid + " of " + x.slips + "</td>" +
        '<td><span class="status-pill ' + (x.state === "FINAL" ? (x.paid === x.slips ? "active" : "pending") : "") + '">' + (x.state === "FINAL" ? (x.paid === x.slips ? "Paid" : "Final") : "Draft") + "</span></td></tr>";
    }).join("");
  }
  function wireList() {
    $("py-make").addEventListener("click", async function () {
      const m = $("py-make").getAttribute("data-month");
      const r = await S.api("/api/v1/payroll/runs", { method: "POST", json: { month: m } });
      if (!r.ok) { S.showError(S.message(r.body, "Not made.")); return; }
      location.href = "/payroll/" + r.body.id;
    });
    $("py-runs").addEventListener("click", function (e) { const tr = e.target.closest("tr[data-href]"); if (tr && !e.target.closest("a")) location.href = tr.getAttribute("data-href"); });
    list();
  }

  // ---------------------------------------------------------------- one month
  let sheet = null, editing = null;
  function kpi(tone, label, value, sub) { return '<div class="kpi" data-tone="' + tone + '"><span class="kpi-label">' + esc(label) + '</span><strong class="kpi-value">' + esc(value) + '</strong><span class="kpi-sub">' + esc(sub) + "</span></div>"; }
  async function one() {
    const r = await S.api("/api/v1/payroll/runs/" + RUN);
    if (!r.ok) { S.showError(S.message(r.body, "Could not load.")); return; }
    sheet = r.body;
    const draft = sheet.state === "DRAFT", t = sheet.totals;
    $("ps-title").textContent = "Pay sheet · " + monthName(sheet.month);
    $("ps-sub").textContent = draft ? "Draft: worked out from today's salaries and attendance. Check it, add any other deductions, then make it final." :
      "Final" + (sheet.final_at ? " since " + S.dates.dmy(sheet.final_at.slice(0, 10)) : "") + ". Staff can see their slips. " + sheet.paid + " of " + sheet.slips + " paid.";
    $("ps-actions").innerHTML = (draft ? '<button type="button" class="secondary-btn" data-act="again">Work it out again</button><button type="button" class="role-btn" data-act="final">Make it final</button><button type="button" class="btn danger" data-act="remove">Remove the draft</button>'
      : (sheet.can_reopen ? '<button type="button" class="btn" data-act="reopen">Open it again</button>' : "")) +
      '<a class="secondary-btn" href="/pay-slips/' + sheet.id + '">' + "Print the slips</a>";
    $("ps-missing").hidden = !sheet.no_salary.length;
    $("ps-missing").textContent = sheet.no_salary.length ? "No salary set, so no slip: " + sheet.no_salary.join(", ") + ". Set it in Salaries, then work the sheet out again." : "";
    $("ps-kpis").innerHTML = kpi("blue", "Gross", rs(t.gross), sheet.slips + " people") + kpi("red", "Cut for days", rs(t.absence_cut + t.joining_cut), "absent, unpaid leave, lates, joining") +
      kpi("orange", "Tax, fund, advances", rs(t.tax + t.fund + t.advance_cut), "advances " + rs(t.advance_cut)) + kpi("green", "Net to pay", rs(t.net), sheet.paid + " paid");
    $("ps-table").innerHTML = '<thead><tr><th>Name</th><th class="num">Gross</th><th class="num">Days cut</th><th class="num">Cut</th><th class="num">Tax + fund</th><th class="num">Advance</th><th class="num">Other</th><th class="num">Net</th><th>Paid</th><th></th></tr></thead><tbody>' +
      sheet.items.map(function (s) {
        const other = (s.others || []).reduce(function (a, o) { return a + o.amount; }, 0);
        return '<tr><th scope="row"><a href="/pay-slip/' + s.id + '">' + esc(s.name) + "</a><small>" + esc(s.code + (s.designation ? " · " + s.designation : "")) + "</small></th>" +
          '<td class="num">' + rs(s.gross) + '</td><td class="num" title="' + esc(s.absent + " absent, " + s.unpaid_leave + " unpaid leave, " + s.late + " late") + '">' + s.cut_days +
          (s.days_employed < s.days_in_month ? "<small>" + s.days_employed + " days here</small>" : "") + '</td><td class="num">' + rs(s.absence_cut + s.joining_cut) + '</td><td class="num">' + rs(s.tax + s.fund) +
          '</td><td class="num">' + rs(s.advance_cut) + '</td><td class="num">' + rs(other) + '</td><td class="num"><b>' + rs(s.net) + "</b><small>" + esc(s.pay_by_label) + "</small></td>" +
          "<td>" + (s.paid_on ? '<span class="status-pill active">' + esc(S.dates.dmy(s.paid_on)) + "</span>" : draft ? '<span class="sd-dim">-</span>' : '<span class="status-pill pending">Not yet</span>') + "</td>" +
          '<td class="st-actions">' + (draft ? '<button type="button" class="btn small" data-edit="' + s.id + '">Deductions</button>' :
            s.paid_on ? '<button type="button" class="link-btn" data-unpay="' + s.id + '">Undo</button>' : '<button type="button" class="role-btn small-btn" data-pay="' + s.id + '">Paid</button>') + "</td></tr>";
      }).join("") + '</tbody><tfoot><tr><th scope="row">Total</th><td class="num">' + rs(t.gross) + '</td><td></td><td class="num">' + rs(t.absence_cut + t.joining_cut) + '</td><td class="num">' + rs(t.tax + t.fund) +
      '</td><td class="num">' + rs(t.advance_cut) + '</td><td></td><td class="num"><b>' + rs(t.net) + "</b></td><td></td><td></td></tr></tfoot>";
  }
  function otherRow(o) {
    return '<div class="grid2 pe-row"><div><label>What</label><input data-k="name" maxlength="60" value="' + esc(o.name || "") + '" placeholder="e.g. Mobile bill"></div>' +
      '<div><label>Amount (Rs)</label><div class="row"><input data-k="amount" type="number" min="1" value="' + (o.amount || "") + '"><button type="button" class="btn small danger" data-drop>Remove</button></div></div></div>';
  }
  function wireOne() {
    $("ps-actions").addEventListener("click", async function (e) {
      const b = e.target.closest("[data-act]"); if (!b) return;
      const act = b.getAttribute("data-act");
      if (act === "final" && !window.confirm("Make " + monthName(sheet.month) + " final? The slips are locked, advances count as recovered, and staff can see their slips.")) return;
      if (act === "remove" && !window.confirm("Remove this draft pay sheet?")) return;
      b.disabled = true;
      const r = await S.api("/api/v1/payroll/runs/" + RUN + (act === "remove" ? "" : "/" + act), { method: act === "remove" ? "DELETE" : "POST" });
      b.disabled = false;
      if (!r.ok) { S.showError(S.message(r.body, "Not done.")); return; }
      if (act === "remove") { location.href = "/payroll"; return; }
      S.toast(act === "again" ? "Worked out again." : act === "final" ? "Final." : "Opened again."); one();
    });
    $("ps-table").addEventListener("click", async function (e) {
      const ed = e.target.closest("[data-edit]"), pay = e.target.closest("[data-pay]"), un = e.target.closest("[data-unpay]");
      if (ed) {
        editing = sheet.items.find(function (s) { return s.id === ed.getAttribute("data-edit"); });
        $("pe-title").textContent = editing.name + " · " + monthName(sheet.month);
        $("pe-rows").innerHTML = (editing.others || []).map(otherRow).join("");
        $("pe-note").value = editing.note || "";
        $("ps-edit").hidden = false; $("ps-edit").scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      if (pay || un) {
        const id = (pay || un).getAttribute(pay ? "data-pay" : "data-unpay");
        const r = await S.api("/api/v1/payroll/slips/" + id + "/paid", { method: "POST", json: { paid_on: pay ? today() : null } });
        if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
        one();
      }
    });
    $("pe-add").addEventListener("click", function () { $("pe-rows").insertAdjacentHTML("beforeend", otherRow({})); });
    $("pe-rows").addEventListener("click", function (e) { if (e.target.closest("[data-drop]")) e.target.closest(".pe-row").remove(); });
    $("pe-cancel").addEventListener("click", function () { $("ps-edit").hidden = true; });
    $("pe-save").addEventListener("click", async function () {
      const others = Array.prototype.map.call($("pe-rows").querySelectorAll(".pe-row"), function (row) {
        return { name: row.querySelector('[data-k="name"]').value.trim(), amount: Number(row.querySelector('[data-k="amount"]').value || 0) };
      }).filter(function (o) { return o.name || o.amount; });
      const r = await S.api("/api/v1/payroll/slips/" + editing.id, { method: "PUT", json: { others: others, note: $("pe-note").value.trim() } });
      if (!r.ok) { S.showError(S.message(r.body, "Not saved.")); return; }
      $("ps-edit").hidden = true; S.toast("Saved: net " + rs(r.body.net) + "."); one();
    });
    one();
  }
  if (RUN) wireOne(); else wireList();
})();
