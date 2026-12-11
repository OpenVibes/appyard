// The pieces the store's pages are made of: icons, banners, cards, rows, rails and stars.
import { h, bytes, iconUrl } from "./ui.js";
import { icon } from "./icons.js";

export const hash = (a) => "#/app/" + a.package;
export const newest = (a) => a.latest || a.latest_beta;
export const art = (a, size, cls = "") => h("img", { class: "icon " + cls, src: iconUrl(a.icon_sha), alt: "", width: size, height: size, loading: "lazy" });
export const trending = (apps) => [...apps].sort((x, y) => y.trend - x.trend);
export const recent = (apps) => [...apps].sort((x, y) => (newest(y)?.created || 0) - (newest(x)?.created || 0));
export const downloaded = (apps) => [...apps].sort((x, y) => y.downloads - x.downloads || y.trend - x.trend);
export const rated = (apps) => apps.filter((a) => a.rating.count).sort((x, y) => y.rating.avg - x.rating.avg || y.rating.count - x.rating.count);

// An app without a banner of its own gets one in its icon's colour.
export function banner(a, eager) {
  if (a.banner_sha) return h("img", { class: "banner", src: `/api/v1/banners/${a.banner_sha}.jpg`, alt: "", loading: eager ? "eager" : "lazy", width: 1536, height: 750 });
  return h("div", { class: "banner made", style: { "--a": a.accent } }, h("img", { src: iconUrl(a.icon_sha), alt: "", width: 96, height: 96 }));
}

export const score = (a) => (a.rating.count ? h("span", { class: "score" }, a.rating.avg.toFixed(1), icon("star", 12)) : null);
export const stars = (n, size = 16) => h("span", { class: "stars", role: "img", "aria-label": `${n} out of 5 stars` }, [1, 2, 3, 4, 5].map((i) => h("i", { class: i <= Math.round(n) ? "on" : "" }, icon("star", size))));

function tags(a) {
  return [!a.latest && a.latest_beta ? h("span", { class: "tag beta" }, "beta") : null,
    a.visibility !== "everyone" ? h("span", { class: "tag" }, a.visibility === "admins" ? "admins only" : "chosen people") : null];
}
export function meta(a, ...more) {
  const v = newest(a), parts = [score(a), ...more.filter(Boolean).map((x) => h("span", {}, x)), v ? h("span", {}, bytes(v.size)) : h("span", {}, "No version offered")].filter(Boolean);
  return h("span", { class: "meta" }, parts, tags(a));
}

// Icon, name and facts on one line, with a place number in a chart.
export const row = (a, n) => h("a", { class: "row-app", href: hash(a) }, n ? h("b", { class: "rank" }, n) : null, art(a, 64),
  h("span", { class: "t" }, h("strong", {}, a.label), h("span", { class: "dim one" }, [a.developer, a.category].filter(Boolean).join(" · ") || a.summary || a.package), meta(a)));

// A banner with the app under it.
export const bigCard = (a, note, eager) => h("a", { class: "big", href: hash(a) }, banner(a, eager),
  h("span", { class: "big-t" }, art(a, 48), h("span", { class: "t" }, h("strong", {}, a.label), h("span", { class: "dim one" }, note || a.summary || a.package), meta(a))));

// Just the icon and the name, as in a shelf of similar apps.
export const tile = (a) => h("a", { class: "tile", href: hash(a) }, art(a, 128), h("strong", { class: "two-lines" }, a.label), meta(a));

// A sideways shelf with arrows where there's a mouse.
export function rail(kids, cls = "") {
  const track = h("div", { class: "track" }, kids);
  const slide = (d) => track.scrollBy({ left: d * Math.max(240, track.clientWidth * 0.8), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  const prev = h("button", { class: "arrow prev", "aria-label": "Back", hidden: true, onclick: () => slide(-1) }, icon("left"));
  const next = h("button", { class: "arrow next", "aria-label": "More", hidden: true, onclick: () => slide(1) }, icon("right"));
  const check = () => { prev.hidden = track.scrollLeft < 8; next.hidden = track.scrollLeft + track.clientWidth > track.scrollWidth - 8; };
  track.addEventListener("scroll", check, { passive: true });
  new ResizeObserver(check).observe(track);
  return h("div", { class: "rail " + cls }, track, prev, next);
}

export const section = (title, href, ...kids) => h("section", { class: "shelf" },
  h("h2", {}, href ? h("a", { href }, title, icon("forward", 18)) : title), ...kids);
export const charts = (apps) => h("div", { class: "chart" }, apps.map((a, i) => row(a, i + 1)));
export const links = (dev) => "#/dev/" + encodeURIComponent(dev);
export const catLink = (c) => "#/category/" + encodeURIComponent(c);
