(function () {
  "use strict";
  // The Fees page's Refunds & previous dues tab over /api/v1/fees/refunds and /previous-dues.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const rs = function (n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); };
  let who = null, sug = null, timer = null, started = false, rows = [];
  const TONE = { ASKED: "suspended", PAID: "active", CREDITED: "active", TURNED_DOWN: "dropped", WAITING: "pending", ON_CHALLAN: "active", CANCELLED: "dropped", LET_OFF: "cancelled" };

  async function find() {
    const q = $("rf-find").value.trim();
    if (q.length < 2) { $("rf-hits").hidden = true; return; }
    const r = await S.api("/api/v1/students?size=10&status=&q=" + encodeURIComponent(q));
    if (!r.ok) return;
    $("rf-hits").innerHTML = r.body.items.map(function (s) { return '<li><button type="button" data-pick="' + s.id + '" data-label="' + esc(s.full_name + " (" + s.admission_no + ")") + '">' + esc(s.full_name) + " <small>" + esc(s.admission_no + " · " + (s.section || "left")) + "</small></button></li>"; }).join("") || '<li class="hint">Nobody found.</li>';
    $("rf-hits").hidden = false;
  }
  async function pick(id, label) {
    const r = await S.api("/api/v1/fees/refunds/suggest?student_id=" + id);
    if (!r.ok) return;
    who = id; sug = r.body;
    $("rf-find").value = label; $("rf-hits").hidden = true;
    $("rf-who").textContent = "Admission fee paid " + rs(sug.admission_paid) + " · deposit to give back " + rs(sug.deposit) + (sug.credit ? " · credit now " + rs(sug.credit) : "") + (sug.studying ? "" : " · not studying now");
    hint();
  }
  function hint() {
    const k = $("rf-kind").value;
    $("rf-hint").textContent = !sug ? "" : k === "DEPOSIT" ? (sug.deposit ? "Deposit paid and not given back: " + rs(sug.deposit) : "No deposit found on their paid challans (mark the kind of fee as a security deposit).") :
      k === "ADMISSION" ? "Paid on the admission challan: " + rs(sug.admission_paid) : "";
    if (sug && k === "DEPOSIT" && sug.deposit) $("rf-amount").value = sug.deposit;
    Array.prototype.forEach.call($("rf-how").options, function (o) { o.disabled = o.value === "CREDIT" && sug && !sug.studying; });
    if ($("rf-how").selectedOptions[0] && $("rf-how").selectedOptions[0].disabled) $("rf-how").value = "CASH";
  }
  async function list() {
    const r = await S.api("/api/v1/fees/refunds?status=" + $("rf-status").value);
    if (!r.ok) return;
    const b = r.body;
    if (!$("rf-kind").options.length) {
      $("rf-kind").innerHTML = Object.keys(b.kinds).map(function (k) { return '<option value="' + k + '">' + esc(b.kinds[k]) + "</option>"; }).join("");
      $("rf-how").innerHTML = Object.keys(b.how).map(function (k) { return '<option value="' + k + '">' + esc(b.how[k]) + "</option>"; }).join("");
      $("rf-status").insertAdjacentHTML("beforeend", Object.keys(b.statuses).map(function (k) { return '<option value="' + k + '">' + esc(b.statuses[k]) + "</option>"; }).join(""));
      $("rf-ask").textContent = b.approver ? "Give the refund" : "Ask for the refund";
      $("rf-ask").disabled = !b.can_change;
    }
    $("rf-empty").hidden = b.items.length > 0;
    $("rf-rows").innerHTML = b.items.map(function (x) {
      return '<tr><td class="sd-who"><div class="sd-name"><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no + (x.asked_on ? " · " + S.dates.dmy(x.asked_on) : "")) + "</small></div></td>" +
        "<td><b>" + esc(x.kind_label) + '</b><small class="hint fc-sub">' + esc([x.reason, x.reference, x.asked_by ? "asked by " + x.asked_by : "", x.decision_note].filter(Boolean).join(" · ")) + "</small></td>" +
        '<td class="num">' + rs(x.amount) + "</td><td>" + esc(x.how_label) + '</td><td><span class="status-pill ' + (TONE[x.status] || "") + '">' + esc(x.status_label) + "</span></td></tr>";
    }).join("");
  }
  async function dues() {
    const r = await S.api("/api/v1/fees/previous-dues");
    if (!r.ok) return;
    $("pd-total").textContent = r.body.items.length ? rs(r.body.total) + " brought in · " + rs(r.body.waiting) + " still to go on a challan" : "";
    $("pd-rows").innerHTML = r.body.items.map(function (x) {
      return '<tr><td class="sd-who"><div class="sd-name"><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no) + "</small></div></td><td>" + esc(x.note) + '</td><td class="num">' + rs(x.amount) + '</td><td><span class="status-pill ' + (TONE[x.status] || "") + '">' + esc(x.status_label) + "</span></td></tr>";
    }).join("") || '<tr><td colspan="4" class="hint">None brought in yet.</td></tr>';
  }
  function parse() {
    rows = $("pd-text").value.split(/\r?\n/).map(function (l) { return l.trim(); }).filter(Boolean).map(function (l) {
      const p = l.split(/\t|,/).map(function (x) { return x.trim(); });
      return { admission_no: p[0] || "", amount: Number((p[1] || "").replace(/[^\d]/g, "")) || 0, note: p.slice(2).join(", ") };
    });
    return rows.filter(function (x) { return !x.admission_no || !x.amount; }).length;
  }
  async function sendDues(check) {
    const bad = parse();
    if (!rows.length) { S.toast("Paste at least one line."); return; }
    if (bad) { S.toast(bad + " line(s) have no admission no. or amount."); return; }
    const r = await S.api("/api/v1/fees/previous-dues", { method: "POST", json: { rows: rows, check_only: check } });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    const b = r.body, parts = [];
    parts.push((check ? "Ready: " : "Brought in: ") + (check ? b.ready : b.saved) + " students, " + rs(b.amount) + ".");
    if (b.unknown.length) parts.push("No such admission no.: " + b.unknown.join(", ") + ".");
    if (b.twice.length) parts.push("Twice in the list: " + b.twice.join(", ") + ".");
    if (b.already.length) parts.push("Brought in before: " + b.already.join(", ") + ".");
    $("pd-result").textContent = parts.join(" "); $("pd-result").hidden = false; $("pd-result").className = "notice" + (b.unknown.length || b.twice.length || b.already.length ? "" : " ok");
    $("pd-save").disabled = !check || !b.ready;
    if (!check) { $("pd-text").value = ""; dues(); }
  }

  $("rf-find").addEventListener("input", function () { who = null; sug = null; $("rf-who").textContent = ""; clearTimeout(timer); timer = setTimeout(find, 250); });
  $("rf-hits").addEventListener("click", function (e) { const b = e.target.closest("[data-pick]"); if (b) pick(b.getAttribute("data-pick"), b.getAttribute("data-label")); });
  $("rf-kind").addEventListener("change", hint);
  $("rf-status").addEventListener("change", list);
  $("rf-ask").addEventListener("click", async function () {
    if (!who) { S.toast("Choose the student."); $("rf-find").focus(); return; }
    const body = { student_id: who, kind: $("rf-kind").value, amount: Number($("rf-amount").value || 0), how: $("rf-how").value, reference: $("rf-ref").value.trim(), reason: $("rf-reason").value.trim() };
    if (!body.amount) { S.form.error($("rf-amount"), "Write the amount."); return; }
    if (body.reason.length < 3) { S.form.error($("rf-reason"), "Write why."); return; }
    S.form.clear($("rf-ask").closest("section"));
    const r = await S.api("/api/v1/fees/refunds", { method: "POST", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    S.toast(r.body.status === "ASKED" ? "Asked: a school admin approves it on Approvals." : r.body.status_label + ".");
    $("rf-amount").value = ""; $("rf-ref").value = ""; $("rf-reason").value = ""; pick(who, $("rf-find").value); list();
  });
  $("pd-check").addEventListener("click", function () { sendDues(true); });
  $("pd-save").addEventListener("click", function () { if (window.confirm("Bring these dues in? They go on each student's next challan.")) sendDues(false); });
  $("pd-text").addEventListener("input", function () { $("pd-save").disabled = true; });

  function start() { if (started) return; started = true; list(); dues(); }
  document.addEventListener("school:tab", function (e) { if (e.detail === "refunds") start(); });
  if ((location.hash || "") === "#refunds") start();
})();
