(function () {
  "use strict";
  const S = window.School;
  const form = document.getElementById("login-form");
  const err = document.getElementById("login-error");
  const btn = document.getElementById("login-btn");
  const codeForm = document.getElementById("code-form");
  const codeErr = document.getElementById("code-error");
  const codeBtn = document.getElementById("code-btn");

  const pw = document.getElementById("password"), toggle = document.getElementById("pw-toggle");
  toggle.addEventListener("click", function () {
    const show = pw.type === "password";
    pw.type = show ? "text" : "password"; toggle.textContent = show ? "Hide" : "Show"; toggle.setAttribute("aria-pressed", String(show)); pw.focus();
  });
  function busy(b, on) { b.disabled = on; b.setAttribute("aria-busy", String(on)); }

  function done(me) {
    const next = new URLSearchParams(location.search).get("next");
    if (me.must_change_password) { location.href = "/account/password"; return; }
    if (me.two_factor_setup_required) { location.href = "/account/two-step"; return; }
    location.href = next && next.charAt(0) === "/" && next.charAt(1) !== "/" ? next : "/";
  }
  form.addEventListener("submit", async function (e) {
    e.preventDefault();
    S.showError(err, "");
    const username = document.getElementById("username").value.trim();
    const password = document.getElementById("password").value;
    if (!username || !password) { S.showError(err, "Type your username and password."); return; }
    busy(btn, true);
    const r = await S.api("/api/v1/auth/login", { method: "POST", json: { username: username, password: password } });
    busy(btn, false);
    if (!r.ok) { S.showError(err, S.message(r.body, "Could not sign in.")); return; }
    if (r.body.two_factor_required) { form.hidden = true; codeForm.hidden = false; document.getElementById("code").focus(); return; }
    done(r.body);
  });
  codeForm.addEventListener("submit", async function (e) {
    e.preventDefault();
    S.showError(codeErr, "");
    busy(codeBtn, true);
    const r = await S.api("/api/v1/auth/two-factor/verify", { method: "POST", json: { code: document.getElementById("code").value } });
    busy(codeBtn, false);
    if (!r.ok) {
      if (r.status === 401) { codeForm.hidden = true; form.hidden = false; S.showError(err, S.message(r.body)); return; }
      S.showError(codeErr, S.message(r.body, "That code is not right.")); return;
    }
    done(r.body);
  });
})();
