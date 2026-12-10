import * as api from "../api.js";
import { ago, empty, h, iconUrl } from "../ui.js";
import { state } from "../app.js";

export async function appsPage() {
  const apps = await api.get("/apps");
  if (!apps.length) return state.me.admin
    ? empty("The yard is empty", "Publish your first APK and it shows up here and on your phone.", h("a", { class: "btn primary", href: "#/upload" }, "Upload an APK"))
    : empty("Nothing here yet", "Apps you're allowed to see will show up here.");
  const grid = h("div", { class: "grid" }, apps.map(card));
  const none = h("p", { class: "dim", hidden: true }, "No app matches that.");
  const find = h("input", { class: "find", type: "search", placeholder: `Find in ${apps.length} app${apps.length === 1 ? "" : "s"}`, "aria-label": "Find an app", oninput: () => {
    const q = find.value.toLowerCase(); let n = 0;
    [...grid.children].forEach((c, i) => { const hit = (apps[i].label + apps[i].summary + apps[i].package).toLowerCase().includes(q); c.hidden = !hit; n += hit; });
    none.hidden = n > 0;
  } });
  return h("div", { class: "page" }, h("div", { class: "head" }, h("h1", {}, "Apps"), find), grid, none);
}

function card(a, i) {
  const v = a.latest || a.latest_beta;
  return h("a", { class: "card", href: "#/app/" + a.package, style: { "--i": i } },
    h("img", { class: "icon", src: iconUrl(a.icon_sha), alt: "", width: 64, height: 64, loading: "lazy" }),
    h("div", { class: "card-t" }, h("h2", {}, a.label), h("p", { class: "dim clamp" }, a.summary || a.package)),
    h("div", { class: "card-f" }, v ? [h("span", {}, v.name), h("span", { class: "dim" }, ago(v.created))] : h("span", { class: "dim" }, "No version offered"),
      !a.latest && a.latest_beta ? h("span", { class: "tag beta" }, "beta") : null,
      a.visibility !== "everyone" ? h("span", { class: "tag" }, a.visibility === "admins" ? "admins only" : "chosen people") : null));
}
