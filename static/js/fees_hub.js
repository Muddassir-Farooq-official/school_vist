(function () {
  "use strict";
  // The Fees page (vist_lms's): the tiles, Student accounts and Scholarships & discounts. The setup tabs are fee_setup.js.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const rs = function (n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); };
  function initials(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  function open(id) { const href = "/students/" + id + "#fees"; if (S.sheet) S.sheet.open(href, tiles); else location.href = href; }

  async function tiles() {
    const r = await S.api("/api/v1/fees/overview");
    if (!r.ok) return;
    const o = r.body;
    $("stat-collected").textContent = rs(o.collected); $("stat-receipts").textContent = o.receipts + (o.receipts === 1 ? " receipt" : " receipts");
    $("stat-billed").textContent = rs(o.billed); $("stat-month").textContent = o.month;
    $("stat-outstanding").textContent = rs(o.outstanding); $("stat-open").textContent = o.open_challans + " open challans";
    $("stat-overdue").textContent = rs(o.overdue); $("stat-overdue-count").textContent = o.overdue_students + (o.overdue_students === 1 ? " student" : " students") + " late";
    $("stat-kinds").textContent = o.kinds;
  }

  // ---------------------------------------------------------------- Student accounts: find a student, open their Fees tab
  let timer = null;
  async function find() {
    const q = $("fa-q").value.trim();
    const r = await S.api("/api/v1/students?size=25&q=" + encodeURIComponent(q));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    $("fa-empty").hidden = r.body.items.length > 0;
    $("fa-rows").innerHTML = r.body.items.map(function (s) {
      return '<tr data-id="' + s.id + '" tabindex="0"><td class="sd-who"><div><span class="sd-avatar sm">' + esc(initials(s.full_name)) + '</span><span class="sd-name"><strong>' + esc(s.full_name) + "</strong><small>" + esc(s.admission_no) + "</small></span></div></td>" +
        '<td class="sd-prog"><div><strong>' + esc(s.section || "No section") + "</strong></div></td>" +
        '<td class="sd-contact"><div class="sd-name"><strong>' + esc(s.father_name) + "</strong><small>" + esc(s.mobile ? S.phone(s.mobile) : "-") + "</small></div></td>" +
        '<td class="sd-act"><button type="button" class="sd-view">Fee account</button></td></tr>';
    }).join("");
  }
  $("fa-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(find, 300); });
  $("fa-rows").addEventListener("click", function (e) { const tr = e.target.closest("tr[data-id]"); if (tr) open(tr.getAttribute("data-id")); });
  $("fa-rows").addEventListener("keydown", function (e) { const tr = e.target.closest("tr[data-id]"); if (tr && e.key === "Enter") open(tr.getAttribute("data-id")); });

  // ---------------------------------------------------------------- Scholarships & discounts
  async function discounts() {
    const r = await S.api("/api/v1/fees/discounts");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const b = r.body;
    $("fd-count").textContent = b.with_discount + " with a discount · " + b.with_transport + " with transport";
    $("fd-empty").hidden = b.items.length > 0;
    $("fd-rows").innerHTML = b.items.map(function (x) {
      return '<tr data-id="' + x.student_id + '" tabindex="0"><td class="sd-who"><div><span class="sd-avatar sm">' + esc(initials(x.name)) + '</span><span class="sd-name"><strong>' + esc(x.name) + "</strong><small>" + esc(x.admission_no) + "</small></span></div></td>" +
        "<td>" + esc(x.class || "-") + "</td><td>" + (x.discounts.map(function (d) { return '<span class="status-pill active">' + esc(d) + "</span>"; }).join(" ") || '<span class="sd-dim">-</span>') + "</td>" +
        '<td class="num">' + (x.transport ? rs(x.transport) : '<span class="sd-dim">-</span>') + "</td><td>" + esc(x.note || "") + "</td>" +
        '<td class="sd-act"><button type="button" class="sd-view">Fee account</button></td></tr>';
    }).join("");
  }
  $("fd-rows").addEventListener("click", function (e) { const tr = e.target.closest("tr[data-id]"); if (tr) open(tr.getAttribute("data-id")); });

  const seen = {};
  function onTab(name) {
    if (name === "accounts" && !seen.accounts) { seen.accounts = true; find(); }
    if (name === "discounts") discounts();
  }
  document.addEventListener("school:tab", function (e) { onTab(e.detail); });
  onTab((location.hash || "").slice(1));
  tiles();
})();
