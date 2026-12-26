(function () {
  "use strict";
  // Prints the challans chosen on the challans page (kept in sessionStorage): each one A4 landscape, three copies side by side.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const COPIES = ["Bank's copy", "School's copy", "Parent's copy"];

  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  // rupees in words, the Pakistani way (thousand, lakh, crore): 15250 -> "Fifteen thousand two hundred fifty"
  const ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
    "sixteen", "seventeen", "eighteen", "nineteen"];
  const TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];
  function small(n) {
    const h = Math.floor(n / 100), r = n % 100;
    const rest = r < 20 ? ONES[r] : TENS[Math.floor(r / 10)] + (r % 10 ? " " + ONES[r % 10] : "");
    return (h ? ONES[h] + " hundred" + (r ? " " : "") : "") + rest;
  }
  function words(n) {
    n = Math.floor(n);
    if (n === 0) return "Zero";
    const parts = [], crore = Math.floor(n / 10000000), lakh = Math.floor(n / 100000) % 100, th = Math.floor(n / 1000) % 100, rest = n % 1000;
    if (crore) parts.push(small(crore) + " crore");
    if (lakh) parts.push(small(lakh) + " lakh");
    if (th) parts.push(small(th) + " thousand");
    if (rest) parts.push(small(rest));
    const s = parts.join(" ");
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  function copy(c, label) {
    const lines = c.lines.map(function (l) { return "<tr><td>" + esc(l.name) + '</td><td class="num">' + (l.amount < 0 ? "−" + rs(-l.amount) : rs(l.amount)) + "</td></tr>"; }).join("");
    const bank = c.bank.bank_name ? "<p class=\"cp-bank\"><b>" + esc(c.bank.bank_name) + "</b>" + (c.bank.bank_branch ? ", " + esc(c.bank.bank_branch) : "") +
      (c.bank.account_title ? "<br>Account: " + esc(c.bank.account_title) : "") + (c.bank.account_no ? "<br>No. <b>" + esc(c.bank.account_no) + "</b>" : "") + "</p>" : "";
    return '<section class="cp-copy">' +
      '<header class="cp-head">' + (c.school.has_logo ? '<img src="/school-logo" alt="">' : "") +
        "<div><h2>" + esc(c.school.name) + "</h2><p>" + esc([c.school.address, c.school.phone].filter(Boolean).join(" · ")) + "</p></div></header>" +
      '<p class="cp-label">' + esc(label) + (c.kind === "ADMISSION" ? " · Admission challan" : " · Fee challan") + (c.prints > 1 ? " · Duplicate" : "") + "</p>" +
      bank +
      '<dl class="cp-meta">' +
        "<div><dt>Challan no.</dt><dd><b>" + esc(c.number) + "</b></dd></div>" +
        "<div><dt>Month</dt><dd>" + esc(c.month_name) + "</dd></div>" +
        "<div><dt>Issued</dt><dd>" + esc(S.dates.dmy(c.issued_on)) + "</dd></div>" +
        "<div><dt>Due by</dt><dd><b>" + esc(S.dates.dmy(c.due_on)) + "</b></dd></div>" +
        '<div class="wide"><dt>Student</dt><dd><b>' + esc(c.student) + "</b></dd></div>" +
        '<div class="wide"><dt>Father</dt><dd>' + esc(c.father_name) + "</dd></div>" +
        "<div><dt>Adm. no.</dt><dd>" + esc(c.admission_no) + "</dd></div>" +
        "<div><dt>Class</dt><dd>" + esc(c.class) + "</dd></div>" +
      "</dl>" +
      '<table class="cp-lines"><tbody>' + lines + '</tbody><tfoot><tr><th>Payable by the due date</th><th class="num">' + rs(c.total) + "</th></tr></tfoot></table>" +
      '<p class="cp-words">' + esc(words(c.total)) + " rupees only</p>" +
      (c.late_text ? '<p class="cp-late">' + esc(c.late_text) + "</p>" : "") +
      (c.note ? '<p class="cp-note">' + esc(c.note) + "</p>" : "") +
      '<footer class="cp-sign"><span>Cashier</span><span>Stamp</span></footer></section>';
  }

  (async function start() {
    let ids = [];
    try { ids = JSON.parse(sessionStorage.getItem("challan_print_ids") || "[]"); } catch (e) { ids = []; }
    if (!ids.length) { $("cp-note").textContent = "Nothing chosen to print. Go back and choose the challans."; $("cp-print").disabled = true; return; }
    let mine = false;
    try { mine = sessionStorage.getItem("challan_print_mine") === "1"; } catch (e) { mine = false; }
    const r = await S.api(mine ? "/api/v1/fees/my/print" : "/api/v1/fees/challans/print", { method: "POST", json: { ids: ids } });
    if (!r.ok) { $("cp-note").textContent = S.message(r.body, "Could not load the challans."); return; }
    $("cp-pages").innerHTML = r.body.items.map(function (c) {
      return '<article class="cp-page">' + COPIES.map(function (l) { return copy(c, l); }).join("") + "</article>";
    }).join("");
    $("cp-note").textContent = r.body.items.length + (r.body.items.length === 1 ? " challan" : " challans") + ", one page each. Print on A4, landscape.";
  })();
  $("cp-print").addEventListener("click", function () { window.print(); });
})();
