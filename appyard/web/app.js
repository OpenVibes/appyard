import * as api from "./api.js";
import { $, h, oops, iconUrl } from "./ui.js";
import { signIn, firstRun, invite, reset } from "./pages/auth.js";
import { appsPage } from "./pages/apps.js";
import { appPage } from "./pages/app.js";
import { uploadPage } from "./pages/upload.js";
import { activityPage } from "./pages/activity.js";
import { adminPage } from "./pages/admin.js";
import { accountPage } from "./pages/account.js";

export const state = { me: null };
const admin = () => state.me?.admin;

const routes = [
  [/^#?\/?$/, () => appsPage()],
  [/^#\/app\/([\w.]+)$/, (m) => appPage(m[1])],
  [/^#\/upload$/, () => uploadPage(), true],
  [/^#\/activity$/, () => activityPage(), true],
  [/^#\/admin$/, () => adminPage(), true],
  [/^#\/account$/, () => accountPage()],
];

export function go(hash) { if (location.hash === hash) render(); else location.hash = hash; }

function topBar() {
  const at = location.hash || "#/";
  const link = (href, text) => h("a", { href, "aria-current": (href === "#/" ? /^#\/(app\/.*)?$/.test(at) : at === href) ? "page" : undefined }, text);
  $("#top").replaceChildren(h("div", { class: "bar" },
    h("a", { class: "brand", href: "#/", "aria-label": "AppYard" }, h("img", { src: "icon.svg", alt: "", width: 26, height: 26 }), h("span", {}, "AppYard")),
    h("nav", { "aria-label": "Main" }, link("#/", "Apps"),
      admin() ? [link("#/upload", "Upload"), link("#/activity", "Activity"), link("#/admin", "Admin")] : null),
    h("button", { class: "jump", onclick: palette }, "Jump to ", h("kbd", {}, "⌘K")),
    h("a", { class: "me", href: "#/account", title: "Your account", "aria-current": at === "#/account" ? "page" : undefined },
      (state.me.name || state.me.email)[0].toUpperCase())));
}

let seq = 0;
export async function render() {
  const mine = ++seq, main = $("#main"), hash = location.hash || "#/";
  const special = hash.match(/^#\/(invite|reset)\/([\w-]+)$/);
  try {
    if (special) { $("#top").replaceChildren(); return main.replaceChildren(special[1] === "invite" ? invite(special[2]) : reset(special[2])); }
    if (!state.me) state.me = await api.get("/me");
  } catch (e) {
    if (e.status !== 401) { main.replaceChildren(h("p", { class: "lonely" }, e.message)); return; }
    const s = await api.get("/auth/status").catch(() => ({ has_users: true }));
    $("#top").replaceChildren();
    return main.replaceChildren(s.has_users ? signIn(s.registration_open) : firstRun());
  }
  topBar();
  const r = routes.find(([re, , needAdmin]) => re.test(hash) && (!needAdmin || admin()));
  if (!r) return go("#/");
  try {
    const page = await r[1](hash.match(r[0]));
    if (mine !== seq) return;
    main.replaceChildren(page);
    main.focus({ preventScroll: true });
    scrollTo(0, 0);
  } catch (e) {
    if (mine !== seq || e.status === 401) return;
    main.replaceChildren(h("div", { class: "lonely" }, h("h1", {}, e.status === 404 ? "Not here" : "Something went wrong"), h("p", {}, e.message), h("a", { class: "btn", href: "#/" }, "Back to the apps")));
  }
}

// ⌘K: jump to an app or a page
async function palette() {
  if ($("dialog[open]")) return;
  const apps = await api.get("/apps").catch(() => []);
  const all = [...apps.map((a) => ({ label: a.label, sub: a.package, icon: iconUrl(a.icon_sha), hash: "#/app/" + a.package })),
    ...(admin() ? [["Upload", "#/upload"], ["Activity", "#/activity"], ["Admin", "#/admin"]] : []).map(([label, hash]) => ({ label, hash })),
    { label: "Account", hash: "#/account" }];
  let sel = 0, shown = all;
  const list = h("ul", { role: "listbox" });
  const input = h("input", { placeholder: "Jump to an app…", "aria-label": "Jump to", autocomplete: "off" });
  const d = h("dialog", { class: "dlg palette", "aria-label": "Jump" }, input, list);
  const draw = () => list.replaceChildren(...shown.map((x, i) => h("li", { role: "option", "aria-selected": String(i === sel), onclick: () => pick(i) },
    x.icon ? h("img", { src: x.icon, alt: "", width: 26, height: 26 }) : h("i"), h("span", {}, x.label), x.sub ? h("small", {}, x.sub) : null)));
  const pick = (i) => { if (shown[i]) { d.close(); go(shown[i].hash); } };
  input.addEventListener("input", () => { const q = input.value.toLowerCase(); shown = all.filter((x) => (x.label + " " + (x.sub || "")).toLowerCase().includes(q)); sel = 0; draw(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { sel = Math.min(sel + 1, shown.length - 1); draw(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); draw(); e.preventDefault(); }
    else if (e.key === "Enter") { pick(sel); e.preventDefault(); }
  });
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", (e) => e.target === d && d.close());
  document.body.append(d); draw(); d.showModal(); input.focus();
}
addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && state.me) { e.preventDefault(); palette(); } });
addEventListener("hashchange", render);
addEventListener("signed-out", () => { if (state.me) { state.me = null; render(); } });
render().catch(oops);
