(function () {
  "use strict";
  // Students with a challan past its due date: what they owe and the fine today; a call or a payment from each row.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let data = null, pays = false;
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function kpi(tone, label, value, sub) {
    return '<div class="kpi" data-tone="' + tone + '"><span class="kpi-label">' + esc(label) + '</span><strong class="kpi-value">' + esc(value) + '</strong><span class="kpi-sub">' + esc(sub) + "</span></div>";
  }
  function draw() {
    const q = $("df-q").value.trim().toLowerCase(), k = $("df-class").value;
    const items = data.items.filter(function (x) {
      return (!k || x["class"].split(" - ")[0] === k) && (!q || (x.student + " " + x.admission_no + " " + x.father).toLowerCase().indexOf(q) >= 0);
    });
    const owed = items.reduce(function (a, x) { return a + x.owed; }, 0), fines = items.reduce(function (a, x) { return a + x.fine_due; }, 0);
    $("df-kpis").innerHTML = kpi("red", "Students", items.length, "past the due date") + kpi("orange", "They owe", rs(owed), "fees and arrears") + kpi("purple", "Late fines today", rs(fines), "if they pay today");
    $("df-rows").innerHTML = items.map(function (x) {
      return '<tr data-href="/students/' + x.student_id + '#fees"><td class="sd-who"><div><span class="sd-name"><strong><a href="/students/' + x.student_id + '#fees">' + esc(x.student) + "</a></strong><small>" + esc(x.admission_no) + "</small></span></div></td>" +
        '<td class="sd-prog"><div><strong>' + esc(x["class"]) + "</strong><small>" + esc(x.challan) + "</small></div></td>" +
        '<td class="sd-contact">' + esc(x.father) + '<br><a href="tel:' + esc(x.mobile) + '">' + esc(S.phone(x.mobile)) + "</a></td>" +
        '<td class="sd-session">' + esc(x.challan) + "<small class=\"ch-arr\">" + esc(x.month_name) + " · due " + esc(S.dates.dmy(x.due_on)) + "</small></td>" +
        '<td class="num">' + x.days_late + (x.days_late === 1 ? " day" : " days") + "</td>" +
        '<td class="num"><b>' + rs(x.owed) + "</b>" + (x.fine_due ? '<small class="ch-arr">+ fine ' + rs(x.fine_due) + "</small>" : "") + "</td>" +
        '<td class="sd-act">' + (pays ? '<a class="sd-view" href="/fees/pay?challan=' + x.challan_id + '">Take payment</a>' : "") + "</td></tr>";
    }).join("");
    $("df-empty").hidden = items.length > 0;
    shownIds = items.map(function (x) { return x.student_id; });
    $("df-remind").hidden = !pays || !items.length;
  }
  $("df-rows").addEventListener("click", function (e) { if (e.target.closest("a")) return; const tr = e.target.closest("tr[data-href]"); if (tr) location.href = tr.getAttribute("data-href"); });
  $("df-q").addEventListener("input", draw);
  $("df-class").addEventListener("change", draw);
  $("df-print").addEventListener("click", function () { window.print(); });
  let shownIds = [];
  $("df-remind").addEventListener("click", async function () {
    if (!shownIds.length || !window.confirm("Send a fee reminder to the families of the " + shownIds.length + " students shown? They get it in the portal and on their phone.")) return;
    const r = await S.api("/api/v1/messages/fee-reminders", { method: "POST", json: { student_ids: shownIds } });
    S.toast(r.ok ? "Reminders sent to " + r.body.families + (r.body.families === 1 ? " family." : " families.") : S.message(r.body, "Not sent."));
  });
  (async function start() {
    const [r, me] = await Promise.all([S.api("/api/v1/fees/defaulters"), S.api("/api/v1/home")]);
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    data = r.body;
    pays = me.ok && (me.body.roles.indexOf("ADMIN") >= 0 || me.body.roles.indexOf("ACCOUNTS") >= 0);
    $("df-class").insertAdjacentHTML("beforeend", data.classes.map(function (c) { return "<option>" + esc(c) + "</option>"; }).join(""));
    draw();
  })();
})();
