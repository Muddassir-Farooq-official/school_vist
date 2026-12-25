(function () {
  "use strict";
  // Board results (BISE / FBISE, classes 9 to 12): one exam and year at a time, a summary, every student's result,
  // entering or correcting one by hand, and checking then saving the board's result file (CSV).
  // API: /api/v1/school/board-results (rules, list, PUT one, DELETE, /upload)
  const VA = window.VistAdmin;
  const API = "/api/v1/school/board-results";
  const $ = function (id) { return document.getElementById(id); };
  const esc = function (v) { return VA.escapeHtml(v == null ? "" : String(v)); };
  const err = function (b, fb) { return (b && b.error && b.error.message) || fb; };
  const RESULT = { PASS: ["Passed", "ok"], FAIL: ["Failed", "bad"], ABSENT: ["Absent", "none"] };
  let rules = null, data = null, editing = null, student = null, checked = null;

  function pill(t, k) { return '<span class="ab-pill ' + k + '">' + esc(t) + "</span>"; }
  function examLabel(code) { const e = (rules.exams || []).find(function (x) { return x.code === code; }); return e ? e.label + " (" + e.class + ")" : code; }

  async function start() {
    const [r, p] = await Promise.all([VA.fetchJson(API + "/rules"), VA.fetchJson("/api/v1/programs?active_only=true", { quiet: true })]);
    if (!r.ok) return;
    rules = r.body;
    $("br-exam").innerHTML = rules.exams.map(function (e) { return '<option value="' + e.code + '">' + esc(e.label + " \u00b7 " + e.class) + "</option>"; }).join("");
    $("br-year").value = new Date().getFullYear();
    if (p.ok) {
      p.body.forEach(function (x) { const o = document.createElement("option"); o.value = x.id; o.textContent = x.name; $("br-program").appendChild(o); });
    }
    load();
  }

  async function load() {
    const q = new URLSearchParams({ exam: $("br-exam").value, year: $("br-year").value });
    if ($("br-program").value) q.set("program_id", $("br-program").value);
    const r = await VA.fetchJson(API + "?" + q.toString());
    if (!r.ok) { $("br-tbody").innerHTML = '<tr><td colspan="9" class="cc-meta">' + esc(err(r.body, "Could not load the results.")) + "</td></tr>"; return; }
    data = r.body;
    drawSummary();
    drawRows();
  }

  function drawSummary() {
    const s = data.summary;
    $("br-appeared").textContent = s.appeared;
    $("br-passed").textContent = s.passed;
    $("br-passpct").textContent = s.appeared ? s.pass_pct + "%" : "\u2014";
    $("br-avg").textContent = s.appeared ? s.average_pct + "%" : "\u2014";
    $("br-absent").textContent = s.absent;
    $("br-summary").hidden = !s.appeared;
    $("br-grades").innerHTML = Object.keys(s.grades).map(function (g) { return "<li><b>" + esc(g) + "</b>: " + s.grades[g] + "</li>"; }).join("") +
      "<li><b>Failed</b>: " + s.failed + "</li>";
    $("br-top").innerHTML = s.top.map(function (t) { return "<li>" + esc(t.name) + " (" + esc(t.roll_no) + ") \u00b7 " + t.percentage + "% \u00b7 " + esc(t.grade) + "</li>"; }).join("") ||
      '<li class="cc-meta">Nobody has passed yet.</li>';
    $("br-subjects").innerHTML = s.subjects.map(function (x) {
      return "<tr><td>" + esc(x.name) + "</td><td>" + x.appeared + (x.absent ? ' <small class="cc-meta">(' + x.absent + " absent)</small>" : "") + "</td><td>" + x.passed + "</td><td>" + (x.pass_pct < 60 ? "<b>" + x.pass_pct + "%</b>" : x.pass_pct + "%") +
        "</td><td>" + x.average_pct + "%</td></tr>";
    }).join("");
  }

  function drawRows() {
    const q = $("br-q").value.trim().toLowerCase();
    const st = $("br-status").value;
    const rows = data.items.filter(function (i) {
      return (!st || i.status === st) && (!q || (i.name || "").toLowerCase().indexOf(q) >= 0 || (i.roll_no || "").toLowerCase().indexOf(q) >= 0);
    });
    $("br-count").textContent = data.items.length ? rows.length + " of " + data.items.length + " students \u00b7 " + examLabel(data.exam) + " " + data.year
      : "No results yet for " + examLabel(data.exam) + " " + data.year + ". Upload the board's file below, or enter them one by one.";
    let pos = 0;
    $("br-tbody").innerHTML = rows.map(function (i) {
      const res = RESULT[i.status] || [i.status, "none"];
      const n = i.status === "PASS" ? ++pos : "";
      const failed = i.subjects.filter(function (x) { return !x.passed; }).map(function (x) { return x.name; });
      return "<tr><td>" + n + "</td><td>" + esc(i.roll_no) + "</td><td>" + esc(i.name) + (failed.length && i.status === "FAIL" ? '<br><small class="cc-meta">Failed in: ' + esc(failed.join(", ")) + "</small>" : "") +
        "</td><td>" + esc(i.board_roll_no || "\u2014") + "</td><td>" + i.total_obtained + " / " + i.total_max + "</td><td>" + i.percentage + "</td><td>" + esc(i.grade || "\u2014") +
        "</td><td>" + pill(res[0], res[1]) + '</td><td><button type="button" class="role-btn secondary-btn small-btn" data-edit="' + esc(i.id) + '">Edit</button></td></tr>';
    }).join("") || '<tr><td colspan="9" class="cc-meta">Nothing to show.</td></tr>';
  }

  // ------------------------------------------------------------------ one student by hand
  function subjectRow(x) {
    x = x || { name: "", obtained: "", max: 100 };
    const absent = x.obtained === null;
    return '<tr><td><input class="text-input" data-k="name" maxlength="60" value="' + esc(x.name) + '" aria-label="Subject"></td>' +
      '<td><input class="text-input small-num" type="number" min="0" data-k="obtained" value="' + esc(absent ? "" : x.obtained) + '"' + (absent ? " disabled" : "") + ' aria-label="Obtained"></td>' +
      '<td><input class="text-input small-num" type="number" min="1" data-k="max" value="' + esc(x.max) + '" aria-label="Out of"></td>' +
      '<td><input type="checkbox" data-k="absent"' + (absent ? " checked" : "") + ' aria-label="Absent"></td>' +
      '<td><button type="button" class="role-btn secondary-btn small-btn" data-remove>Remove</button></td></tr>';
  }
  function readSubjects() {
    return Array.prototype.map.call($("br-m-subjects").querySelectorAll("tr"), function (tr) {
      const g = function (k) { return tr.querySelector('[data-k="' + k + '"]'); };
      const absent = g("absent").checked;
      return { name: g("name").value.trim(), obtained: absent ? null : (g("obtained").value === "" ? NaN : Number(g("obtained").value)), max: Number(g("max").value) };
    }).filter(function (x) { return x.name; });
  }
  function calc() {
    const s = readSubjects();
    if (!s.length) { $("br-m-calc").textContent = ""; return; }
    const pass = rules.pass_pct;
    let total = 0, max = 0, failed = [];
    s.forEach(function (x) { max += x.max || 0; if (x.obtained != null && !isNaN(x.obtained)) total += x.obtained; if (x.obtained == null || isNaN(x.obtained) || x.obtained * 100 < pass * x.max) failed.push(x.name); });
    const pct = max ? Math.round(total * 10000 / max) / 100 : 0;
    $("br-m-calc").textContent = total + " / " + max + " = " + pct + "%" + (failed.length ? " \u00b7 below " + pass + "% in " + failed.join(", ") : " \u00b7 every subject passed");
  }
  function openModal(item) {
    editing = item || null;
    student = item ? { id: item.student_id, name: item.name, roll: item.roll_no } : null;
    $("br-m-title").textContent = (item ? "Correct " : "Enter ") + examLabel($("br-exam").value) + " " + $("br-year").value;
    $("br-m-student").value = item ? item.roll_no : ""; $("br-m-student").disabled = !!item;
    $("br-m-who").textContent = item ? item.name : "";
    $("br-m-roll").value = item ? item.board_roll_no : ""; $("br-m-board").value = item ? item.board : $("br-board").value;
    $("br-m-remarks").value = item ? item.remarks : "";
    $("br-m-subjects").innerHTML = (item ? item.subjects : [null, null, null]).map(subjectRow).join("");
    $("br-m-delete").hidden = !item;
    $("br-m-error").hidden = true;
    calc();
    $("br-modal").showModal();
  }
  async function findStudent() {
    const v = $("br-m-student").value.trim();
    student = null; $("br-m-who").textContent = "";
    if (!v) return;
    const r = await VA.fetchJson("/api/v1/students?" + new URLSearchParams({ q: v, page_size: "5" }).toString(), { quiet: true });
    const hit = r.ok && (r.body.items || []).find(function (s) { return s.roll_number === v || (s.reg_number || "") === v; });
    if (!hit) { $("br-m-who").textContent = "No student with this roll number."; return; }
    student = { id: hit.id, name: (hit.first_name + " " + (hit.last_name || "")).trim(), roll: hit.roll_number };
    $("br-m-who").textContent = student.name;
  }
  async function saveModal() {
    $("br-m-error").hidden = true;
    if (!student) { await findStudent(); }
    if (!student) { $("br-m-error").textContent = "Type the student's roll number."; $("br-m-error").hidden = false; return; }
    const subjects = readSubjects();
    if (subjects.some(function (x) { return x.obtained !== null && isNaN(x.obtained); })) {
      $("br-m-error").textContent = "Type the marks of every subject, or tick Absent."; $("br-m-error").hidden = false; return;
    }
    const r = await VA.fetchJson(API, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
      student_id: student.id, exam: $("br-exam").value, year: Number($("br-year").value), board: $("br-m-board").value.trim(),
      board_roll_no: $("br-m-roll").value.trim(), subjects: subjects, remarks: $("br-m-remarks").value.trim() }) });
    if (!r.ok) { $("br-m-error").textContent = err(r.body, "Not saved."); $("br-m-error").hidden = false; return; }
    $("br-modal").close();
    VA.toast("Saved: " + (RESULT[r.body.status] || [r.body.status])[0] + ", " + r.body.percentage + "%.");
    load();
  }

  // ------------------------------------------------------------------ the board's file
  async function upload(save) {
    const f = $("br-file").files[0];
    $("br-up-error").hidden = true;
    if (!f) { $("br-up-error").textContent = "Choose the CSV file first."; $("br-up-error").hidden = false; return; }
    const fd = new FormData();
    fd.append("file", f); fd.append("exam", $("br-exam").value); fd.append("year", $("br-year").value); fd.append("board", $("br-board").value.trim());
    fd.append("save", save ? "true" : "false");
    const r = await VA.fetchJson(API + "/upload", { method: "POST", body: fd });
    if (!r.ok) {
      const list = (r.body && r.body.error && r.body.error.details && r.body.error.details.errors) || [];
      $("br-up-error").textContent = err(r.body, "The file could not be read.") + (list.length ? " " + list.slice(0, 5).map(function (e) { return "Line " + e.line + ": " + e.message; }).join("; ") : "");
      $("br-up-error").hidden = false; return;
    }
    const b = r.body;
    if (save) { VA.toast(b.saved + " results saved."); $("br-up-result").innerHTML = ""; $("br-file").value = ""; load(); return; }
    checked = b;
    const errors = b.errors.length ? '<div class="dash-alert error"><b>' + b.errors.length + " line(s) are wrong</b>, so this file can't be saved yet:<ul>" +
      b.errors.slice(0, 50).map(function (e) { return "<li>Line " + e.line + " (" + esc(e.roll_no) + "): " + esc(e.message) + "</li>"; }).join("") + "</ul></div>" : "";
    $("br-up-result").innerHTML = errors + '<p class="panel-hint">' + b.rows + " lines, " + b.students + " students in " + esc(examLabel($("br-exam").value)) + " " + esc($("br-year").value) + ".</p>" +
      '<div class="sd-table-wrap"><table class="dash-table"><thead><tr><th>Roll no.</th><th>Student</th><th>Subjects</th><th>Marks</th><th>%</th><th>Grade</th><th>Result</th></tr></thead><tbody>' +
      b.preview.map(function (p) { const res = RESULT[p.status] || [p.status, "none"];
        return "<tr><td>" + esc(p.roll_no) + "</td><td>" + esc(p.name) + "</td><td>" + p.subjects + "</td><td>" + p.total_obtained + " / " + p.total_max + "</td><td>" + p.percentage +
          "</td><td>" + esc(p.grade || "\u2014") + "</td><td>" + pill(res[0], res[1]) + "</td></tr>"; }).join("") + "</tbody></table></div>" +
      (b.errors.length ? "" : '<div class="decision-bar"><button type="button" class="role-btn" id="br-save-file">Save these ' + b.students + " results</button></div>");
  }
  function template() {
    const csv = "roll_no,board_roll_no,subject,obtained,max\r\n26001,412233,English,62,75\r\n26001,412233,Urdu,58,75\r\n26001,412233,Mathematics,ABS,75\r\n";
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "board-results-template.csv";
    document.body.appendChild(a); a.click(); a.remove();
  }

  ["br-exam", "br-year", "br-program"].forEach(function (id) { $(id).addEventListener("change", load); });
  $("br-q").addEventListener("input", function () { if (data) drawRows(); });
  $("br-status").addEventListener("change", function () { if (data) drawRows(); });
  $("br-add").addEventListener("click", function () { openModal(null); });
  $("br-tbody").addEventListener("click", function (e) {
    const b = e.target.closest("[data-edit]"); if (!b) return;
    openModal(data.items.find(function (i) { return i.id === b.getAttribute("data-edit"); }));
  });
  $("br-m-student").addEventListener("change", findStudent);
  $("br-m-addsub").addEventListener("click", function () { $("br-m-subjects").insertAdjacentHTML("beforeend", subjectRow(null)); });
  $("br-m-subjects").addEventListener("input", calc);
  $("br-m-subjects").addEventListener("change", function (e) {
    if (e.target.matches('[data-k="absent"]')) { const o = e.target.closest("tr").querySelector('[data-k="obtained"]'); o.disabled = e.target.checked; if (e.target.checked) o.value = ""; }
    calc();
  });
  $("br-m-subjects").addEventListener("click", function (e) { if (e.target.matches("[data-remove]")) { e.target.closest("tr").remove(); calc(); } });
  $("br-m-save").addEventListener("click", saveModal);
  $("br-m-cancel").addEventListener("click", function () { $("br-modal").close(); });
  $("br-m-delete").addEventListener("click", async function () {
    if (!editing || !(await VA.confirm("Remove " + editing.name + "'s " + examLabel(editing.exam) + " " + editing.year + " result?", "Remove"))) return;
    const r = await VA.fetchJson(API + "/" + editing.id, { method: "DELETE" });
    if (!r.ok) { $("br-m-error").textContent = err(r.body, "Not removed."); $("br-m-error").hidden = false; return; }
    $("br-modal").close(); VA.toast("Removed."); load();
  });
  $("br-template").addEventListener("click", template);
  $("br-check").addEventListener("click", function () { upload(false); });
  $("br-up-result").addEventListener("click", function (e) { if (e.target.id === "br-save-file" && checked) { e.target.disabled = true; upload(true); } });
  start();
})();
