(function () {
  "use strict";
  // The employee list over /api/v1/staff, as vist_lms's: search, status and job title, Profile %, and View opens the employee sheet.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const EYE = $("st-eye").innerHTML;
  let timer = null, items = [], roleNames = {};
  function ini(n) { const p = (n || "?").trim().split(/\s+/); return (((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "")).toUpperCase(); }
  function pc(p) {
    if (!p) return '<span class="sd-dim">-</span>';
    const t = p.percent >= 100 ? "ok" : p.percent >= 60 ? "mid" : "low";
    return '<div class="pc-cell" title="' + esc(p.missing.length ? "Missing: " + p.missing.join(", ") : "Everything is on file") + '"><span class="pc-meter ' + t + '"><i style="width:' + p.percent + '%"></i></span><b>' + p.percent + "%</b></div>";
  }
  function status(x) {
    return x.left_on ? '<span class="status-pill dropped">Left</span>' : !x.signs_in ? '<span class="status-pill">No sign-in</span>' :
      x.signed_in ? '<span class="status-pill active">Active</span>' : '<span class="status-pill pending" title="Has not signed in yet">New</span>';
  }
  function draw() {
    const job = $("sf-job").value;
    const rows = items.filter(function (x) { return !job || (x.designation || "") === job; });
    $("sf-count").textContent = rows.length ? rows.length + (rows.length === 1 ? " employee" : " employees") : "";
    $("sf-empty").hidden = rows.length > 0;
    $("sf-rows").innerHTML = rows.map(function (x) {
      const roles = x.roles.map(function (r) { return roleNames[r] || r; }).concat(x.office_roles || []).join(", ") || (x.signs_in ? "No role yet" : "Support staff");
      return '<tr data-href="/staff/' + x.id + '" tabindex="0"><td class="sd-who"><div><span class="sd-avatar" data-tone="' + (x.code.length % 8) + '">' + esc(ini(x.name)) + '</span><span class="sd-name"><strong><a href="/staff/' + x.id + '">' + esc(x.name) +
        "</a></strong><small>" + esc(x.code + (x.joined_on ? " · joined " + S.dates.dmy(x.joined_on) : "")) + "</small></span></div></td>" +
        '<td class="sd-prog"><div><strong>' + esc(x.designation || "-") + "</strong><small>" + esc((roles === x.designation ? "" : roles) + (x.parent_too ? (roles === x.designation ? "" : " · ") + "also a parent" : "")) + "</small></div></td>" +
        '<td class="sd-contact">' + (x.mobile ? '<a href="tel:' + esc(x.mobile) + '">' + esc(S.phone(x.mobile)) + "</a>" : '<span class="sd-dim">-</span>') + "</td>" +
        '<td class="sd-status">' + status(x) + "</td><td class=\"sd-pc\">" + pc(x.profile) + "</td>" +
        '<td class="sd-act"><a class="sd-view" href="/staff/' + x.id + '" data-sheet="1" tabindex="-1">' + EYE + "View</a></td></tr>";
    }).join("");
  }
  async function load() {
    const r = await S.api("/api/v1/staff?show=" + $("sf-status").value + "&q=" + encodeURIComponent($("sf-q").value.trim()));
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the employees.")); return; }
    const b = r.body;
    items = b.items; roleNames = b.roles;
    $("sf-add").hidden = !b.can_add;
    $("sf-status").options[0].textContent = "Working (" + b.counts.active + ")"; $("sf-status").options[1].textContent = "Left (" + b.counts.left + ")";
    const keep = $("sf-job").value;
    const jobs = Array.from(new Set(items.map(function (x) { return x.designation; }).filter(Boolean))).sort();
    $("sf-job").innerHTML = '<option value="">All job titles</option>' + jobs.map(function (j) { return '<option value="' + esc(j) + '">' + esc(j) + "</option>"; }).join("");
    if (jobs.indexOf(keep) >= 0) $("sf-job").value = keep;
    draw();
  }
  function view(href) { if (S.sheet) S.sheet.open(href, load); else location.href = href; }
  $("sf-status").addEventListener("change", load);
  $("sf-job").addEventListener("change", draw);
  $("sf-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 250); });
  $("sf-add").addEventListener("click", function (e) { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); view("/staff/new"); });
  $("sf-rows").addEventListener("click", function (e) {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
    const a = e.target.closest("a");
    if (a && !a.closest(".sd-name") && !a.hasAttribute("data-sheet")) return;
    const tr = e.target.closest("tr[data-href]"); if (!tr) return;
    e.preventDefault(); view(tr.getAttribute("data-href"));
  });
  $("sf-rows").addEventListener("keydown", function (e) { const tr = e.target.closest("tr[data-href]"); if (tr && e.key === "Enter") view(tr.getAttribute("data-href")); });
  load();
})();
