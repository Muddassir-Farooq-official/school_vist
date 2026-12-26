(function () {
  "use strict";
  // One fee receipt, two copies on half an A4 each (school and parent). A school admin can cancel a payment entered by mistake.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ID = $("rc").getAttribute("data-payment");
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }

  function copy(p, label) {
    return '<section class="rc-copy">' +
      '<header class="cp-head">' + (p.school.has_logo ? '<img src="/school-logo" alt="">' : "") + "<div><h2>" + esc(p.school.name) + "</h2><p>" +
        esc([p.school.address, p.school.phone].filter(Boolean).join(" · ")) + "</p></div><span class=\"rc-label\">" + esc(label) + "</span></header>" +
      (p.cancelled ? '<p class="rc-void">CANCELLED: ' + esc(p.cancel_reason) + "</p>" : "") +
      "<h3>Fee receipt " + esc(p.receipt_no) + "</h3>" +
      '<dl class="cp-meta">' +
        '<div class="wide"><dt>Received from</dt><dd><b>' + esc(p.student) + "</b> (" + esc(p.admission_no) + "), " + esc(p["class"]) + "</dd></div>" +
        "<div><dt>Challan</dt><dd>" + esc(p.challan) + " · " + esc(p.month_name) + "</dd></div>" +
        "<div><dt>Paid on</dt><dd>" + esc(S.dates.dmy(p.paid_on)) + "</dd></div>" +
        "<div><dt>Paid</dt><dd>" + esc(p.method_label) + (p.reference ? " · " + esc(p.reference) : "") + "</dd></div>" +
        "<div><dt>Taken by</dt><dd>" + esc(p.received_by) + "</dd></div>" +
      "</dl>" +
      '<table class="cp-lines"><tbody><tr><td>Fees</td><td class="num">' + rs(p.amount) + "</td></tr>" +
        (p.fine || p.fine_due ? '<tr><td>Late fine' + (p.fine < p.fine_due ? " (Rs " + (p.fine_due - p.fine) + " let off)" : "") + '</td><td class="num">' + rs(p.fine) + "</td></tr>" : "") +
      '</tbody><tfoot><tr><th>Received</th><th class="num">' + rs(p.total) + "</th></tr></tfoot></table>" +
      '<p class="cp-note">' + (p.left ? "Still to pay on this challan: <b>" + rs(p.left) + "</b>" : "This challan: " + esc(p.challan_status)) + "</p>" +
      '<footer class="cp-sign"><span>Cashier</span><span>Stamp</span></footer></section>';
  }
  async function load() {
    const r = await S.api("/api/v1/fees/payments/" + ID);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the receipt.")); return; }
    const p = r.body;
    $("rc-paper").innerHTML = copy(p, "School's copy") + copy(p, "Parent's copy");
    $("rc-paper").hidden = false;
    const me = await S.api("/api/v1/home");
    const roles = me.ok ? me.body.roles : [];
    $("rc-cancel").hidden = p.cancelled || roles.indexOf("ADMIN") === -1;
    $("rc-back").hidden = roles.indexOf("ADMIN") === -1 && roles.indexOf("ACCOUNTS") === -1;
  }
  $("rc-print").addEventListener("click", function () { window.print(); });
  $("rc-cancel").addEventListener("click", function () { $("rc-cancel-box").hidden = false; $("rc-why").focus(); });
  $("rc-cancel-no").addEventListener("click", function () { $("rc-cancel-box").hidden = true; });
  $("rc-cancel-go").addEventListener("click", async function () {
    const why = $("rc-why").value.trim();
    if (why.length < 3) { S.form.error($("rc-why"), "Write why."); return; }
    const r = await S.api("/api/v1/fees/payments/" + ID + "/cancel", { method: "POST", json: { reason: why } });
    if (!r.ok) { S.form.error($("rc-why"), S.message(r.body, "Not cancelled.")); return; }
    $("rc-cancel-box").hidden = true; S.toast("Cancelled. The challan can be paid again."); load();
  });
  load();
})();
