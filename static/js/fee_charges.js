(function () {
  "use strict";
  // The Fees page's Fines & charges tab: give one to students, a section or a class; the list given (cancel, let off);
  // the school's list of fines and charges.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const rs = function (n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  let items = [], chosen = {}, opts = null, can = false, timer = null, started = false;

  function item() { return items.find(function (i) { return i.id === $("fc-item").value; }); }
  function onItem() {
    const it = item(), other = $("fc-item").value === "other";
    $("fc-name-box").hidden = !other; $("fc-kind-box").hidden = !other;
    const perDay = !!(it && it.per_day);
    $("fc-days-box").hidden = !perDay;
    $("fc-amount-label").textContent = perDay ? "A day (Rs)" : "Amount (Rs)";
    if (it && it.amount) $("fc-amount").value = it.amount; else if (it) $("fc-amount").value = "";
    total();
  }
  function total() {
    const it = item();
    $("fc-days-total").textContent = it && it.per_day && $("fc-days").value && $("fc-amount").value ? "= " + rs(Number($("fc-days").value) * Number($("fc-amount").value)) : "";
  }
  function onTo() {
    const t = $("fc-to").value;
    $("fc-pick-box").hidden = t !== "students"; $("fc-sec-box").hidden = t !== "section"; $("fc-cls-box").hidden = t !== "class";
  }
  function drawChosen() {
    const ids = Object.keys(chosen);
    $("fc-chosen").innerHTML = ids.map(function (id) { return '<span class="ss-chip fc-chip">' + esc(chosen[id]) + ' <button type="button" data-drop="' + id + '" aria-label="Remove">✕</button></span>'; }).join("") ||
      '<span class="hint">Nobody chosen yet.</span>';
  }
  async function find() {
    const q = $("fc-find").value.trim();
    if (q.length < 2) { $("fc-hits").hidden = true; return; }
    const r = await S.api("/api/v1/students?size=10&q=" + encodeURIComponent(q));
    if (!r.ok) return;
    $("fc-hits").innerHTML = r.body.items.map(function (s) { return '<li><button type="button" data-pick="' + s.id + '" data-label="' + esc(s.full_name + " (" + s.admission_no + ")") + '">' + esc(s.full_name) + " <small>" + esc(s.admission_no + " · " + (s.section || "")) + "</small></button></li>"; }).join("") || '<li class="hint">Nobody found.</li>';
    $("fc-hits").hidden = false;
  }

  async function start() {
    if (started) return;
    started = true;
    const all = await Promise.all([S.api("/api/v1/fees/charge-items"), S.api("/api/v1/students/options")]);
    if (!all[0].ok) { S.toast(S.message(all[0].body, "Could not load.")); return; }
    items = all[0].body.items; can = all[0].body.can_change; opts = all[1].ok ? all[1].body : { sections: [], classes: [], today: new Date().toISOString().slice(0, 10) };
    drawItemsSelect(); drawList();
    $("fc-section").innerHTML = opts.sections.map(function (s) { return '<option value="' + s.id + '">' + esc(s.label) + "</option>"; }).join("");
    $("fc-class").innerHTML = opts.classes.map(function (c) { return '<option value="' + c.id + '">' + esc(c.name) + "</option>"; }).join("");
    const t = new Date(opts.today + "T00:00:00");
    $("fc-month").innerHTML = [0, 1].map(function (k) {
      const d = new Date(t.getFullYear(), t.getMonth() + k, 1), v = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0");
      return '<option value="' + v + '">' + MONTHS[d.getMonth()] + " " + d.getFullYear() + (k ? "" : " (the next challan)") + "</option>";
    }).join("");
    onTo(); onItem(); drawChosen(); load();
  }
  function drawItemsSelect() {
    const on = items.filter(function (i) { return i.is_active; });
    const group = function (k, l) { const xs = on.filter(function (i) { return i.kind === k; }); return xs.length ? '<optgroup label="' + l + '">' + xs.map(function (i) { return '<option value="' + i.id + '">' + esc(i.name) + (i.amount ? " · " + rs(i.amount) + (i.per_day ? " a day" : "") : "") + "</option>"; }).join("") + "</optgroup>" : ""; };
    $("fc-item").innerHTML = '<option value="">Choose</option>' + group("FINE", "Fines") + group("CHARGE", "Charges") + '<option value="other">Other…</option>';
  }
  function drawList() {
    $("fi-rows").innerHTML = items.map(function (i) {
      return '<tr data-id="' + i.id + '"><td><input data-k="name" maxlength="60" value="' + esc(i.name) + '"' + (can ? "" : " disabled") + '></td><td><select data-k="kind"' + (can ? "" : " disabled") + '><option value="FINE"' + (i.kind === "FINE" ? " selected" : "") + '>Fine</option><option value="CHARGE"' + (i.kind === "CHARGE" ? " selected" : "") + ">Charge</option></select></td>" +
        '<td class="num"><input data-k="amount" type="number" min="0" inputmode="numeric" value="' + i.amount + '"' + (can ? "" : " disabled") + '></td><td><input data-k="per_day" type="checkbox"' + (i.per_day ? " checked" : "") + (can ? "" : " disabled") + ' aria-label="By the day"></td>' +
        '<td><input data-k="is_active" type="checkbox"' + (i.is_active ? " checked" : "") + (can ? "" : " disabled") + ' aria-label="In use"></td></tr>';
    }).join("");
    $("fi-actions").hidden = !can;
  }
  $("fi-add").addEventListener("click", function () {
    $("fi-rows").insertAdjacentHTML("beforeend", '<tr><td><input data-k="name" maxlength="60" placeholder="e.g. Sports kit"></td><td><select data-k="kind"><option value="FINE">Fine</option><option value="CHARGE" selected>Charge</option></select></td><td class="num"><input data-k="amount" type="number" min="0" value="0"></td><td><input data-k="per_day" type="checkbox" aria-label="By the day"></td><td><input data-k="is_active" type="checkbox" checked aria-label="In use"></td></tr>');
  });
  $("fi-save").addEventListener("click", async function () {
    const rows = Array.prototype.map.call($("fi-rows").querySelectorAll("tr"), function (tr) {
      const v = function (k) { return tr.querySelector('[data-k="' + k + '"]'); };
      return { id: tr.getAttribute("data-id") || null, name: v("name").value.trim(), kind: v("kind").value, amount: Number(v("amount").value || 0), per_day: v("per_day").checked, is_active: v("is_active").checked };
    }).filter(function (x) { return x.name; });
    const r = await S.api("/api/v1/fees/charge-items", { method: "PUT", json: { items: rows } });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast("Saved."); const g = await S.api("/api/v1/fees/charge-items"); if (g.ok) { items = g.body.items; drawItemsSelect(); drawList(); onItem(); }
  });

  $("fc-to").addEventListener("change", onTo);
  $("fc-item").addEventListener("change", onItem);
  $("fc-amount").addEventListener("input", total); $("fc-days").addEventListener("input", total);
  $("fc-find").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(find, 250); });
  $("fc-hits").addEventListener("click", function (e) { const b = e.target.closest("[data-pick]"); if (!b) return; chosen[b.getAttribute("data-pick")] = b.getAttribute("data-label"); $("fc-find").value = ""; $("fc-hits").hidden = true; drawChosen(); });
  $("fc-chosen").addEventListener("click", function (e) { const b = e.target.closest("[data-drop]"); if (b) { delete chosen[b.getAttribute("data-drop")]; drawChosen(); } });
  $("fc-give").addEventListener("click", async function () {
    const to = $("fc-to").value, it = item(), other = $("fc-item").value === "other";
    if (!it && !other) { S.form.error($("fc-item"), "Choose one."); return; }
    S.form.error($("fc-item"), "");
    const body = { item_id: it ? it.id : null, kind: other ? $("fc-kind").value : (it ? it.kind : "FINE"), name: other ? $("fc-name").value.trim() : "",
      amount: Number($("fc-amount").value || 0), days: it && it.per_day ? Number($("fc-days").value || 0) || null : null, month: $("fc-month").value,
      note: $("fc-note").value.trim(), batch: $("fc-batch").value.trim(), now: $("fc-now").checked };
    if (to === "students") body.student_ids = Object.keys(chosen); else if (to === "section") body.section_id = $("fc-section").value; else body.class_id = $("fc-class").value;
    if (to === "students" && !body.student_ids.length) { S.toast("Choose at least one student."); $("fc-find").focus(); return; }
    if (to !== "students" && !window.confirm("Give " + (it ? it.name : body.name) + " to every studying student of the " + (to === "section" ? "section" : "class") + "?")) return;
    const r = await S.api("/api/v1/fees/charges", { method: "POST", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not given.")); return; }
    const b = r.body;
    S.toast("Given to " + b.count + (b.count === 1 ? " student" : " students") + " (" + rs(b.amount) + " each)." + (body.now ? " On the open challan: " + b.on_open_challan + (b.no_open_challan ? "; " + b.no_open_challan + " had none, so it waits for the next one." : ".") : " It goes on the " + b.month + " challan."));
    chosen = {}; drawChosen(); $("fc-note").value = ""; $("fc-batch").value = ""; $("fc-days").value = ""; load();
  });

  // ---------------------------------------------------------------- the list given
  async function load() {
    const p = new URLSearchParams({ q: $("fc-q").value.trim(), status: $("fc-status").value, kind: $("fc-kind-f").value });
    const r = await S.api("/api/v1/fees/charges?" + p.toString());
    if (!r.ok) return;
    const b = r.body;
    if ($("fc-status").options.length < 2) $("fc-status").insertAdjacentHTML("beforeend", Object.keys(b.statuses).map(function (k) { return '<option value="' + k + '">' + esc(b.statuses[k]) + "</option>"; }).join(""));
    $("fc-waiting").textContent = b.waiting ? b.waiting + " waiting for the next challan (" + rs(b.waiting_amount) + ")" : "";
    $("fc-empty").hidden = b.items.length > 0;
    const tone = { WAITING: "pending", ON_CHALLAN: "active", ASKED: "suspended", LET_OFF: "cancelled", CANCELLED: "dropped" };
    $("fc-rows").innerHTML = b.items.map(function (x) {
      const acts = (b.can_change && x.status === "WAITING" ? '<button type="button" class="btn small" data-cancel="' + x.id + '">Cancel</button> ' : "") +
        (b.can_change && (x.status === "WAITING" || x.status === "ON_CHALLAN") ? '<button type="button" class="btn small" data-off="' + x.id + '">' + (b.approver ? "Let off" : "Ask to let off") + "</button>" : "");
      return '<tr><td class="sd-who"><div class="sd-name"><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no + (x.given_on ? " · " + S.dates.dmy(x.given_on) : "")) + "</small></div></td>" +
        '<td><b>' + esc(x.name) + "</b>" + (x.days ? " <small class=\"hint\">(" + x.days + " days)</small>" : "") + "<small class=\"hint fc-sub\">" + esc([x.kind_label, x.batch, x.note, x.let_off_reason ? "Let off: " + x.let_off_reason : "", x.decision_note && x.status !== "ON_CHALLAN" ? x.decision_note : ""].filter(Boolean).join(" · ")) + "</small></td>" +
        '<td class="num">' + rs(x.amount) + '</td><td><span class="status-pill ' + (tone[x.status] || "") + '">' + esc(x.status_label) + "</span></td><td class=\"sd-act\">" + acts + "</td></tr>";
    }).join("");
  }
  $("fc-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 300); });
  $("fc-status").addEventListener("change", load); $("fc-kind-f").addEventListener("change", load);
  $("fc-rows").addEventListener("click", async function (e) {
    const c = e.target.closest("[data-cancel]"), o = e.target.closest("[data-off]");
    if (!c && !o) return;
    const why = window.prompt(c ? "Why is it cancelled? (given by mistake…)" : "Why let it off?");
    if (!why || why.trim().length < 3) return;
    const id = (c || o).getAttribute(c ? "data-cancel" : "data-off");
    const r = await S.api("/api/v1/fees/charges/" + id + (c ? "/cancel" : "/let-off"), { method: "POST", json: { reason: why.trim() } });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    S.toast(c ? "Cancelled." : r.body.result === "asked" ? "Asked: a school admin approves it on Approvals." : "Let off."); load();
  });

  document.addEventListener("school:tab", function (e) { if (e.detail === "charges") start(); });
  if ((location.hash || "") === "#charges") start();
})();
