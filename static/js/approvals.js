(function () {
  "use strict";
  // Approvals over /api/v1/fees/approvals: approve or turn down letting fines and charges off.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const rs = function (n) { return "Rs " + Number(n || 0).toLocaleString("en-PK"); };
  async function load() {
    const r = await S.api("/api/v1/fees/approvals");
    if (!r.ok) { S.toast(S.message(r.body, "Could not load.")); return; }
    $("apv-count").textContent = r.body.count ? r.body.count + " waiting" : "";
    $("apv-empty").hidden = r.body.count > 0;
    $("apv-rows").innerHTML = r.body.items.map(function (x) {
      return '<tr><td class="sd-who"><div class="sd-name"><strong>' + esc(x.student) + "</strong><small>" + esc(x.admission_no) + "</small></div></td>" +
        (x.type === "refund" ? "<td><b>Refund: " + esc(x.kind_label) + '</b><small class="hint fc-sub">' + esc([x.how_label, "Why: " + x.reason, x.reference].filter(Boolean).join(" · ")) + "</small></td>"
          : "<td><b>Let off: " + esc(x.name) + '</b><small class="hint fc-sub">' + esc(["Why: " + x.let_off_reason, x.note, x.status_label].filter(Boolean).join(" · ")) + "</small></td>") +
        '<td class="num">' + rs(x.amount) + "</td><td>" + esc(x.asked_by) + '</td><td class="sd-act"><button type="button" class="role-btn small-btn" data-ok="' + x.id + '" data-type="' + x.type + '">Approve</button> ' +
        '<button type="button" class="btn small" data-no="' + x.id + '" data-type="' + x.type + '">Turn down</button></td></tr>';
    }).join("");
  }
  $("apv-rows").addEventListener("click", async function (e) {
    const ok = e.target.closest("[data-ok]"), no = e.target.closest("[data-no]");
    if (!ok && !no) return;
    let note = "";
    if (no) { note = (window.prompt("Why is it turned down?") || "").trim(); if (note.length < 3) return; }
    const b = ok || no, path = b.getAttribute("data-type") === "refund" ? "refunds/" : "charges/";
    const r = await S.api("/api/v1/fees/approvals/" + path + b.getAttribute(ok ? "data-ok" : "data-no"), { method: "POST", json: { approve: !!ok, note: note } });
    if (!r.ok) { S.toast(S.message(r.body, "Not done.")); return; }
    S.toast(ok ? "Approved." : "Turned down."); load();
  });
  load();
})();
