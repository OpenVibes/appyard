import * as api from "../api.js";
import { ago, date, empty, h, oops, toast } from "../ui.js";
import { render } from "../app.js";

const WORDS = { "version.publish": "published", "version.delete": "deleted", "version.yank": "stopped offering", "version.unyank": "offered again", "listing.edit": "edited the listing of", "icon.set": "changed the icon of", "banner.set": "changed the banner of", "banner.clear": "took the banner off", "access.set": "changed who can see", "signer.reset": "accepted a new signing key for", "app.delete": "removed" };

export async function activityPage() {
  const [rows, apps] = await Promise.all([api.get("/activity?limit=200"), api.get("/apps")]);
  if (!rows.length) return empty("Nothing yet", "Publishing and edits show up here.");
  const label = Object.fromEntries(apps.map((a) => [a.package, a.label]));
  return h("div", { class: "page narrow" }, h("h1", {}, "Activity"), h("ul", { class: "log" }, rows.map((r) => h("li", { class: r.undone ? "off" : "" },
    h("div", {}, h("strong", {}, r.user_name || r.email || "Someone"), " ", WORDS[r.action] || r.action, " ",
      label[r.target] ? h("a", { href: "#/app/" + r.target }, label[r.target]) : h("code", {}, r.target),
      r.detail ? h("span", { class: "dim" }, " " + r.detail) : null, r.via !== "web" ? h("span", { class: "tag" }, r.via === "mcp" ? "agent" : r.via) : null, r.undone ? h("span", { class: "tag" }, "undone") : null),
    h("div", { class: "row" }, h("time", { class: "dim small", title: date(r.at) }, ago(r.at)),
      r.can_undo ? h("button", { class: "btn small", onclick: () => api.post(`/activity/${r.id}/undo`).then(() => { toast("Undone", "good"); render(); }).catch(oops) }, "Undo") : null)))));
}
