(function () {
  "use strict";
  // Advances over /api/v1/payroll/advances: given once, recovered from final pay slips each month.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function months() {
    const a = Number($("a-amount").value || 0), i = Number($("a-inst").value || 0);
    $("a-months").textContent = a && i ? "About " + Math.ceil(a / i) + " months to recover." : "";
  }
  async function load() {
    const r = await S.api("/api/v1/payroll/advances");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    $("av-total").textContent = "Still to recover: " + rs(r.body.outstanding);
    $("av-none").hidden = r.body.items.length > 0;
    $("av-rows").innerHTML = r.body.items.map(function (x) {
      return '<tr><td class="st-title"><b>' + esc(x.name) + "</b><small>" + esc(x.code + (x.note ? " · " + x.note : "")) + "</small></td><td>" + esc(S.dates.dmy(x.given_on)) + '</td><td class="num">' + rs(x.amount) +
        '</td><td class="num">' + rs(x.instalment) + '</td><td class="num">' + rs(x.recovered) + '</td><td class="num"><b>' + rs(x.left) + "</b></td>" +
        '<td class="st-actions">' + (x.left === 0 ? '<span class="status-pill active">Recovered</span>' : x.can_remove ? '<button type="button" class="link-btn" data-del="' + x.id + '">Remove</button>' : "") + "</td></tr>";
    }).join("");
  }
  $("av-rows").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-del]"); if (!b || !window.confirm("Remove this advance? Only for one given by mistake.")) return;
    const r = await S.api("/api/v1/payroll/advances/" + b.getAttribute("data-del"), { method: "DELETE" });
    if (!r.ok) { S.showError(S.message(r.body, "Not removed.")); return; }
    load();
  });
  $("av-form").addEventListener("input", months);
  $("av-form").addEventListener("submit", async function (e) {
    e.preventDefault();
    if (S.form.check($("av-form"))) return;
    const r = await S.api("/api/v1/payroll/advances", { method: "POST", json: { user_id: $("a-who").value, given_on: $("a-on").value, amount: Number($("a-amount").value),
      instalment: Number($("a-inst").value), note: $("a-note").value.trim() } });
    if (!r.ok) { S.showError(S.message(r.body, "Not saved.")); return; }
    ["a-amount", "a-inst", "a-note"].forEach(function (k) { $(k).value = ""; }); months();
    S.toast("Advance given. It is recovered from the next final pay sheets."); load();
  });
  (async function () {
    const r = await S.api("/api/v1/payroll/salaries");
    if (r.ok) $("a-who").innerHTML = r.body.items.map(function (x) { return '<option value="' + x.id + '">' + esc(x.name + " · " + x.code) + "</option>"; }).join("");
    const d = new Date(); $("a-on").value = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
    S.form.marks($("av-form"));
    load();
  })();
})();
