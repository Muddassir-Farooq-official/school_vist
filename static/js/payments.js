(function () {
  "use strict";
  // The cash book: payments between two days, with totals by cash and bank.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function kpi(tone, label, value, sub) {
    return '<div class="kpi" data-tone="' + tone + '"><span class="kpi-label">' + esc(label) + '</span><strong class="kpi-value">' + esc(value) + '</strong><span class="kpi-sub">' + esc(sub) + "</span></div>";
  }
  async function load() {
    const p = new URLSearchParams({ start: $("pm-from").value, end: $("pm-to").value, method: $("pm-method").value });
    const r = await S.api("/api/v1/fees/payments?" + p.toString());
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    $("pm-kpis").innerHTML = kpi("green", "Received", rs(b.total), b.count + (b.count === 1 ? " payment" : " payments")) +
      kpi("blue", "Cash at school", rs(b.by_method.CASH), "") + kpi("purple", "At the bank", rs(b.by_method.BANK), "") + kpi("orange", "Late fines", rs(b.fines), "inside the total") +
      (b.refunded ? kpi("red", "Refunds paid out", rs(b.refunded), rs(b.refunded_cash) + " in cash · net cash " + rs(b.by_method.CASH - b.refunded_cash)) : "");
    $("pm-rows").innerHTML = b.items.map(function (x) {
      return "<tr" + (x.cancelled ? ' class="pm-void"' : "") + '><td class="sd-prog"><div><strong><a href="/fees/receipts/' + x.id + '">' + esc(x.receipt_no) + "</a></strong><small>" + esc(S.dates.dmy(x.paid_on)) + (x.cancelled ? " · cancelled" : "") + "</small></div></td>" +
        '<td class="sd-who"><div><span class="sd-name"><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no + " · " + x["class"]) + "</small></span></div></td>" +
        '<td class="sd-session">' + esc(x.challan) + "</td><td>" + esc(x.method_label) + (x.reference ? "<small class=\"ch-arr\">" + esc(x.reference) + "</small>" : "") + "</td>" +
        '<td class="num">' + rs(x.amount) + '</td><td class="num">' + (x.fine ? rs(x.fine) : "-") + '</td><td class="num"><b>' + rs(x.total) + "</b></td></tr>";
    }).join("");
    $("pm-empty").hidden = b.items.length > 0;
    $("pm-refunds-box").hidden = !b.refunds.length;
    $("pm-refunds").innerHTML = b.refunds.map(function (x) {
      return '<tr><td>' + esc(S.dates.dmy(x.paid_on)) + '</td><td class="sd-who"><div><span class="sd-name"><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no) + "</small></span></div></td><td>" + esc(x.how) + "</td><td>" + esc(x.reason) + '</td><td class="num"><b>−' + rs(x.amount) + "</b></td></tr>";
    }).join("");
  }
  function range(kind) {
    const t = new Date(), pad = function (n) { return (n < 10 ? "0" : "") + n; };
    const iso = function (d) { return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()); };
    $("pm-to").value = iso(t);
    $("pm-from").value = kind === "month" ? iso(new Date(t.getFullYear(), t.getMonth(), 1)) : iso(t);
    load();
  }
  document.querySelectorAll("[data-range]").forEach(function (b) { b.addEventListener("click", function () { range(b.getAttribute("data-range")); }); });
  ["pm-from", "pm-to", "pm-method"].forEach(function (id) { $(id).addEventListener("change", function () { if (S.dates.ok($("pm-from")) && S.dates.ok($("pm-to"))) load(); }); });
  $("pm-print").addEventListener("click", function () { window.print(); });
  range(new URLSearchParams(location.search).get("month") ? "month" : "today");
})();
