(function () {
  "use strict";
  // Everyone's salary over /api/v1/payroll/salaries, and one person's editor.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const ALLOW = ["House rent", "Conveyance", "Medical", "Utility", "Special", "Senior teacher"];
  let who = null, labels = {};
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function allowRow(a) {
    const known = ALLOW.indexOf(a.name) >= 0 || !a.name;
    return '<div class="grid2 pe-row"><div><label>Allowance</label><select data-k="pick">' + ALLOW.map(function (n) { return "<option" + (n === (a.name || ALLOW[0]) ? " selected" : "") + ">" + n + "</option>"; }).join("") +
      '<option value=""' + (known ? "" : " selected") + '>Other…</option></select><input data-k="name" maxlength="60" placeholder="Name of the allowance" value="' + esc(known ? "" : a.name) + '"' + (known ? " hidden" : "") + '></div>' +
      '<div><label>Amount a month (Rs)</label><div class="row"><input data-k="amount" type="number" min="1" value="' + (a.amount || "") + '"><button type="button" class="btn small danger" data-drop>Remove</button></div></div></div>';
  }
  function gross() {
    let g = Number($("s-basic").value || 0);
    $("s-allow").querySelectorAll('[data-k="amount"]').forEach(function (i) { g += Number(i.value || 0); });
    $("s-gross").textContent = "Gross a month: " + rs(g) + ". An unpaid day cuts " + rs(Math.round(g / 30)) + ".";
  }
  async function list() {
    const r = await S.api("/api/v1/payroll/salaries");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    labels = r.body.pay_by;
    $("sl-total").textContent = "Gross a month for everyone: " + rs(r.body.total_gross);
    $("sl-rows").innerHTML = r.body.items.map(function (x) {
      return '<tr><td class="st-title"><b>' + esc(x.name) + "</b><small>" + esc(x.code + (x.designation ? " · " + x.designation : "")) + "</small></td>" +
        (x.set ? '<td class="num">' + rs(x.basic) + '</td><td class="num">' + rs(x.allowances) + '</td><td class="num"><b>' + rs(x.gross) + '</b></td><td class="num">' + rs(x.tax + x.fund) + "</td><td>" + esc(labels[x.pay_by]) + "</td>"
          : '<td colspan="5"><span class="status-pill pending">No salary set</span></td>') +
        '<td class="st-actions"><button type="button" class="btn small" data-who="' + x.id + '">' + (x.set ? "Change" : "Set the salary") + "</button></td></tr>";
    }).join("");
  }
  $("sl-rows").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-who]"); if (!b) return;
    const r = await S.api("/api/v1/payroll/salaries/" + b.getAttribute("data-who"));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    const t = r.body; who = t.id;
    $("sl-title").textContent = t.name + " · " + t.code;
    $("s-basic").value = t.basic || ""; $("s-tax").value = t.tax;
    const known = Array.prototype.some.call($("s-fund-name").options, function (o) { return o.value === t.fund_name; });
    if (!known && t.fund_name) $("s-fund-name").insertAdjacentHTML("beforeend", "<option>" + esc(t.fund_name) + "</option>");
    $("s-fund-name").value = t.fund_name || "EOBI"; $("s-fund-kind").value = t.fund_percent ? "percent" : "amount"; $("s-fund-value").value = t.fund_value;
    $("s-pay-by").innerHTML = Object.keys(t.pay_by_options).map(function (k) { return '<option value="' + k + '">' + esc(t.pay_by_options[k]) + "</option>"; }).join("");
    $("s-pay-by").value = t.pay_by; $("s-bank").value = t.bank_account; $("s-bank-box").hidden = t.pay_by === "CASH";
    $("s-allow").innerHTML = t.allowances.map(allowRow).join("");
    gross();
    $("sl-form").hidden = false; $("sl-form").scrollIntoView({ behavior: "smooth", block: "start" }); $("s-basic").focus();
  });
  $("s-allow-add").addEventListener("click", function () { $("s-allow").insertAdjacentHTML("beforeend", allowRow({})); gross(); });
  $("s-allow").addEventListener("click", function (e) { if (e.target.closest("[data-drop]")) { e.target.closest(".pe-row").remove(); gross(); } });
  $("s-allow").addEventListener("change", function (e) {
    const p = e.target.closest('[data-k="pick"]'); if (!p) return;
    const n = p.parentNode.querySelector('[data-k="name"]'); n.hidden = p.value !== ""; if (!n.hidden) n.focus();
  });
  $("sl-form").addEventListener("input", gross);
  $("s-pay-by").addEventListener("change", function () { $("s-bank-box").hidden = $("s-pay-by").value === "CASH"; });
  $("s-cancel").addEventListener("click", function () { $("sl-form").hidden = true; });
  $("sl-form").addEventListener("submit", async function (e) {
    e.preventDefault();
    if (!$("s-basic").value) { S.form.error($("s-basic"), "Type the basic salary."); return; }
    const allowances = Array.prototype.map.call($("s-allow").querySelectorAll(".pe-row"), function (row) {
      const pick = row.querySelector('[data-k="pick"]').value;
      return { name: pick || row.querySelector('[data-k="name"]').value.trim(), amount: Number(row.querySelector('[data-k="amount"]').value || 0) };
    }).filter(function (a) { return a.amount > 0; });
    const r = await S.api("/api/v1/payroll/salaries/" + who, { method: "PUT", json: { basic: Number($("s-basic").value), tax: Number($("s-tax").value || 0), allowances: allowances,
      fund_name: $("s-fund-name").value, fund_percent: $("s-fund-kind").value === "percent", fund_value: Number($("s-fund-value").value || 0),
      pay_by: $("s-pay-by").value, bank_account: $("s-bank").value.trim() } });
    if (!r.ok) { S.showError(S.message(r.body, "Not saved.")); return; }
    $("sl-form").hidden = true; S.toast("Saved: gross " + rs(r.body.gross) + "."); list();
  });
  list();
})();
