(function () {
  "use strict";
  // Fee setup over /api/v1/fees: the amounts grid (class x kind of fee, one campus at a time), the rules, the kinds of fee.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const API = "/api/v1/fees";
  let data = null, amounts = {}, dirty = false, editing = null;
  const RULES = { due_day: "fr-due", fine_per_day: "fr-fine", fine_cap: "fr-cap", sibling_percent: "fr-sib", staff_child_percent: "fr-staff",
    bank_name: "fr-bank", bank_branch: "fr-branch", account_title: "fr-title", account_no: "fr-acc", challan_note: "fr-note" };
  const NUMBERS = ["due_day", "fine_per_day", "fine_cap", "sibling_percent", "staff_child_percent"];
  const ORDER = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3];

  function rs(n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); }
  function key(c, k, h) { return c + "|" + k + "|" + h; }

  // ---------------------------------------------------------------- tabs (#rules, #heads in the address)
  function showTab(t) {
    document.querySelectorAll("#fx-tabs .ss-tab").forEach(function (b) {
      const on = b.getAttribute("data-tab") === t; b.classList.toggle("active", on); b.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll("[data-panel]").forEach(function (p) { p.hidden = p.getAttribute("data-panel") !== t || (p.id === "fx-copy-card" && !copyNeeded()); });
    if (("#" + t) !== location.hash) history.replaceState(null, "", t === "amounts" ? location.pathname : "#" + t);
  }
  $("fx-tabs").addEventListener("click", function (e) { const b = e.target.closest(".ss-tab"); if (b) showTab(b.getAttribute("data-tab")); });

  // ---------------------------------------------------------------- amounts
  function heads() { return data.heads.filter(function (h) { return h.is_active; }); }
  function copyNeeded() { return data && data.can_change && !data.amounts.length && data.sessions.length > 1; }
  function drawGrid() {
    const campus = $("fx-campus").value, hs = heads(), ro = !data.can_change;
    if (!data.classes.length || !data.campuses.length) {
      $("fx-grid").innerHTML = '<tbody><tr><td class="hint">Add campuses and classes in <a href="/admin/setup#classes">School setup</a> first.</td></tr></tbody>';
      return;
    }
    $("fx-grid").innerHTML = "<thead><tr><th>Class</th>" + hs.map(function (h) {
      return "<th>" + esc(h.name) + '<small class="fx-when">' + esc(h.kind === "MONTHS" ? h.months.map(function (m) { return data.months[m - 1].slice(0, 3); }).join(", ") : h.kind_label) + "</small></th>";
    }).join("") + '<th class="fx-sum">Each month</th></tr></thead><tbody>' + data.classes.map(function (c) {
      let monthly = 0;
      const cells = hs.map(function (h) {
        const v = amounts[key(c.id, campus, h.id)] || "";
        if (h.kind === "MONTHLY" && v) monthly += Number(v);
        return '<td><input type="number" min="0" step="10" inputmode="numeric" aria-label="' + esc(h.name + ", " + c.name) + '" data-class="' + c.id + '" data-head="' + h.id + '" value="' + esc(v) + '"' + (ro ? " disabled" : "") + "></td>";
      }).join("");
      return "<tr><th scope=\"row\">" + esc(c.name) + "</th>" + cells + '<td class="fx-sum">' + (monthly ? rs(monthly) : "-") + "</td></tr>";
    }).join("") + "</tbody>";
  }
  $("fx-grid").addEventListener("input", function (e) {
    const el = e.target.closest("input[data-head]"); if (!el) return;
    const v = el.value === "" ? 0 : Math.max(0, Math.round(Number(el.value) || 0));
    amounts[key(el.getAttribute("data-class"), $("fx-campus").value, el.getAttribute("data-head"))] = v;
    setDirty(true);
    const row = el.closest("tr"); let monthly = 0;
    row.querySelectorAll("input[data-head]").forEach(function (i) {
      const h = data.heads.find(function (x) { return x.id === i.getAttribute("data-head"); });
      if (h && h.kind === "MONTHLY" && i.value) monthly += Number(i.value);
    });
    row.querySelector(".fx-sum").textContent = monthly ? rs(monthly) : "-";
  });
  function setDirty(on) { dirty = on; $("fx-dirty").hidden = !on; }
  window.addEventListener("beforeunload", function (e) { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
  $("fx-campus").addEventListener("change", drawGrid);
  $("fx-session").addEventListener("change", function () {
    if (dirty && !window.confirm("The amounts you changed are not saved. Leave them?")) { $("fx-session").value = data.session_id; return; }
    load($("fx-session").value);
  });
  $("fx-same-campus").addEventListener("click", function () {
    const from = $("fx-campus").value;
    data.campuses.forEach(function (k) {
      if (k.id === from) return;
      data.classes.forEach(function (c) { heads().forEach(function (h) { amounts[key(c.id, k.id, h.id)] = amounts[key(c.id, from, h.id)] || 0; }); });
    });
    setDirty(true); S.toast("Copied to every campus. Press Save the amounts.");
  });
  $("fx-save-amounts").addEventListener("click", async function () {
    const items = [];
    data.campuses.forEach(function (k) { data.classes.forEach(function (c) { heads().forEach(function (h) {
      items.push({ class_id: c.id, campus_id: k.id, head_id: h.id, amount: amounts[key(c.id, k.id, h.id)] || 0 });
    }); }); });
    $("fx-save-amounts").disabled = true;
    const r = await S.api(API + "/amounts", { method: "PUT", json: { session_id: data.session_id, items: items } });
    $("fx-save-amounts").disabled = false;
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    setDirty(false); S.toast(r.body.changed ? "Saved: " + r.body.changed + (r.body.changed === 1 ? " amount" : " amounts") + " changed." : "Nothing was changed.");
    load(data.session_id);
  });
  $("fx-copy").addEventListener("click", async function () {
    const r = await S.api(API + "/amounts/copy", { method: "POST", json: { from_session_id: $("fx-copy-from").value, to_session_id: data.session_id,
      increase_percent: Number($("fx-copy-pct").value || 0) } });
    if (!r.ok) { S.toast(S.message(r.body, "Not copied.")); return; }
    S.toast(r.body.copied + " amounts copied."); load(data.session_id);
  });

  // ---------------------------------------------------------------- rules
  $("fr-save").addEventListener("click", async function () {
    const panel = document.querySelector('[data-panel="rules"]');
    if (S.form.check(panel)) return;
    const body = {};
    Object.keys(RULES).forEach(function (k) { body[k] = NUMBERS.indexOf(k) >= 0 ? Number($(RULES[k]).value) : $(RULES[k]).value.trim(); });
    const r = await S.api(API + "/rules", { method: "PUT", json: body });
    if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
    S.toast(r.body.changed.length ? "Saved." : "Nothing was changed.");
  });

  // ---------------------------------------------------------------- kinds of fee
  function when(h) { return h.kind === "MONTHS" ? h.months.map(function (m) { return data.months[m - 1]; }).join(", ") : h.kind_label; }
  function drawHeads() {
    $("fh-rows").innerHTML = data.heads.map(function (h) {
      return "<tr><td><strong>" + esc(h.name) + "</strong></td><td>" + esc(when(h)) + "</td><td>" + (h.is_tuition ? '<span class="status-pill active">Come off this</span>' : '<span class="hint">-</span>') +
        "</td><td>" + (h.is_active ? "Yes" : '<span class="status-pill dropped">Off</span>') + "</td><td>" +
        (data.can_change ? '<button type="button" class="btn small" data-edit="' + h.id + '">Change</button>' : "") + "</td></tr>";
    }).join("");
  }
  function monthBoxes(chosen) {
    $("fh-months").innerHTML = ORDER.map(function (m) {
      return '<label class="check"><input type="checkbox" value="' + m + '"' + (chosen.indexOf(m) >= 0 ? " checked" : "") + "> " + esc(data.months[m - 1].slice(0, 3)) + "</label>";
    }).join("");
  }
  function onKind() { $("fh-months-box").hidden = $("fh-kind").value !== "MONTHS"; }
  $("fh-kind").addEventListener("change", onKind);
  function formFor(h) {
    editing = h;
    $("fh-form-title").textContent = h ? "Change: " + h.name : "Add a kind of fee";
    $("fh-name").value = h ? h.name : ""; $("fh-kind").value = h ? h.kind : "MONTHLY";
    $("fh-tuition").checked = !!(h && h.is_tuition); $("fh-active").checked = !h || h.is_active;
    monthBoxes(h ? h.months : []); onKind();
    $("fh-save").textContent = h ? "Save" : "Add"; $("fh-cancel").hidden = !h;
    S.form.clear($("fh-form-card"));
  }
  $("fh-rows").addEventListener("click", function (e) {
    const b = e.target.closest("[data-edit]"); if (!b) return;
    formFor(data.heads.find(function (h) { return h.id === b.getAttribute("data-edit"); }));
    $("fh-form-card").scrollIntoView({ behavior: "smooth" }); $("fh-name").focus();
  });
  $("fh-cancel").addEventListener("click", function () { formFor(null); });
  $("fh-save").addEventListener("click", async function () {
    if (S.form.check($("fh-form-card"))) return;
    const months = Array.prototype.map.call($("fh-months").querySelectorAll("input:checked"), function (i) { return Number(i.value); });
    if ($("fh-kind").value === "MONTHS" && !months.length) { S.form.error($("fh-kind"), "Tick the months this fee is charged in."); return; }
    const body = { name: $("fh-name").value.trim(), kind: $("fh-kind").value, months: months, is_tuition: $("fh-tuition").checked, is_active: $("fh-active").checked };
    const r = await S.api(API + "/heads" + (editing ? "/" + editing.id : ""), { method: editing ? "PUT" : "POST", json: body });
    if (!r.ok) { S.form.error($("fh-name"), S.message(r.body, "Not saved.")); return; }
    S.toast(editing ? "Saved." : "Added."); formFor(null); load(data.session_id);
  });

  // ---------------------------------------------------------------- start
  async function load(sessionId) {
    const r = await S.api(API + "/setup" + (sessionId ? "?session_id=" + sessionId : ""));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    data = r.body; amounts = {};
    data.amounts.forEach(function (a) { amounts[key(a.class_id, a.campus_id, a.head_id)] = a.amount; });
    setDirty(false);
    $("fx-session").innerHTML = data.sessions.map(function (s) { return '<option value="' + s.id + '">' + esc(s.name + (s.current ? " (current)" : "")) + "</option>"; }).join("");
    $("fx-session").value = data.session_id || "";
    const keep = $("fx-campus").value;
    $("fx-campus").innerHTML = data.campuses.map(function (k) { return '<option value="' + k.id + '">' + esc(k.name) + "</option>"; }).join("");
    if (keep && data.campuses.some(function (k) { return k.id === keep; })) $("fx-campus").value = keep;
    $("fx-campus-box").hidden = data.campuses.length < 2;
    $("fx-same-campus").hidden = data.campuses.length < 2 || !data.can_change;
    $("fx-copy-from").innerHTML = data.sessions.filter(function (s) { return s.id !== data.session_id; }).map(function (s) { return '<option value="' + s.id + '">' + esc(s.name) + "</option>"; }).join("");
    Object.keys(RULES).forEach(function (k) { $(RULES[k]).value = data.rules[k]; });
    $("fh-kind").innerHTML = Object.keys(data.kinds).map(function (k) { return '<option value="' + k + '">' + esc(data.kinds[k]) + "</option>"; }).join("");
    if (!editing) formFor(null);
    const ro = !data.can_change;
    $("fx-readonly").hidden = !ro;
    $("fx-amount-actions").hidden = ro; $("fh-form-card").classList.toggle("fx-gone", ro);
    document.querySelectorAll('[data-panel="rules"] input').forEach(function (i) { i.disabled = ro; });
    $("fr-save").hidden = ro;
    S.form.marks(document.getElementById("fx"));
    drawGrid(); drawHeads();
    const t = (location.hash || "").slice(1);
    showTab(["rules", "heads"].indexOf(t) >= 0 ? t : document.querySelector("#fx-tabs .ss-tab.active").getAttribute("data-tab"));
  }
  load(null);
})();
