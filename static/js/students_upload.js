(function () {
  "use strict";
  // Upload existing students: check every row first, then save them all; print the parents' first passwords by class.
  const S = window.School;
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { const d = document.createElement("div"); d.textContent = v == null ? "" : String(v); return d.innerHTML; };
  async function send(check) {
    const f = $("up-file").files[0];
    if (!f) { S.toast("Choose the filled file first."); return null; }
    const fd = new FormData(); fd.append("file", f); fd.append("check", check ? "true" : "false");
    $("up-check").disabled = $("up-save").disabled = true;
    let r; try { r = await fetch("/api/v1/students/upload", { method: "POST", body: fd, credentials: "same-origin" }); } catch (e) { S.toast("No connection."); return null; }
    finally { $("up-check").disabled = $("up-save").disabled = false; }
    const body = await r.json().catch(function () { return null; });
    if (!r.ok) { S.toast(S.message(body, "The file was not accepted.")); return null; }
    return body;
  }
  function report(b) {
    $("up-report").hidden = false;
    const bad = b.problems.length;
    $("up-title").textContent = bad ? bad + (bad === 1 ? " row needs fixing" : " rows need fixing") : (b.saved ? b.good + " students saved" : "All " + b.good + " rows are right");
    $("up-text").textContent = bad ? "Fix these rows in the file and check it again. Nothing has been saved." :
      (b.saved ? "" : b.good + " students in " + b.classes.length + " sections; " + b.new_families + " new families. Saving makes the parents' sign-ins.");
    $("up-problems-box").hidden = !bad;
    $("up-problems").innerHTML = b.problems.map(function (p) {
      return '<tr><td data-label="Row">' + p.row + '</td><td data-label="Student">' + esc([p.admission_no, p.name].filter(Boolean).join(" ")) + "</td>" +
        '<td data-label="To fix">' + p.problems.map(esc).join("<br>") + "</td></tr>";
    }).join("");
    $("up-classes-box").hidden = !!bad;
    $("up-classes").innerHTML = b.classes.map(function (c) { return "<tr><td>" + esc(c.section) + "</td><td>" + c.students + "</td></tr>"; }).join("");
    $("up-save").hidden = !!bad || b.saved;
  }
  function logins(list) {
    const by = {};
    list.forEach(function (l) { (by[l["class"]] = by[l["class"]] || []).push(l); });
    $("up-pages").innerHTML = Object.keys(by).map(function (k) {
      return '<article class="card print-page"><h2>' + esc(k) + ': sign-ins</h2><div class="table-wrap"><table class="table"><thead><tr><th>Student</th><th>For</th><th>Username</th><th>First password</th></tr></thead><tbody>' +
        by[k].map(function (l) {
          return "<tr><td>" + esc(l.student) + "</td><td>" + esc(l.who) + '</td><td class="mono">' + esc(l.username) + '</td><td class="mono">' +
            (l.password ? esc(l.password) : '<span class="hint">has a sign-in already</span>') + "</td></tr>";
        }).join("") + "</tbody></table></div></article>";
    }).join("") || '<p class="hint">No new sign-ins were needed.</p>';
    $("up-logins").hidden = false;
  }
  $("up-file").addEventListener("change", function () { $("up-report").hidden = true; });
  $("up-check").addEventListener("click", async function () { const b = await send(true); if (b) report(b); });
  $("up-save").addEventListener("click", async function () {
    const b = await send(false); if (!b) return;
    report(b);
    if (b.saved) { $("up-start").hidden = true; logins(b.logins || []); S.toast(b.good + " students saved."); }
  });
  $("up-print").addEventListener("click", function () { window.print(); });
})();
