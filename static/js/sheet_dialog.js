(function () {
  "use strict";
  // A record (a student, an employee) opened over its list in vist_lms's sheet dialog: the record page runs inside, with ?embed=1.
  //   School.sheet.open(href, onChanged)    phones and old browsers go to the full page instead
  const dlg = document.getElementById("student-sheet"), frame = document.getElementById("student-sheet-frame");
  if (!dlg || !frame) return;
  let changed = false, after = null;
  function open(href, onChanged) {
    if (!dlg.showModal || window.matchMedia("(max-width: 640px)").matches) { location.href = href; return; }     // phones: the full page
    changed = false; after = onChanged || null;
    const at = href.indexOf("#"), path = at >= 0 ? href.slice(0, at) : href, hash = at >= 0 ? href.slice(at) : "";
    frame.src = path + (path.indexOf("?") >= 0 ? "&" : "?") + "embed=1" + hash;
    dlg.showModal();
  }
  dlg.addEventListener("close", function () { frame.src = "about:blank"; if (changed && after) after(); });
  dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
  window.addEventListener("message", function (e) {
    if (e.origin !== location.origin || !e.data || typeof e.data !== "object") return;
    if (e.data.type === "student-sheet:changed") changed = true;
    if (e.data.type === "student-sheet:close") { changed = changed || !!e.data.changed; dlg.close(); }
  });
  window.School.sheet = { open: open };
})();
