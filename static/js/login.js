(function () {
  "use strict";
  const S = window.School;
  const form = document.getElementById("login-form");
  const err = document.getElementById("login-error");
  const btn = document.getElementById("login-btn");
  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    S.showError(err, "");
    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;
    if (!username || !password) { S.showError(err, "Type your username and password."); return; }
    btn.disabled = true;
    const r = await S.api("/api/v1/auth/login", { method: "POST", json: { username: username, password: password } });
    btn.disabled = false;
    if (!r.ok) { S.showError(err, S.message(r.body, "Could not sign in.")); return; }
    const next = new URLSearchParams(location.search).get("next");
    location.href = r.body.must_change_password ? "/account/password" : (next && next.charAt(0) === "/" && next.charAt(1) !== "/" ? next : "/");
  });
})();
