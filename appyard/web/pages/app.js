import * as api from "../api.js";
import { ago, android, bytes, confirmBox, copy, date, dialog, field, h, iconUrl, markdown, oops, toast } from "../ui.js";
import { go, render, state } from "../app.js";

export async function appPage(pkg) {
  const [a, versions] = await Promise.all([api.get("/apps/" + pkg), api.get(`/apps/${pkg}/versions`)]);
  const admin = state.me.admin, v = a.latest || a.latest_beta;
  return h("div", { class: "page narrow" },
    h("a", { class: "back", href: "#/" }, "← Apps"),
    h("section", { class: "hero" },
      h("img", { class: "icon big", src: iconUrl(a.icon_sha), alt: "", width: 112, height: 112 }),
      h("div", {}, h("h1", {}, a.label), h("p", { class: "dim" }, a.summary || a.package),
        h("div", { class: "row" },
          v ? h("button", { class: "btn primary", onclick: () => download(pkg, v.code) }, `Download ${v.name}`) : h("span", { class: "dim" }, "No version is offered right now."),
          v ? h("button", { class: "btn", onclick: () => qr(a, v) }, "QR code") : null,
          admin ? h("button", { class: "btn", onclick: () => edit(a) }, "Edit") : null))),
    a.shots.length ? h("div", { class: "shots" }, a.shots.map((s) => h("img", { src: `/api/v1/shots/${pkg}/${s}.jpg`, alt: `Screenshot of ${a.label}`, loading: "lazy" }))) : null,
    a.description ? h("section", {}, markdown(a.description)) : null,
    h("section", {}, h("h2", {}, "Versions"), versions.length ? h("ul", { class: "versions" }, versions.map((x) => versionRow(a, x, admin, x.code === v?.code)))
      : h("p", { class: "dim" }, "No versions.")),
    h("section", {}, h("h2", {}, "Details"), h("dl", { class: "facts" },
      fact("Package", h("code", {}, a.package)),
      fact("Signing key", h("code", { class: "fp", title: "SHA-256 of the signing certificate" }, a.signer.match(/.{4}/g).slice(0, 8).join(" ") + " …")),
      fact("Who can see it", { everyone: "Everyone with an account", admins: "Admins only", chosen: "Chosen people" }[a.visibility]),
      a.repo_url ? fact("Source", ext(a.repo_url)) : null, a.site_url ? fact("Website", ext(a.site_url)) : null)));
}
const fact = (k, v) => h("div", {}, h("dt", {}, k), h("dd", {}, v));
const ext = (u) => (/^https?:\/\//.test(u) ? h("a", { href: u, target: "_blank", rel: "noreferrer" }, u.replace(/^https?:\/\//, "")) : u);

function versionRow(a, v, admin, newest) {
  return h("li", { class: "version" + (v.state === "yanked" ? " off" : "") },
    h("div", { class: "v-head" },
      h("div", {}, h("strong", {}, v.name || "?"), " ", h("span", { class: "dim" }, `(${v.code})`), " ",
        newest ? h("span", { class: "tag good" }, "newest") : null, v.channel === "beta" ? h("span", { class: "tag beta" }, "beta") : null, v.state === "yanked" ? h("span", { class: "tag bad" }, "not offered") : null),
      h("div", { class: "dim small", title: date(v.created) }, [ago(v.created), bytes(v.size), android(v.min_sdk)].filter(Boolean).join(" · "))),
    h("div", { class: "v-act" },
      h("button", { class: "btn small", onclick: () => download(a.package, v.code) }, "Download"),
      h("button", { class: "btn small ghost", onclick: () => link(a.package, v.code).then((u) => copy(u, "Link copied. It works for 12 hours.")).catch(oops) }, "Copy link"),
      admin ? menu(a, v) : null),
    v.notes ? h("div", { class: "v-notes" }, markdown(v.notes)) : null);
}

function menu(a, v) {
  const p = `/apps/${a.package}/versions/${v.code}`;
  const act = (label, fn, cls = "") => h("button", { class: cls, onclick: () => { d.open = false; fn(); } }, label);
  const save = (body, done) => api.patch(p, body).then(() => { toast(done, "good"); render(); }).catch(oops);
  const d = h("details", { class: "menu" }, h("summary", { class: "btn small ghost", "aria-label": `More for version ${v.name}` }, "⋯"),
    h("div", {},
      act("Edit release notes", () => {
        const t = h("textarea", { rows: 8, value: v.notes, placeholder: "What's new? Markdown works." });
        dialog(`Release notes for ${v.name}`, t, [{ label: "Cancel" }, { label: "Save", primary: true, run: () => save({ notes: t.value }, "Saved") }]);
      }),
      act(v.channel === "beta" ? "Make it stable" : "Make it a beta", () => save({ channel: v.channel === "beta" ? "stable" : "beta" }, "Moved")),
      act(v.state === "yanked" ? "Offer it again" : "Stop offering it", () => save({ yanked: v.state !== "yanked" }, "Done")),
      act("Delete", () => confirmBox(`Delete ${a.label} ${v.name}?`, "It leaves the store. You can undo this in Activity for 30 days.", "Delete",
        async () => { await api.del(p); toast("Deleted"); render(); }), "bad")));
  addEventListener("click", (e) => { if (!d.contains(e.target)) d.open = false; });
  return d;
}

async function link(pkg, code) { const r = await api.get(`/apps/${pkg}/versions/${code}/link`); return new URL(r.url, location.origin).href; }
const download = (pkg, code) => link(pkg, code).then((u) => { location.href = u; }).catch(oops);

function qr(a, v) {
  dialog(`Scan to download ${a.label}`, h("div", { class: "qr" },
    h("img", { src: `/api/v1/apps/${a.package}/versions/${v.code}/qr.svg`, alt: "QR code of the download link", width: 240, height: 240 }),
    h("p", { class: "dim" }, "The phone has to be on the same private network as this server. The code works for 12 hours.")));
}

async function edit(a) {
  const people = await api.get("/users").catch(() => []);
  const i = (k, ph) => h("input", { value: a[k], placeholder: ph || "" });
  const f = { label: i("label"), summary: i("summary", "One line about the app"), repo_url: i("repo_url", "https://"), site_url: i("site_url", "https://") };
  const desc = h("textarea", { rows: 6, value: a.description, placeholder: "What it does. Markdown works." });
  const who = h("div", { class: "checks" }, people.filter((p) => !p.admin).map((p) => h("label", {}, h("input", { type: "checkbox", value: p.id, checked: (a.access || []).includes(p.id) }), " ", p.name, h("small", { class: "dim" }, " " + p.email))));
  if (!who.children.length) who.append(h("small", { class: "dim" }, "Nobody to choose yet: invite people in Admin."));
  const vis = h("select", { onchange: () => (who.hidden = vis.value !== "chosen") }, [["everyone", "Everyone with an account"], ["admins", "Admins only"], ["chosen", "Chosen people"]].map(([v, t]) => h("option", { value: v }, t)));
  vis.value = a.visibility; who.hidden = a.visibility !== "chosen";
  const icon = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp,.svg" });
  const shots = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", multiple: true });
  const have = h("div", { class: "thumbs" }, a.shots.map((s) => {
    const t = h("button", { type: "button", title: "Remove this screenshot", onclick: () => api.del(`/apps/${a.package}/shots/${s}`).then(() => t.remove()).catch(oops) },
      h("img", { src: `/api/v1/shots/${a.package}/${s}.jpg`, alt: "Screenshot", height: 72 }), "✕");
    return t;
  }));
  const dlg = dialog(`Edit ${a.label}`, h("div", { class: "stack" },
    field("Name", f.label), field("Summary", f.summary), field("Description", desc),
    h("div", { class: "two" }, field("Source code link", f.repo_url), field("Website link", f.site_url)),
    field("Who can see it", vis), who, field("Icon", icon, "PNG, JPEG, WebP or SVG. A new version's own icon replaces it."), field("Add screenshots", shots, "Up to 8."), have,
    h("button", { type: "button", class: "link bad", onclick: () => { dlg.close(); confirmBox(`Remove ${a.label} from the store?`, "Every version goes with it. Phones keep the app they have. You can undo this in Activity for 30 days.", "Remove the app", async () => { await api.del("/apps/" + a.package); go("#/"); }); } }, "Remove this app from the store")),
  [{ label: "Cancel" }, { label: "Save", primary: true, run: async () => {
    const base = "/apps/" + a.package;
    await api.patch(base, { ...Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])), description: desc.value });
    await api.put(base + "/access", { visibility: vis.value, users: vis.value === "chosen" ? [...who.querySelectorAll("input:checked")].map((x) => x.value) : [] });
    if (icon.files[0]) await api.sendFile("PUT", base + "/icon", icon.files[0]);
    for (const s of shots.files) await api.sendFile("POST", base + "/shots", s);
    toast("Saved", "good"); render();
  } }]);
  dlg.el.addEventListener("close", () => { if (have.children.length !== a.shots.length) render(); });
}
