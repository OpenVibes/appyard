// Runs before the page is drawn, so it never flashes the wrong colours. "system" follows the device.
(function () {
  var dark = matchMedia("(prefers-color-scheme: dark)");
  function get() { try { return localStorage.getItem("theme") || "system"; } catch (e) { return "system"; } }
  function apply() {
    var t = get(), on = t === "system" ? (dark.matches ? "dark" : "light") : t;
    document.documentElement.dataset.theme = on;
    var m = document.querySelector("meta[name=theme-color]");
    if (m) m.content = on === "dark" ? "#131215" : "#FFFFFF";
  }
  window.appTheme = { get: get, set: function (t) { try { localStorage.setItem("theme", t); } catch (e) { /* private window */ } apply(); } };
  dark.addEventListener("change", apply);
  apply();
})();
