(function () {
  "use strict";
  // System → Dropdown lists over /api/v1/choices: each list's entries in order; add, remove, move, save, or go back to the ready-made list.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let can = false;

  function row(v) {
    return '<li><input value="' + esc(v) + '" maxlength="120" aria-label="Entry"' + (can ? "" : " disabled") + ">" +
      (can ? '<button type="button" class="ss-mini-btn" data-move="-1" aria-label="Move up">↑</button><button type="button" class="ss-mini-btn" data-move="1" aria-label="Move down">↓</button>' +
        '<button type="button" class="ss-mini-btn danger" data-drop aria-label="Remove">✕</button>' : "") + "</li>";
  }
  function card(x) {
    return '<section class="panel ch-card" data-key="' + x.key + '"><div class="panel-header"><div class="panel-header-left"><h2>' + esc(x.label) + "</h2></div>" +
      (x.custom ? '<span class="status-pill pending">Changed</span>' : '<span class="status-pill active">Ready-made</span>') + "</div>" +
      '<p class="panel-hint">Used on: ' + esc(x.where) + ".</p><ol class=\"ch-items\">" + x.values.map(row).join("") + "</ol>" +
      (can ? '<div class="ch-add"><input maxlength="120" placeholder="Add an entry" aria-label="Add an entry" data-add><button type="button" class="secondary-btn" data-add-btn>Add</button></div>' +
        '<div class="fx-actions"><button type="button" class="role-btn" data-save>Save</button>' + (x.custom ? '<button type="button" class="btn" data-reset>Back to the ready-made list</button>' : "") + "</div>" : "") + "</section>";
  }
  async function load() {
    const r = await S.api("/api/v1/choices/all");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    can = r.body.can_change;
    $("ch-readonly").hidden = can;
    $("ch-lists").innerHTML = r.body.items.map(card).join("");
  }
  function add(c) {
    const box = c.querySelector("[data-add]"), v = box.value.trim();
    if (!v) return;
    c.querySelector(".ch-items").insertAdjacentHTML("beforeend", row(v)); box.value = ""; box.focus();
  }
  $("ch-lists").addEventListener("keydown", function (e) { if (e.key === "Enter" && e.target.matches("[data-add]")) { e.preventDefault(); add(e.target.closest(".ch-card")); } });
  $("ch-lists").addEventListener("click", async function (e) {
    const c = e.target.closest(".ch-card"); if (!c) return;
    const key = c.getAttribute("data-key"), li = e.target.closest("li");
    if (e.target.closest("[data-drop]")) { li.remove(); return; }
    const mv = e.target.closest("[data-move]");
    if (mv) {
      const to = mv.getAttribute("data-move") === "-1" ? li.previousElementSibling : li.nextElementSibling;
      if (to) { if (mv.getAttribute("data-move") === "-1") to.before(li); else to.after(li); }
      return;
    }
    if (e.target.closest("[data-add-btn]")) { add(c); return; }
    if (e.target.closest("[data-save]")) {
      const values = Array.prototype.map.call(c.querySelectorAll(".ch-items input"), function (i) { return i.value.trim(); }).filter(Boolean);
      const r = await S.api("/api/v1/choices/" + key, { method: "PUT", json: { values: values } });
      if (!r.ok) { S.toast(S.message(r.body, "Not saved.")); return; }
      S.toast("Saved."); load();
    }
    if (e.target.closest("[data-reset]")) {
      if (!window.confirm("Go back to the ready-made list? Your changes to this list are lost.")) return;
      const r = await S.api("/api/v1/choices/" + key + "/reset", { method: "POST" });
      if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
      S.toast("Back to the ready-made list."); load();
    }
  });
  load();
})();
