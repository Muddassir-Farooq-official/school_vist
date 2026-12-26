(function () {
  "use strict";
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  (async function () {
    const r = await S.api("/api/v1/payroll-mine");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    $("mp-none").hidden = r.body.items.length > 0;
    $("mp-rows").innerHTML = r.body.items.map(function (x) {
      const p = x.month.split("-");
      return '<tr><td class="st-title"><a href="/pay-slip/' + x.id + '"><b>' + MONTHS[Number(p[1]) - 1] + " " + p[0] + '</b></a></td><td class="num">' + rs(x.gross) + '</td><td class="num"><b>' + rs(x.net) + "</b></td><td>" +
        (x.paid_on ? '<span class="status-pill active">' + S.dates.dmy(x.paid_on) + "</span>" : '<span class="status-pill pending">Not yet</span>') + "</td></tr>";
    }).join("");
  })();
})();
