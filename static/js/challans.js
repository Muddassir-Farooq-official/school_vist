(function () {
  "use strict";
  // The challans page: make a month's challans, list them with what is asked and paid, choose some and print them.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/fees/challans";
  const CHIP = { OPEN: "pending", PART: "suspended", PAID: "paid", CARRIED: "cancelled", CANCELLED: "dropped" };
  const SIZE = 100;
  let opts = null, page = 1, timer = null, shown = [];
  const chosen = new Set();

  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function fill(sel, items, first) {
    sel.innerHTML = (first ? '<option value="">' + esc(first) + "</option>" : "") + items.map(function (i) { return '<option value="' + esc(i.id) + '">' + esc(i.name) + "</option>"; }).join("");
  }
  function printIds(ids) {
    try { sessionStorage.setItem("challan_print_ids", JSON.stringify(ids)); sessionStorage.removeItem("challan_print_mine"); } catch (e) { S.toast("This browser cannot keep the list to print."); return; }
    location.href = "/fees/challans/print";
  }

  async function load() {
    const p = new URLSearchParams({ month: $("ch-month").value, status: $("ch-status").value, q: $("ch-q").value.trim(), page: String(page), size: String(SIZE) });
    const r = await S.api(API + "?" + p.toString());
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the challans.")); return; }
    const b = r.body;
    shown = b.items;
    $("ch-sums").innerHTML = b.total ? "<span><b>" + b.total + "</b> " + (b.total === 1 ? "challan" : "challans") + "</span><span>Asked <b>" + rs(b.asked) + "</b></span><span>Received <b>" + rs(b.received) + "</b></span>" +
      (b.asked > b.received ? "<span>Still to come <b>" + rs(b.asked - b.received) + "</b></span>" : "") : "";
    $("ch-rows").innerHTML = b.items.map(function (c) {
      return "<tr>" +
        '<td class="ch-tick"><input type="checkbox" data-id="' + c.id + '"' + (chosen.has(c.id) ? " checked" : "") + ' aria-label="Choose ' + esc(c.number) + '"' + (c.status === "CANCELLED" ? " disabled" : "") + "></td>" +
        '<td class="sd-who"><div><span class="sd-name"><strong><a href="/students/' + c.student_id + '#fees">' + esc(c.student) + "</a></strong><small>" + esc(c.admission_no + " · " + c.class) + "</small></span></div></td>" +
        '<td class="sd-prog"><div><strong>' + esc(c.number) + "</strong><small>" + (c.kind === "ADMISSION" ? "Admission · " : "") + "Due " + esc(S.dates.dmy(c.due_on)) + "</small></div></td>" +
        '<td class="sd-session">' + esc(c.month_name) + "</td>" +
        '<td class="num">' + rs(c.total) + (c.arrears ? '<small class="ch-arr">incl. arrears ' + rs(c.arrears) + "</small>" : "") + "</td>" +
        '<td class="num">' + (c.paid ? rs(c.paid) : "-") + "</td>" +
        '<td class="sd-status"><span class="status-pill ' + (CHIP[c.status] || "") + '">' + esc(c.status_label) + "</span></td>" +
        '<td class="sd-act">' + (c.status === "CANCELLED" || !opts.can_make ? "" : '<button type="button" class="sd-view" data-print="' + c.id + '">Print</button>' +
          (c.status === "OPEN" || c.status === "PART" ? ' <a class="sd-view" href="/fees/pay?challan=' + c.id + '">Pay</a>' : "")) + "</td></tr>";
    }).join("");
    $("ch-empty").hidden = b.total > 0;
    $("ch-empty-text").textContent = opts.can_make ? "Make this month's challans above." : "None have been made for this month yet.";
    $("ch-print-all").hidden = !b.total || !opts.can_make;
    const pages = Math.max(1, Math.ceil(b.total / SIZE));
    $("ch-pager").hidden = pages <= 1; $("ch-page").textContent = "Page " + page + " of " + pages;
    $("ch-prev").disabled = page <= 1; $("ch-next").disabled = page >= pages;
    $("ch-all").checked = false;
    selbar();
  }
  function selbar() {
    $("ch-selbar").hidden = !chosen.size || !opts.can_make;
    $("ch-selcount").textContent = chosen.size + (chosen.size === 1 ? " challan chosen" : " challans chosen");
  }
  function again() { page = 1; load(); }

  $("ch-rows").addEventListener("change", function (e) {
    const t = e.target.closest("input[data-id]"); if (!t) return;
    if (t.checked) chosen.add(t.getAttribute("data-id")); else chosen.delete(t.getAttribute("data-id"));
    selbar();
  });
  $("ch-all").addEventListener("change", function () {
    shown.forEach(function (c) { if (c.status !== "CANCELLED") { if ($("ch-all").checked) chosen.add(c.id); else chosen.delete(c.id); } });
    $("ch-rows").querySelectorAll("input[data-id]:not(:disabled)").forEach(function (i) { i.checked = $("ch-all").checked; });
    selbar();
  });
  $("ch-rows").addEventListener("click", function (e) { const b = e.target.closest("[data-print]"); if (b) printIds([b.getAttribute("data-print")]); });
  $("ch-print-sel").addEventListener("click", function () { printIds(Array.from(chosen)); });
  $("ch-print-all").addEventListener("click", function () {
    const ids = shown.filter(function (c) { return c.status !== "CANCELLED"; }).map(function (c) { return c.id; });
    if (ids.length) printIds(ids);
  });
  $("ch-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(again, 300); });
  $("ch-month").addEventListener("change", function () { chosen.clear(); again(); });
  $("ch-status").addEventListener("change", again);
  $("ch-prev").addEventListener("click", function () { page -= 1; load(); });
  $("ch-next").addEventListener("click", function () { page += 1; load(); });

  $("mk-go").addEventListener("click", async function () {
    const m = $("mk-month").selectedOptions[0];
    const where = [$("mk-campus").value ? $("mk-campus").selectedOptions[0].textContent : "", $("mk-class").value ? $("mk-class").selectedOptions[0].textContent : ""].filter(Boolean).join(", ");
    if (!window.confirm("Make the challans for " + m.textContent + (where ? " (" + where + ")" : " for every student") + "?")) return;
    $("mk-go").disabled = true; $("mk-go").setAttribute("aria-busy", "true");
    const r = await S.api(API + "/make", { method: "POST", json: { month: $("mk-month").value, campus_id: $("mk-campus").value || null, class_id: $("mk-class").value || null } });
    $("mk-go").disabled = false; $("mk-go").removeAttribute("aria-busy");
    if (!r.ok) { S.toast(S.message(r.body, "Not made.")); return; }
    const b = r.body;
    $("mk-result").hidden = false;
    $("mk-result").innerHTML = "<b>" + b.made + (b.made === 1 ? " challan" : " challans") + " made for " + esc(m.textContent) + ".</b>" +
      (b.already ? " " + b.already + " already had one." : "") +
      (b.nothing_count ? " " + b.nothing_count + " had nothing to charge (no fees set for their class): " + esc(b.nothing_to_charge.join(", ")) + (b.nothing_count > b.nothing_to_charge.length ? " …" : "") + "." : "") +
      (b.made ? ' <button type="button" class="link-btn" id="mk-print">Print them now</button>' : "");
    if (b.made) $("mk-print").addEventListener("click", function () { printIds(b.ids); });
    $("ch-month").value = $("mk-month").value; $("ch-status").value = ""; again();
  });

  (async function start() {
    const r = await S.api(API + "/options");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    opts = r.body;
    const months = opts.months.map(function (m) { return { id: m.value, name: m.name }; });
    fill($("ch-month"), months, "Every month");
    fill($("mk-month"), opts.months.filter(function (m) { return m.can_make; }).map(function (m) { return { id: m.value, name: m.name }; }));
    const here = opts.months.some(function (m) { return m.value === opts.this_month; });
    if (here) { $("ch-month").value = opts.this_month; $("mk-month").value = opts.this_month; }
    const want = new URLSearchParams(location.search).get("status");
    if (want) { $("ch-status").value = want; $("ch-month").value = ""; }
    fill($("mk-campus"), opts.campuses, opts.campuses.length > 1 ? "Every campus" : null);
    $("mk-campus-box").hidden = opts.campuses.length < 2;
    fill($("mk-class"), opts.classes, "Every class");
    $("ch-make-card").hidden = !opts.can_make || !opts.months.length;
    if (!opts.months.length) { $("ch-empty").hidden = false; $("ch-empty-text").textContent = "There is no current session yet (School setup)."; return; }
    load();
  })();
})();
