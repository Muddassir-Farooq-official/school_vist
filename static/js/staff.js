(function () {
  "use strict";
  // The staff list over /api/v1/staff.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let show = "active", timer = null;
  function ini(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  async function load() {
    const r = await S.api("/api/v1/staff?show=" + show + "&q=" + encodeURIComponent($("sf-q").value.trim()));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the staff.")); return; }
    const b = r.body;
    $("sf-add").hidden = !b.can_add;
    $("sf-show").innerHTML = [["active", "Working", b.counts.active], ["left", "Left", b.counts.left]].map(function (t) {
      return '<button type="button" role="tab" data-show="' + t[0] + '" aria-selected="' + (t[0] === show) + '">' + t[1] + " <span>" + t[2] + "</span></button>";
    }).join("");
    $("sf-count").textContent = b.items.length ? b.items.length + (b.items.length === 1 ? " person" : " people") : "";
    $("sf-empty").hidden = b.items.length > 0;
    $("sf-rows").innerHTML = b.items.map(function (x) {
      return '<tr data-href="/staff/' + x.id + '" tabindex="0"><td class="sd-who"><div><span class="sd-avatar sm">' + esc(ini(x.name)) + '</span><span class="sd-name"><strong><a href="/staff/' + x.id + '">' + esc(x.name) +
        "</a></strong><small>" + esc(x.code) + "</small></span></div></td>" +
        '<td class="sd-prog"><div><strong>' + esc(x.designation || "-") + "</strong><small>" + (x.joined_on ? "Joined " + esc(S.dates.dmy(x.joined_on)) : "") + "</small></div></td>" +
        "<td>" + (x.roles.map(function (r) { return esc(b.roles[r]); }).join(", ") || '<span class="sd-dim">Support staff</span>') + (x.parent_too ? ' <small class="sd-dim">· parent</small>' : "") + "</td>" +
        '<td class="sd-session">' + esc(x.campus || "-") + '</td><td class="sd-contact">' + (x.mobile ? '<a href="tel:' + esc(x.mobile) + '">' + esc(S.phone(x.mobile)) + "</a>" : "-") + "</td>" +
        '<td class="sd-status">' + (x.left_on ? '<span class="status-pill dropped">Left ' + esc(S.dates.dmy(x.left_on)) + "</span>" :
          !x.signs_in ? '<span class="status-pill">No sign-in</span>' : x.signed_in ? '<span class="status-pill active">Signed in</span>' : '<span class="status-pill pending">Not yet</span>') + "</td></tr>";
    }).join("");
  }
  $("sf-show").addEventListener("click", function (e) { const b = e.target.closest("[data-show]"); if (b) { show = b.getAttribute("data-show"); load(); } });
  $("sf-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 250); });
  $("sf-rows").addEventListener("click", function (e) { const tr = e.target.closest("tr[data-href]"); if (tr && !e.target.closest("a")) location.href = tr.getAttribute("data-href"); });
  $("sf-rows").addEventListener("keydown", function (e) { const tr = e.target.closest("tr[data-href]"); if (tr && e.key === "Enter") location.href = tr.getAttribute("data-href"); });
  load();
})();
