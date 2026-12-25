// CI (job "Page scripts"): every page script must use only names it defines or the browser has. A missing one stops that
// page in people's browsers; this catches it before it is deployed. window.School (static/js/app.js) is shared.
import globals from "globals";
export default [{
  files: ["**/*.js"],
  languageOptions: { ecmaVersion: 2022, sourceType: "script", globals: { ...globals.browser, School: "readonly" } },
  rules: { "no-undef": "error" },
}];
