(function () {
  "use strict";
  // The counter: find an open challan, take the money (part or all, cash or bank), with the late fine of the day paid, and give the receipt.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let timer = null, c = null;
  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }

  async function find() {
    const q = $("py-q").value.trim();
    if (q.length < 2) { $("py-results").innerHTML = ""; $("py-hint").hidden = false; return; }
    const r = await S.api("/api/v1/fees/due?q=" + encodeURIComponent(q));
    if (!r.ok) { S.toast(S.message(r.body, "Could not search.")); return; }
    $("py-hint").hidden = !!r.body.items.length;
    $("py-hint").textContent = r.body.items.length ? "" : "No unpaid challan found for that.";
    $("py-results").innerHTML = r.body.items.map(function (x) {
      return '<li><a href="#" data-challan="' + x.challan_id + '"><span><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no + " · " + x["class"] + " · " + x.number + " · " + x.month_name) +
        '</small></span><span class="py-owe">' + rs(x.balance) + (x.fine_due ? '<small class="py-late">+ fine ' + rs(x.fine_due) + "</small>" : "") + "</span></a></li>";
    }).join("");
  }
  $("py-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(find, 250); });
  $("py-results").addEventListener("click", function (e) { const a = e.target.closest("[data-challan]"); if (!a) return; e.preventDefault(); openChallan(a.getAttribute("data-challan")); });

  async function openChallan(id, on) {
    const r = await S.api("/api/v1/fees/due/" + id + (on ? "?on=" + on : ""));
    if (!r.ok) { S.toast(S.message(r.body, "Could not open the challan.")); return; }
    c = r.body;
    $("py-find").hidden = true; $("py-box").hidden = false; $("py-done").hidden = true;
    $("py-name").textContent = c.student;
    $("py-meta").textContent = c.admission_no + " · " + c["class"] + " · " + c.number + " · " + c.month_name + " · due " + S.dates.dmy(c.due_on);
    $("py-total").textContent = rs(c.total);
    $("py-lines").textContent = c.lines.map(function (l) { return l.name + " " + (l.amount < 0 ? "−" : "") + rs(Math.abs(l.amount)); }).join(" · ");
    $("py-paid").textContent = rs(c.paid);
    $("py-balance").textContent = rs(c.balance);
    $("py-fine-box").hidden = !c.fine_per_day;
    $("py-fine-due").textContent = rs(c.fine_due);
    $("py-late").textContent = c.days_late ? c.days_late + (c.days_late === 1 ? " day" : " days") + " late, Rs " + c.fine_per_day + " a day" + (c.fine_cap ? " (at most Rs " + c.fine_cap + ")" : "") : "Not late";
    $("py-history").innerHTML = c.payments.length ? '<p class="hint">Paid before: ' + c.payments.map(function (p) {
      return esc(p.receipt_no + " " + S.dates.dmy(p.paid_on) + " " + rs(p.total)) + (p.cancelled ? " (cancelled)" : "");
    }).join(", ") + "</p>" : "";
    if (!on) { $("py-amount").value = c.balance; $("py-on").value = c.on; $("py-method").value = "CASH"; $("py-ref").value = ""; $("py-why").value = ""; }
    $("py-fine").value = c.fine_due;
    $("py-fine-in").hidden = !c.fine_due;
    onMethod(); onFine(); S.form.clear($("py-form")); S.form.marks($("py-form"));
    $("py-amount").focus();
  }
  function onMethod() { const bank = $("py-method").value === "BANK"; $("py-ref-box").hidden = !bank; $("py-ref").required = bank; S.form.marks($("py-form")); }
  function onFine() {
    const less = c && Number($("py-fine").value || 0) < c.fine_due;
    $("py-why-box").hidden = !less; $("py-why").required = !!less; S.form.marks($("py-form"));
    const t = Number($("py-amount").value || 0) + Number($("py-fine").value || 0);
    $("py-now").innerHTML = "Taking <b>" + rs(t) + "</b>" + (c && Number($("py-amount").value || 0) < c.balance ? " · " + rs(c.balance - Number($("py-amount").value || 0)) + " stays on the challan" : "");
  }
  $("py-method").addEventListener("change", onMethod);
  $("py-fine").addEventListener("input", onFine);
  $("py-amount").addEventListener("input", onFine);
  $("py-on").addEventListener("change", function () { if (c && S.dates.ok($("py-on")) && $("py-on").value) openChallan(c.id, $("py-on").value); });   // the fine of that day
  $("py-other").addEventListener("click", function () { c = null; $("py-box").hidden = true; $("py-find").hidden = false; $("py-q").select(); });

  $("py-save").addEventListener("click", async function () {
    if (S.form.check($("py-form"))) return;
    const body = { challan_id: c.id, amount: Number($("py-amount").value || 0), fine: Number($("py-fine").value || 0), waive_reason: $("py-why").value.trim(),
      method: $("py-method").value, reference: $("py-ref").value.trim(), paid_on: $("py-on").value };
    if (body.amount > c.balance) { S.form.error($("py-amount"), "Only " + rs(c.balance) + " is left to pay."); return; }
    if (body.fine > c.fine_due) { S.form.error($("py-fine"), "The fine due is " + rs(c.fine_due) + "."); return; }
    $("py-save").disabled = true; $("py-save").setAttribute("aria-busy", "true");
    const r = await S.api("/api/v1/fees/payments", { method: "POST", json: body });
    $("py-save").disabled = false; $("py-save").removeAttribute("aria-busy");
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); S.form.error($("py-amount"), S.message(r.body)); return; }
    const p = r.body;
    $("py-box").hidden = true; $("py-done").hidden = false;
    $("py-done-title").textContent = "Received " + rs(p.total) + " · receipt " + p.receipt_no;
    $("py-done-text").textContent = c.student + ", " + c.number + ". " + (p.balance ? rs(p.balance) + " is still to pay on this challan." : "The challan is fully paid.");
    $("py-receipt").href = "/fees/receipts/" + p.id;
    window.scrollTo(0, 0);
  });
  $("py-next").addEventListener("click", function () { c = null; $("py-done").hidden = true; $("py-find").hidden = false; $("py-q").value = ""; $("py-results").innerHTML = ""; $("py-q").focus(); });

  const pre = new URLSearchParams(location.search).get("challan");
  if (pre) openChallan(pre);
})();
