import * as api from "./api.js";
import { $, h, oops, iconUrl } from "./ui.js";
import { icon } from "./icons.js";
import { signIn, firstRun, invite, reset } from "./pages/auth.js";
import { categoriesPage, categoryPage, chartsPage, developerPage, homePage, matches, searchPage } from "./pages/apps.js";
import { appPage } from "./pages/app.js";
import { uploadPage } from "./pages/upload.js";
import { activityPage } from "./pages/activity.js";
import { adminPage } from "./pages/admin.js";
import { accountPage } from "./pages/account.js";

export const state = { me: null };
const admin = () => state.me?.admin;
const text = (s) => { try { return decodeURIComponent(s); } catch { return s; } };

const routes = [
  [/^#?\/?$/, () => homePage()],
  [/^#\/app\/([\w.]+)$/, (m) => appPage(m[1])],
  [/^#\/charts(?:\/(trending|downloads|rated|new))?$/, (m) => chartsPage(m[1])],
  [/^#\/categories$/, () => categoriesPage()],
  [/^#\/category\/(.+)$/, (m) => categoryPage(text(m[1]))],
  [/^#\/dev\/(.+)$/, (m) => developerPage(text(m[1]))],
  [/^#\/search\/(.+)$/, (m) => searchPage(text(m[1]))],
  [/^#\/upload$/, () => uploadPage(), true],
  [/^#\/activity$/, () => activityPage(), true],
  [/^#\/admin$/, () => adminPage(), true],
  [/^#\/account$/, () => accountPage()],
];
const SECTIONS = [["#/", "Home", "home", /^#\/(app\/.*|dev\/.*)?$/], ["#/charts", "Top charts", "chart", /^#\/charts/], ["#/categories", "Categories", "grid", /^#\/categor/]];

export function go(hash) { if (location.hash === hash) render(); else location.hash = hash; }

function chrome() {
  const at = location.hash || "#/", here = (on) => (on ? "page" : undefined);
  $("#top").replaceChildren(h("div", { class: "bar" },
    h("a", { class: "brand", href: "#/", "aria-label": "AppYard" }, h("img", { src: "icon.svg", alt: "", width: 34, height: 34 }), h("span", {}, "AppYard")),
    h("nav", { "aria-label": "Main" }, SECTIONS.map(([href, label, , re]) => h("a", { href, "aria-current": here(re.test(at)) }, label))),
    searchBox(text(at.match(/^#\/search\/(.+)$/)?.[1] || "")), account()));
  $("#tabs").replaceChildren(...[...SECTIONS, ["#/account", "You", "person", /^#\/account/]].map(([href, label, ic, re]) =>
    h("a", { href, "aria-current": here(re.test(at)) }, h("span", {}, icon(ic)), label.replace("Top charts", "Charts"))));
}

// ------------------------------------------------------------------ account menu and theme

function account() {
  const who = state.me.name || state.me.email;
  const themes = h("div", { class: "seg small", role: "group", "aria-label": "Theme" });
  const draw = () => themes.replaceChildren(...[["system", "Auto", "device"], ["light", "Light", "sun"], ["dark", "Dark", "moon"]].map(([t, label, ic]) =>
    h("button", { type: "button", "aria-pressed": String(window.appTheme.get() === t), onclick: () => { window.appTheme.set(t); draw(); } }, icon(ic, 16), label)));
  draw();
  const to = (href, ic, label) => h("a", { href }, icon(ic, 20), label);
  return h("details", { class: "menu who" }, h("summary", { class: "me", title: "Account and theme", "aria-label": "Account and theme" }, who[0].toUpperCase()),
    h("div", {}, h("div", { class: "who-t" }, h("strong", {}, who), h("span", { class: "dim small" }, state.me.email)), themes,
      to("#/account", "person", "Your account"),
      admin() ? [to("#/upload", "upload", "Upload an app"), to("#/activity", "clock", "Activity"), to("#/admin", "shield", "People and storage")] : null,
      h("button", { onclick: async () => { await api.post("/auth/logout").catch(() => {}); state.me = null; go("#/"); render(); } }, icon("out", 20), "Sign out")));
}
// menus close when something else is clicked
addEventListener("click", (e) => document.querySelectorAll("details.menu[open]").forEach((d) => { if (!d.contains(e.target) || e.target.closest("a")) d.open = false; }));

// ------------------------------------------------------------------ search, with ⌘K to reach it

function searchBox(value) {
  let found = [], apps = null, sel = -1;
  const list = h("ul", { role: "listbox", id: "found", hidden: true });
  const input = h("input", { type: "search", placeholder: "Search apps", "aria-label": "Search apps", autocomplete: "off", role: "combobox", "aria-controls": "found", "aria-expanded": "false" });
  input.value = value;
  const pages = admin() ? [["Upload an app", "#/upload"], ["Activity", "#/activity"], ["People and storage", "#/admin"]] : [];
  const draw = () => {
    list.replaceChildren(...found.map((x, i) => h("li", { role: "option", "aria-selected": String(i === sel), onmousedown: (e) => { e.preventDefault(); pick(x.hash); } },
      x.icon ? h("img", { src: x.icon, alt: "", width: 32, height: 32 }) : h("i", {}, icon("forward", 18)), h("span", {}, x.label, x.sub ? h("small", {}, x.sub) : null))));
    list.hidden = !found.length; input.setAttribute("aria-expanded", String(!list.hidden));
  };
  const pick = (hash) => { input.blur(); go(hash); };
  const look = async () => {
    const q = input.value.trim();
    apps ??= await api.get("/apps").catch(() => []);
    if (q !== input.value.trim() || document.activeElement !== input) return;
    found = !q ? [] : [...matches(apps, q).slice(0, 6).map((a) => ({ label: a.label, sub: a.summary, icon: iconUrl(a.icon_sha), hash: "#/app/" + a.package })),
      ...pages.filter(([l]) => l.toLowerCase().includes(q.toLowerCase())).map(([label, hash]) => ({ label, hash }))];
    sel = -1; draw();
  };
  input.addEventListener("input", look);
  input.addEventListener("focus", look);
  input.addEventListener("blur", () => { found = []; draw(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { sel = Math.max(-1, Math.min(found.length - 1, sel + (e.key === "ArrowDown" ? 1 : -1))); draw(); e.preventDefault(); }
    else if (e.key === "Escape") input.blur();
  });
  return h("form", { class: "search", role: "search", onsubmit: (e) => { e.preventDefault(); const q = input.value.trim(); if (sel >= 0) pick(found[sel].hash); else if (q) pick("#/search/" + encodeURIComponent(q)); } }, icon("search", 20), input, h("kbd", {}, "⌘K"), list);
}
addEventListener("keydown", (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && state.me && !$("dialog[open]")) { e.preventDefault(); $(".search input")?.select(); } });

// ------------------------------------------------------------------ pages

let seq = 0;
export async function render() {
  const mine = ++seq, main = $("#main"), hash = location.hash || "#/";
  const special = hash.match(/^#\/(invite|reset)\/([\w-]+)$/);
  const bare = (page) => { $("#top").replaceChildren(); $("#tabs").replaceChildren(); main.replaceChildren(page); };
  try {
    if (special) return bare(special[1] === "invite" ? invite(special[2]) : reset(special[2]));
    if (!state.me) state.me = await api.get("/me");
  } catch (e) {
    if (e.status !== 401) { main.replaceChildren(h("p", { class: "lonely" }, e.message)); return; }
    const s = await api.get("/auth/status").catch(() => ({ has_users: true }));
    return bare(s.has_users ? signIn(s.registration_open) : firstRun());
  }
  chrome();
  const r = routes.find(([re, , needAdmin]) => re.test(hash) && (!needAdmin || admin()));
  if (!r) return go("#/");
  try {
    const page = await r[1](hash.match(r[0]));
    if (mine !== seq) return;
    const same = main.dataset.at === hash, y = scrollY;
    main.replaceChildren(page);
    main.dataset.at = hash;
    main.focus({ preventScroll: true });
    scrollTo(0, same ? y : 0);  // saving an edit doesn't lose your place
  } catch (e) {
    if (mine !== seq || e.status === 401) return;
    main.replaceChildren(h("div", { class: "lonely" }, h("h1", {}, e.status === 404 ? "Not here" : "Something went wrong"), h("p", {}, e.message), h("a", { class: "btn", href: "#/" }, "Back to the store")));
  }
}
addEventListener("hashchange", render);
addEventListener("signed-out", () => { if (state.me) { state.me = null; render(); } });
render().catch(oops);
