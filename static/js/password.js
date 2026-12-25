(function () {
  "use strict";
  const S = window.School;
  const form = document.getElementById("pw-form");
  const err = document.getElementById("pw-error");
  const btn = document.getElementById("pw-btn");
  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    S.showError(err, "");
    const current = document.getElementById("pw-current").value;
    const fresh = document.getElementById("pw-new").value;
    if (fresh !== document.getElementById("pw-again").value) { S.showError(err, "The two new passwords are not the same."); return; }
    btn.disabled = true;
    const r = await S.api("/api/v1/auth/change-password", { method: "POST", json: { current_password: current, new_password: fresh } });
    btn.disabled = false;
    if (!r.ok) { S.showError(err, S.message(r.body, "Not changed.")); return; }
    S.toast("Your password is changed.");
    setTimeout(function () { location.href = "/home"; }, 700);
  });
})();
