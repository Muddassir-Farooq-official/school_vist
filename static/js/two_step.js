(function () {
  "use strict";
  const S = window.School;
  const begin = document.getElementById("ts-begin");
  if (!begin) return;
  begin.addEventListener("click", async function () {
    begin.disabled = true;
    const r = await S.api("/api/v1/auth/two-factor/setup", { method: "POST" });
    begin.disabled = false;
    if (!r.ok) { S.showError(document.getElementById("ts-error"), S.message(r.body)); return; }
    document.getElementById("ts-qr").innerHTML = r.body.qr_svg;          // made by the server from our own key; no script in it
    document.getElementById("ts-secret").textContent = r.body.secret;
    document.getElementById("ts-start").hidden = true;
    document.getElementById("ts-scan").hidden = false;
    document.getElementById("ts-code").focus();
  });
  document.getElementById("ts-enable").addEventListener("click", async function () {
    const err = document.getElementById("ts-code-error");
    S.showError(err, "");
    const r = await S.api("/api/v1/auth/two-factor/enable", { method: "POST", json: { code: document.getElementById("ts-code").value } });
    if (!r.ok) { S.showError(err, S.message(r.body, "That code is not right.")); return; }
    S.toast("Two-step sign-in is on.");
    setTimeout(function () { location.href = "/home"; }, 800);
  });
})();
