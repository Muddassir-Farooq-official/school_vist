(function () {
  "use strict";
  // Applicants: search, filters and the steps (inquiry, form complete, tested, admitted, closed) over /api/v1/admissions.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  let opts = null, page = 1, step = "", timer = null;
  const SIZE = 50;

  function fill(sel, items, first) {
    sel.innerHTML = (first ? '<option value="">' + esc(first) + "</option>" : "") +
      items.map(function (i) { return '<option value="' + esc(i.id) + '">' + esc(i.name) + "</option>"; }).join("");
  }
  function drawSteps(counts) {
    const keys = [""].concat(Object.keys(opts.steps));
    $("ad-steps").innerHTML = keys.map(function (k) {
      const n = k ? (counts[k] || 0) : Object.keys(counts).reduce(function (t, x) { return t + counts[x]; }, 0);
      return '<button type="button" role="tab" data-step="' + k + '" aria-selected="' + (k === step) + '">' + esc(k ? opts.steps[k] : "All") + " <span>" + n + "</span></button>";
    }).join("");
  }
  async function load() {
    const p = new URLSearchParams({ q: $("ad-q").value.trim(), step: step, page: String(page), size: String(SIZE) });
    ["session", "class", "campus"].forEach(function (k) { if ($("ad-" + k).value) p.set(k + "_id", $("ad-" + k).value); });
    const r = await S.api("/api/v1/admissions/applicants?" + p.toString());
    if (!r.ok) { S.toast(S.message(r.body, "Could not load the applicants.")); return; }
    drawSteps(r.body.counts);
    $("ad-count").textContent = r.body.total === 0 ? "" : r.body.total + (r.body.total === 1 ? " applicant" : " applicants");
    $("ad-empty").hidden = r.body.total > 0;
    const STEP = { INQUIRY: "", FORM: "cancelled", TESTED: "pending", ADMITTED: "active", CLOSED: "dropped" };
    $("ad-rows").innerHTML = r.body.items.map(function (a) {
      const p = (a.full_name || "?").trim().split(/\s+/), ini = ((p[0] || "")[0] || "") + (p.length > 1 ? p[p.length - 1][0] : "");
      return '<tr data-href="/admissions/' + a.id + '" tabindex="0">' +
        '<td class="sd-who"><div><span class="sd-avatar sm">' + esc(ini.toUpperCase()) + '</span><span class="sd-name"><strong><a href="/admissions/' + a.id + '">' + esc(a.full_name) + "</a></strong><small>" + esc(a.application_no) + "</small></span></div></td>" +
        '<td class="sd-prog"><div><strong>' + esc(a["class"] + (a.group ? " " + a.group : "")) + "</strong><small>" + esc(a.session) + "</small></div></td>" +
        '<td class="sd-father">' + esc(a.father_name || "-") + '</td><td class="sd-session">' + esc(a.campus) + "</td>" +
        '<td class="sd-contact">' + (a.mobile ? '<a href="tel:' + esc(a.mobile) + '">' + esc(S.phone(a.mobile)) + "</a>" : "-") + "</td>" +
        '<td class="sd-status"><span class="status-pill ' + (STEP[a.step] || "") + '">' + esc(opts.steps[a.step]) + "</span></td></tr>";
    }).join("");
    $("ad-prev").disabled = page <= 1; $("ad-next").disabled = page * SIZE >= r.body.total;
    $("ad-prev").parentNode.hidden = r.body.total <= SIZE;
  }
  function again() { page = 1; load(); }
  $("ad-steps").addEventListener("click", function (e) { const b = e.target.closest("[data-step]"); if (!b) return; step = b.getAttribute("data-step"); again(); });
  $("ad-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(again, 300); });
  ["ad-session", "ad-class", "ad-campus"].forEach(function (id) { $(id).addEventListener("change", again); });
  $("ad-rows").addEventListener("click", function (e) { if (e.target.closest("a")) return; const tr = e.target.closest("tr[data-href]"); if (tr) location.href = tr.getAttribute("data-href"); });
  $("ad-rows").addEventListener("keydown", function (e) { const tr = e.target.closest("tr[data-href]"); if (tr && e.key === "Enter") location.href = tr.getAttribute("data-href"); });
  $("ad-prev").addEventListener("click", function () { page -= 1; load(); });
  $("ad-next").addEventListener("click", function () { page += 1; load(); });

  (async function start() {
    const r = await S.api("/api/v1/admissions/options");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    opts = r.body;
    fill($("ad-session"), opts.sessions, opts.sessions.length > 1 ? "Both" : null);
    fill($("ad-class"), opts.classes, "Every class");
    fill($("ad-campus"), opts.campuses, opts.campuses.length > 1 ? "Every campus" : null);
    $("ad-settings-link").hidden = !opts.admin;
    $("ad-merit-link").hidden = !opts.classes.some(function (c) { return c.merit; });
    const want = new URLSearchParams(location.search).get("step");
    if (want && opts.steps[want]) step = want;
    load();
  })();
})();
