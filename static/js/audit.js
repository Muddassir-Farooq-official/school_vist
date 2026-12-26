(function () {
  "use strict";
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  let page = 1, loaded = false, timer = null;
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  function when(iso) {
    const d = new Date(iso);
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) + " " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  }
  async function load() {
    const q = new URLSearchParams({ page: String(page), size: "50" });
    if ($("au-action").value) q.set("action", $("au-action").value);
    if ($("au-who").value.trim()) q.set("who", $("au-who").value.trim());
    if ($("au-from").value) q.set("day_from", $("au-from").value);
    if ($("au-to").value) q.set("day_to", $("au-to").value);
    const r = await S.api("/api/v1/audit?" + q.toString());
    if (!r.ok) { $("au-count").textContent = S.message(r.body, "Could not load the audit log."); return; }
    const b = r.body;
    if (!loaded) {
      b.actions.forEach(function (a) { const o = document.createElement("option"); o.value = a.code; o.textContent = a.label; $("au-action").appendChild(o); });
      loaded = true;
    }
    $("au-count").textContent = b.total ? b.total + " records" + (b.total > b.size ? " \u00b7 page " + b.page + " of " + Math.ceil(b.total / b.size) : "") : "Nothing found.";
    $("au-rows").innerHTML = b.items.map(function (i) {
      const bad = /failed/.test(i.action);
      return "<tr" + (bad ? ' class="row-bad"' : "") + '><td class="st-title au-what">' + esc(i.summary) + '</td><td class="au-who">' + esc(i.who || "\u2014") +
        '</td><td class="nowrap au-when">' + esc(when(i.at)) + '</td><td class="sd-session">' + esc(i.device || "\u2014") + (i.ip ? '<small class="ch-arr">' + esc(i.ip) + "</small>" : "") + "</td></tr>";
    }).join("");
    $("au-prev").disabled = b.page <= 1;
    $("au-next").disabled = b.page * b.size >= b.total;
  }
  ["au-action", "au-from", "au-to"].forEach(function (id) { $(id).addEventListener("change", function () { page = 1; load(); }); });
  $("au-who").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { page = 1; load(); }, 350); });
  $("au-prev").addEventListener("click", function () { page -= 1; load(); });
  $("au-next").addEventListener("click", function () { page += 1; load(); });
  load();
})();
