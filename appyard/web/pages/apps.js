import * as api from "../api.js";
import { ago, empty, h } from "../ui.js";
import { categoryIcon } from "../icons.js";
import { state } from "../app.js";
import { bigCard, catLink, charts, downloaded, newest, rail, rated, recent, row, section, tile, trending } from "../shelf.js";

const SUGGEST = { trending: ["Trending", trending], downloads: ["Most downloaded", downloaded], rated: ["Top rated", rated], new: ["New builds", recent] };
export const byCategory = (apps) => {
  const m = new Map();
  for (const a of apps) if (a.category) m.set(a.category, [...(m.get(a.category) || []), a]);
  return [...m].sort((x, y) => y[1].length - x[1].length || x[0].localeCompare(y[0]));
};
const chips = (cats) => h("div", { class: "chips" }, cats.map(([c]) => h("a", { class: "chip", href: catLink(c) }, categoryIcon(c, 18), c)));
const none = () => (state.me.admin
  ? empty("The yard is empty", "Publish your first APK and it shows up here and on your phone.", h("a", { class: "btn primary", href: "#/upload" }, "Upload an APK"))
  : empty("Nothing here yet", "Apps you're allowed to see will show up here."));

export async function homePage() {
  const apps = await api.get("/apps");
  if (!apps.length) return none();
  // the featured ones first, then whatever has a banner, then the newest
  const lead = [...recent(apps)].sort((x, y) => y.featured - x.featured || !!y.banner_sha - !!x.banner_sha).slice(0, 6);
  const cats = byCategory(apps), top = trending(apps).slice(0, 6), fresh = recent(apps).filter(newest).slice(0, 8);
  return h("div", { class: "page" },
    h("section", { class: "shelf lead", "aria-label": "Featured" }, rail(lead.map((a, i) => bigCard(a, null, i < 2)), "leads")),
    section("Trending now", "#/charts", charts(top)),
    cats.length > 1 ? h("section", { class: "shelf" }, h("h2", {}, h("a", { href: "#/categories" }, "Browse the yard")), chips(cats)) : null,
    section("Fresh builds", "#/charts/new", rail(fresh.map((a) => bigCard(a, `Version ${newest(a).name}, ${ago(newest(a).created)}`)), "cards")),
    h("div", { class: "columns" }, cats.filter(([, list]) => list.length > 1).map(([c, list]) => section(c, catLink(c), h("div", {}, trending(list).slice(0, 3).map((a) => row(a)))))),
    apps.length > 6 ? section("Every app", null, rail([...apps].map(tile), "tiles")) : null);
}

export async function chartsPage(which = "trending") {
  const apps = await api.get("/apps");
  if (!apps.length) return none();
  const [, sort] = SUGGEST[which] || SUGGEST.trending, list = sort(apps);
  const says = { trending: "The last two weeks' downloads and releases.", downloads: "Every download since the store opened.", rated: "By the stars people here gave.", new: "Latest version first." };
  return h("div", { class: "page" }, h("h1", {}, "Top charts"),
    h("div", { class: "seg", role: "navigation", "aria-label": "Charts" }, Object.entries(SUGGEST).map(([k, [t]]) => h("a", { href: "#/charts/" + k, "aria-current": k === which ? "page" : undefined }, t))),
    h("p", { class: "dim small under" }, says[which]),
    list.length ? charts(list) : h("p", { class: "dim" }, "Nothing has been rated yet. Open an app and give it some stars."));
}

export async function categoriesPage() {
  const cats = byCategory(await api.get("/apps"));
  if (!cats.length) return empty("No categories yet", "Give an app a category when you edit its page.");
  return h("div", { class: "page" }, h("h1", {}, "Categories"), h("div", { class: "cats" }, cats.map(([c, list]) =>
    h("a", { class: "cat", href: catLink(c) }, h("span", { class: "cat-i" }, categoryIcon(c, 26)), h("span", {}, h("strong", {}, c), h("span", { class: "dim small" }, `${list.length} app${list.length === 1 ? "" : "s"}`)),
      h("span", { class: "peek" }, list.slice(0, 4).map((a) => h("img", { src: `/api/v1/icons/${a.icon_sha}.png`, alt: "", width: 36, height: 36 })))))));
}

const shelf = (title, sub, list) => h("div", { class: "page" }, h("h1", {}, title), sub ? h("p", { class: "dim under" }, sub) : null, h("div", { class: "chart" }, list.map((a) => row(a))));

export async function categoryPage(c) { return shelf(c, null, trending((await api.get("/apps")).filter((a) => a.category === c))); }
export async function developerPage(d) {
  const list = recent((await api.get("/apps")).filter((a) => a.developer === d));
  return h("div", { class: "page" }, h("h1", {}, d), h("p", { class: "dim under" }, `${list.length} app${list.length === 1 ? "" : "s"} in this store`), h("div", { class: "grid" }, list.map((a) => bigCard(a))));
}

export const matches = (apps, q) => {
  const w = q.toLowerCase().split(/\s+/).filter(Boolean);
  return apps.filter((a) => { const t = [a.label, a.summary, a.package, a.developer, a.category, a.description].join(" ").toLowerCase(); return w.every((x) => t.includes(x)); })
    .sort((x, y) => y.label.toLowerCase().startsWith(q.toLowerCase()) - x.label.toLowerCase().startsWith(q.toLowerCase()) || y.trend - x.trend);
};
export async function searchPage(q) {
  const found = matches(await api.get("/apps"), q);
  return found.length ? shelf(`Results for “${q}”`, null, found)
    : empty(`Nothing for “${q}”`, "Try an app's name, its developer or a category.", h("a", { class: "btn", href: "#/" }, "Back to the store"));
}
