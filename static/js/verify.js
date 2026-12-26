(function () {
  "use strict";
  // Public: is this certificate genuine? Opened from the certificate's QR code.
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  const code = $("vf").getAttribute("data-code");
  fetch("/api/v1/verify/" + encodeURIComponent(code), { headers: { Accept: "application/json" } }).then(function (r) { return r.json().then(function (b) { return [r.ok, b]; }); })
    .then(function (x) {
      const ok = x[0], b = x[1];
      if (!ok) { $("vf-result").innerHTML = '<p class="error">' + esc((b.error && b.error.message) || "Could not check now.") + "</p>"; return; }
      if (b.school) $("vf-school").textContent = b.school;
      if (b.logo) { $("vf-logo").src = "/school-logo"; $("vf-logo").hidden = false; }
      if (!b.genuine) { $("vf-result").innerHTML = '<p class="verify-bad">This certificate was not issued by this school.</p><p class="hint">Check the address on the certificate, or ask the school.</p>'; return; }
      const rows = [["Certificate", b.kind], ["Serial no.", b.serial], ["Issued on", b.issued_on], ["Name", b.name], ["Father's name", b.father_name],
        ["Admission no.", b.admission_no], ["Class", b["class"]]].concat(b.left_on ? [["Left the school", b.left_on]] : []);
      $("vf-result").innerHTML = '<p class="verify-ok">Genuine: issued by this school</p><dl class="cert-table">' +
        rows.map(function (r) { return "<dt>" + esc(r[0]) + "</dt><dd>" + esc(r[1] || "-") + "</dd>"; }).join("") + "</dl>" +
        '<p class="hint">Check that these details match the paper certificate.</p>';
    }).catch(function () { $("vf-result").innerHTML = '<p class="error">No connection. Try again.</p>'; });
})();
