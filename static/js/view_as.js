(function () {
  "use strict";
  // View as a person over /api/v1/view-as: find someone, open their screens read-only.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const EYE = $("va-eye").innerHTML;
  let timer = null;
  function ini(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  async function find() {
    const q = $("va-q").value.trim();
    if (q.length < 2) { $("va-rows").innerHTML = ""; $("va-empty").hidden = true; return; }
    const r = await S.api("/api/v1/view-as/people?q=" + encodeURIComponent(q));
    if (!r.ok) { S.toast(S.message(r.body, "Could not search.")); return; }
    $("va-empty").hidden = r.body.items.length > 0;
    $("va-rows").innerHTML = r.body.items.map(function (x) {
      return '<tr><td class="sd-who"><div><span class="sd-avatar sm">' + esc(ini(x.name)) + '</span><span class="sd-name"><strong>' + esc(x.name) + "</strong><small>" + esc(x.detail) + "</small></span></div></td>" +
        "<td>" + x.roles.map(function (r) { return '<span class="ss-chip">' + esc(r) + "</span>"; }).join(" ") + "</td>" +
        '<td class="sd-act">' + (x.can_view ? '<button type="button" class="sd-view" data-id="' + x.id + '">' + EYE + "View as</button>" : '<span class="hint">' + esc(x.why_not) + "</span>") + "</td></tr>";
    }).join("");
  }
  $("va-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(find, 300); });
  $("va-rows").addEventListener("click", async function (e) {
    const b = e.target.closest("[data-id]"); if (!b) return;
    const r = await S.api("/api/v1/view-as/start", { method: "POST", json: { user_id: b.getAttribute("data-id") } });
    if (!r.ok) { S.toast(S.message(r.body, "Could not open.")); return; }
    location.href = r.body.redirect;
  });
})();
