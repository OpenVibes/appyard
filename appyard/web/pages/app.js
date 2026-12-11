import * as api from "../api.js";
import { ago, android, bytes, confirmBox, copy, date, day, dialog, field, h, iconUrl, markdown, oops, toast } from "../ui.js";
import { CATEGORIES, icon } from "../icons.js";
import { go, render, state } from "../app.js";
import { art, banner, catLink, links, newest, rail, row, section, stars, trending } from "../shelf.js";

export async function appPage(pkg) {
  const [a, versions, ratings, all] = await Promise.all([api.get("/apps/" + pkg), api.get(`/apps/${pkg}/versions`), api.get(`/apps/${pkg}/reviews`), api.get("/apps")]);
  const admin = state.me.admin, v = newest(a), others = trending(all).filter((x) => x.package !== pkg);
  const more = others.filter((x) => a.developer && x.developer === a.developer).slice(0, 4);
  let alike = others.filter((x) => a.category && x.category === a.category);
  alike = [...alike, ...others.filter((x) => !alike.includes(x))].slice(0, 4);
  return h("div", { class: "app" },
    h("div", { class: "hero", style: { "--a": a.accent } }, h("div", { class: "hero-art" }, banner(a, true)),
      h("div", { class: "hero-in" },
        h("div", { class: "hero-id" }, art(a, 96, "big"),
          h("div", {}, h("h1", {}, a.label),
            a.developer ? h("a", { class: "dev", href: links(a.developer) }, a.developer) : null,
            a.summary ? h("p", { class: "dim" }, a.summary) : null)),
        facts(a, v, ratings),
        h("div", { class: "row acts" },
          v ? h("button", { class: "btn primary get", onclick: () => download(pkg, v.code) }, icon("download", 18), /Android/.test(navigator.userAgent) ? "Install" : "Download") : h("span", { class: "dim" }, "No version is offered right now."),
          v ? h("button", { class: "btn quiet", onclick: () => link(pkg, v.code).then((u) => copy(u, "Download link copied. It works for 12 hours.")).catch(oops) }, icon("share", 18), "Share") : null,
          v ? h("button", { class: "btn quiet", onclick: () => qr(a, v) }, icon("qr", 18), "QR code") : null,
          admin ? h("button", { class: "btn quiet", onclick: () => edit(a) }, icon("edit", 18), "Edit") : null))),
    h("div", { class: "page cols" },
      h("div", { class: "main" },
        a.shots.length ? h("section", { class: "shelf", "aria-label": "Screenshots" }, rail(a.shots.map((s, i) => h("button", { class: "shot", "aria-label": `Screenshot ${i + 1} of ${a.shots.length}`, onclick: () => lightbox(a, i) },
          h("img", { src: shotUrl(a, s), alt: "", loading: "lazy" }))), "shots")) : null,
        section("About this app", null, about(a),
          h("div", { class: "chips" }, a.category ? h("a", { class: "chip", href: catLink(a.category) }, a.category) : null)),
        v?.notes ? section(`What's new in ${v.name}`, null, markdown(v.notes)) : null,
        section("App info", null, info(a, v, versions)),
        rating(a, ratings),
        section("Version history", null, versions.length ? h("ul", { class: "versions" }, versions.map((x) => versionRow(a, x, admin, x.code === v?.code))) : h("p", { class: "dim" }, "No versions."))),
      h("aside", {},
        a.site_url || a.repo_url ? section("Developer contact", null, h("ul", { class: "contact" },
          a.site_url ? contact("globe", "Website", a.site_url) : null, a.repo_url ? contact("code", "Source code", a.repo_url) : null)) : null,
        more.length ? section(`More by ${a.developer}`, links(a.developer), h("div", { class: "side" }, more.map((x) => row(x)))) : null,
        alike.length && !more.length ? section("Similar apps", null, h("div", { class: "side" }, alike.map((x) => row(x)))) : null)));
}

const shotUrl = (a, s) => `/api/v1/shots/${a.package}/${s}.jpg`;
const contact = (ic, label, url) => (/^https?:\/\//.test(url) ? h("li", {}, h("a", { href: url, target: "_blank", rel: "noreferrer" }, icon(ic), h("span", {}, h("strong", {}, label), h("span", { class: "dim one" }, url.replace(/^https?:\/\/|\/$/g, ""))))) : null);

// The strip under the name: stars, downloads, size, Android version.
function facts(a, v, r) {
  const cell = (top, under) => h("div", {}, h("strong", {}, top), h("span", {}, under));
  return h("div", { class: "facts-strip" },
    r.count ? cell([r.avg.toFixed(1), icon("star", 14)], `${r.count} rating${r.count === 1 ? "" : "s"}`) : null,
    cell(String(a.downloads), a.downloads === 1 ? "download" : "downloads"),
    v ? cell(bytes(v.size), "size") : null, v ? cell(v.name, "version") : null, v?.min_sdk ? cell(android(v.min_sdk).replace("Android ", ""), "Android") : null);
}

function about(a) {
  if (!a.description) return h("p", { class: "dim" }, a.summary || (state.me.admin ? "No description yet. Add one with Edit." : "No description yet."));
  const box = h("div", { class: "about" }, markdown(a.description));
  const btn = h("button", { class: "link", hidden: true, onclick: () => { const on = box.classList.toggle("open"); btn.textContent = on ? "Show less" : "Read more"; } }, "Read more");
  new ResizeObserver(() => { const long = [...box.children].at(-1).offsetHeight > 210; btn.hidden = !long; box.classList.toggle("short", !long); }).observe(box);
  return h("div", {}, box, btn);
}

const PERM = { INTERNET: "Full network access", ACCESS_NETWORK_STATE: "See network connections", ACCESS_WIFI_STATE: "See Wi-Fi connections", POST_NOTIFICATIONS: "Show notifications", REQUEST_INSTALL_PACKAGES: "Ask to install apps", REQUEST_DELETE_PACKAGES: "Ask to remove apps", UPDATE_PACKAGES_WITHOUT_USER_ACTION: "Update the apps it installed", QUERY_ALL_PACKAGES: "See which apps are installed", FOREGROUND_SERVICE: "Keep running in the background", FOREGROUND_SERVICE_SPECIAL_USE: "Keep running for a special use", FOREGROUND_SERVICE_DATA_SYNC: "Sync in the background", RECEIVE_BOOT_COMPLETED: "Start when the device starts", WAKE_LOCK: "Keep the device awake", VIBRATE: "Vibrate", CAMERA: "Take pictures and videos", RECORD_AUDIO: "Record sound", READ_MEDIA_IMAGES: "Read your pictures", READ_EXTERNAL_STORAGE: "Read shared storage", WRITE_EXTERNAL_STORAGE: "Change shared storage", PACKAGE_USAGE_STATS: "See how apps are used", READ_PHONE_STATE: "Read the phone's state", ACCESS_FINE_LOCATION: "Precise location", ACCESS_COARSE_LOCATION: "Approximate location", REQUEST_IGNORE_BATTERY_OPTIMIZATIONS: "Ask to skip battery saving", USE_BIOMETRIC: "Use fingerprint or face unlock", ENFORCE_UPDATE_OWNERSHIP: "Own the updates of apps it installed" };
function permissions(v) {
  const named = [], raw = [];
  for (const p of v.permissions) { const k = p.split(".").pop(); (PERM[k] ? named : raw).push([PERM[k] || k.toLowerCase().replaceAll("_", " "), p]); }
  dialog("App permissions", h("div", { class: "stack" }, h("p", { class: "dim" }, `Version ${v.name} can ask for:`), h("ul", { class: "perms" }, [...named, ...raw].map(([t, p]) => h("li", {}, t, h("code", { class: "dim small" }, p))))));
}

function info(a, v, versions) {
  const f = (k, x) => h("div", {}, h("dt", {}, k), h("dd", {}, x)), first = versions.at(-1);
  return h("dl", { class: "facts" },
    v ? [f("Version", `${v.name} (${v.code})`), f("Updated on", day(v.created)), f("Download size", bytes(v.size)), f("Requires Android", v.min_sdk ? android(v.min_sdk).replace("Android ", "").replace("+", " and up") : "?")] : null,
    f("Downloads", String(a.downloads)), first ? f("In the store since", day(Math.min(...versions.map((x) => x.created)))) : null,
    a.developer ? f("Offered by", a.developer) : null,
    v ? f("Permissions", v.permissions.length ? h("button", { class: "link", onclick: () => permissions(v) }, `View ${v.permissions.length}`) : "None") : null,
    f("Who can see it", { everyone: "Everyone with an account", admins: "Admins only", chosen: "Chosen people" }[a.visibility]),
    f("Package", h("code", {}, a.package)),
    f("Signing key", h("code", { title: "SHA-256 of the signing certificate" }, a.signer.match(/.{4}/g).slice(0, 4).join(" ") + " …")));
}

function rating(a, r) {
  const mine = r.mine, pick = h("div", { class: "pick", role: "group", "aria-label": "Your rating" }, [1, 2, 3, 4, 5].map((n) => h("button", { class: mine && n <= mine.stars ? "on" : "", "aria-label": `${n} star${n === 1 ? "" : "s"}`, onclick: () => rateBox(a, n, mine?.text) }, icon("star", 30))));
  const most = Math.max(1, ...Object.values(r.bars));
  return section("Ratings and reviews", null,
    r.count ? h("div", { class: "rating" }, h("div", { class: "avg" }, h("strong", {}, r.avg.toFixed(1)), stars(r.avg), h("span", { class: "dim small" }, `${r.count} rating${r.count === 1 ? "" : "s"}`)),
      h("ul", {}, [5, 4, 3, 2, 1].map((n) => h("li", {}, n, h("span", { class: "meter" }, h("i", { style: { width: (r.bars[n] / most) * 100 + "%" } })))))) : null,
    h("div", { class: "rate" }, h("span", {}, h("strong", {}, mine ? "Your rating" : "Rate this app"), h("span", { class: "dim small" }, mine ? mine.text || "Tap a star to change it." : "Tell the developer what you think.")), pick,
      mine ? h("button", { class: "link", onclick: () => rateBox(a, mine.stars, mine.text) }, "Edit your review") : null),
    h("ul", { class: "reviews" }, r.reviews.filter((x) => !x.mine).map((x) => h("li", {}, h("span", { class: "me" }, x.name[0].toUpperCase()), h("div", {}, h("strong", {}, x.name), h("div", { class: "row" }, stars(x.stars, 13), h("span", { class: "dim small" }, ago(x.updated))), x.text ? h("p", {}, x.text) : null)))));
}

function rateBox(a, n, text) {
  let now = n;
  const t = h("textarea", { rows: 4, maxlength: 2000, value: text || "", placeholder: "What's good, what could be better (optional)" });
  const pick = h("div", { class: "pick" });
  const draw = () => pick.replaceChildren(...[1, 2, 3, 4, 5].map((i) => h("button", { type: "button", class: i <= now ? "on" : "", "aria-label": `${i} stars`, onclick: () => { now = i; draw(); } }, icon("star", 34))));
  draw();
  dialog(`Rate ${a.label}`, h("div", { class: "stack" }, pick, t), [
    text !== undefined ? { label: "Remove my rating", run: async () => { await api.del(`/apps/${a.package}/review`); toast("Removed"); render(); } } : { label: "Cancel" },
    { label: "Post", primary: true, run: async () => { await api.put(`/apps/${a.package}/review`, { stars: now, text: t.value }); toast("Thanks for rating it", "good"); render(); } }]);
}

function lightbox(a, at) {
  const track = h("div", { class: "track" }, a.shots.map((s) => h("img", { src: shotUrl(a, s), alt: `Screenshot of ${a.label}` })));
  const step = (d) => track.scrollBy({ left: d * track.clientWidth, behavior: "smooth" });
  const d = h("dialog", { class: "light", "aria-label": `Screenshots of ${a.label}`, onkeydown: (e) => { if (e.key === "ArrowRight") step(1); if (e.key === "ArrowLeft") step(-1); }, onclick: (e) => { if (e.target.tagName !== "IMG" && !e.target.closest("button.arrow")) d.close(); } },
    track, a.shots.length > 1 ? [h("button", { class: "arrow prev", "aria-label": "Back", onclick: () => step(-1) }, icon("left")), h("button", { class: "arrow next", "aria-label": "Next", onclick: () => step(1) }, icon("right"))] : null,
    h("button", { class: "arrow shut", "aria-label": "Close", onclick: () => d.close() }, icon("close")));
  d.addEventListener("close", () => d.remove());
  document.body.append(d); d.showModal();
  track.scrollTo({ left: at * track.clientWidth });
}

function versionRow(a, v, admin, isNewest) {
  return h("li", { class: "version" + (v.state === "yanked" ? " off" : "") },
    h("div", { class: "v-head" },
      h("div", {}, h("strong", {}, v.name || "?"), " ", h("span", { class: "dim" }, `(${v.code})`), " ",
        isNewest ? h("span", { class: "tag good" }, "newest") : null, v.channel === "beta" ? h("span", { class: "tag beta" }, "beta") : null, v.state === "yanked" ? h("span", { class: "tag bad" }, "not offered") : null),
      h("div", { class: "dim small", title: date(v.created) }, [ago(v.created), bytes(v.size), android(v.min_sdk)].filter(Boolean).join(" · "))),
    h("div", { class: "v-act" },
      h("button", { class: "btn small", onclick: () => download(a.package, v.code) }, "Download"),
      admin ? menu(a, v) : null),
    v.notes ? h("div", { class: "v-notes" }, markdown(v.notes)) : null);
}

function menu(a, v) {
  const p = `/apps/${a.package}/versions/${v.code}`;
  const act = (label, fn, cls = "") => h("button", { class: cls, onclick: () => { d.open = false; fn(); } }, label);
  const save = (body, done) => api.patch(p, body).then(() => { toast(done, "good"); render(); }).catch(oops);
  const d = h("details", { class: "menu" }, h("summary", { class: "btn small quiet", "aria-label": `More for version ${v.name}` }, "⋯"),
    h("div", {},
      act("Copy link", () => link(a.package, v.code).then((u) => copy(u, "Link copied. It works for 12 hours.")).catch(oops)),
      act("Edit release notes", () => {
        const t = h("textarea", { rows: 8, value: v.notes, placeholder: "What's new? Markdown works." });
        dialog(`Release notes for ${v.name}`, t, [{ label: "Cancel" }, { label: "Save", primary: true, run: () => save({ notes: t.value }, "Saved") }]);
      }),
      act(v.channel === "beta" ? "Make it stable" : "Make it a beta", () => save({ channel: v.channel === "beta" ? "stable" : "beta" }, "Moved")),
      act(v.state === "yanked" ? "Offer it again" : "Stop offering it", () => save({ yanked: v.state !== "yanked" }, "Done")),
      act("Delete", () => confirmBox(`Delete ${a.label} ${v.name}?`, "It leaves the store. You can undo this in Activity for 30 days.", "Delete",
        async () => { await api.del(p); toast("Deleted"); render(); }), "bad")));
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
  const people = await api.get("/users").catch(() => []), base = "/apps/" + a.package;
  const i = (k, ph, more = {}) => h("input", { value: a[k], placeholder: ph || "", ...more });
  const f = { label: i("label"), summary: i("summary", "One line about the app"), developer: i("developer", "Who makes it"), category: i("category", "Tools", { list: "cats" }), repo_url: i("repo_url", "https://"), site_url: i("site_url", "https://") };
  f.category.setAttribute("list", "cats");
  const featured = h("input", { type: "checkbox", checked: a.featured });
  const desc = h("textarea", { rows: 7, value: a.description, placeholder: "What it does. Markdown works." });
  const who = h("div", { class: "checks" }, people.filter((p) => !p.admin).map((p) => h("label", {}, h("input", { type: "checkbox", value: p.id, checked: (a.access || []).includes(p.id) }), " ", p.name, h("small", { class: "dim" }, " " + p.email))));
  if (!who.children.length) who.append(h("small", { class: "dim" }, "Nobody to choose yet: invite people in Admin."));
  const vis = h("select", { onchange: () => (who.hidden = vis.value !== "chosen") }, [["everyone", "Everyone with an account"], ["admins", "Admins only"], ["chosen", "Chosen people"]].map(([v, t]) => h("option", { value: v }, t)));
  vis.value = a.visibility; who.hidden = a.visibility !== "chosen";

  // pictures: what's chosen here is only sent on Save
  const files = (accept, multiple, onpick) => { const x = h("input", { type: "file", accept, multiple, hidden: true, onchange: () => { onpick([...x.files]); x.value = ""; } }); return x; };
  const PICS = "image/png,image/jpeg,image/webp";
  let newIcon = null, newBanner = null, dropBanner = false, shots = a.shots.map((sha) => ({ sha, src: shotUrl(a, sha) }));
  const iconImg = h("img", { class: "icon", src: iconUrl(a.icon_sha), alt: "Icon", width: 72, height: 72 });
  const pickIcon = files(PICS + ",.svg", false, ([x]) => { newIcon = x; iconImg.src = URL.createObjectURL(x); });
  const bannerBox = h("div", { class: "banner-edit" }, banner(a, true));
  const pickBanner = files(PICS + ",.svg", false, ([x]) => { newBanner = x; dropBanner = false; bannerBox.replaceChildren(h("img", { class: "banner", src: URL.createObjectURL(x), alt: "The new banner" })); });
  const thumbs = h("div", { class: "thumbs" });
  const pickShots = files(PICS, true, (xs) => { shots.push(...xs.map((file) => ({ file, src: URL.createObjectURL(file) }))); if (shots.length > 8) { shots = shots.slice(0, 8); toast("Up to 8 screenshots"); } drawShots(); });
  const drawShots = () => thumbs.replaceChildren(...shots.map((s, n) => h("figure", {}, h("img", { src: s.src, alt: `Screenshot ${n + 1}` }), h("figcaption", {},
    h("button", { type: "button", "aria-label": "Move left", disabled: n === 0, onclick: () => { shots.splice(n - 1, 0, ...shots.splice(n, 1)); drawShots(); } }, icon("left", 16)),
    h("button", { type: "button", "aria-label": "Remove", onclick: () => { shots.splice(n, 1); drawShots(); } }, icon("close", 16)),
    h("button", { type: "button", "aria-label": "Move right", disabled: n === shots.length - 1, onclick: () => { shots.splice(n + 1, 0, ...shots.splice(n, 1)); drawShots(); } }, icon("right", 16))))),
  shots.length < 8 ? h("button", { type: "button", class: "add", onclick: () => pickShots.click() }, "Add", h("br"), "screenshots") : null);
  drawShots();

  const dlg = dialog(`Edit ${a.label}`, h("div", { class: "stack" },
    h("datalist", { id: "cats" }, CATEGORIES.map((c) => h("option", { value: c }))),
    bannerBox, h("div", { class: "row" }, h("button", { type: "button", class: "btn small", onclick: () => pickBanner.click() }, "Choose a banner"),
      a.banner_sha ? h("button", { type: "button", class: "btn small quiet", onclick: () => { newBanner = null; dropBanner = true; bannerBox.replaceChildren(banner({ ...a, banner_sha: null })); } }, "Remove it") : null, h("small", { class: "dim" }, "Wide, about 1536 × 750.")), pickBanner,
    h("div", { class: "row" }, iconImg, h("div", { class: "stack tight" }, h("button", { type: "button", class: "btn small", onclick: () => pickIcon.click() }, "Choose an icon"), h("small", { class: "dim" }, "A new version's own icon replaces it.")), pickIcon),
    field("Name", f.label), field("Summary", f.summary), field("Description", desc),
    h("div", { class: "two" }, field("Developer", f.developer), field("Category", f.category)),
    h("div", { class: "field" }, h("span", {}, "Screenshots"), thumbs, pickShots),
    h("div", { class: "two" }, field("Website link", f.site_url), field("Source code link", f.repo_url)),
    h("label", { class: "check" }, featured, " Show it first on the home page"),
    field("Who can see it", vis), who,
    h("button", { type: "button", class: "link bad", onclick: () => { dlg.close(); confirmBox(`Remove ${a.label} from the store?`, "Every version goes with it. Phones keep the app they have. You can undo this in Activity for 30 days.", "Remove the app", async () => { await api.del(base); go("#/"); }); } }, "Remove this app from the store")),
  [{ label: "Cancel" }, { label: "Save", primary: true, run: async () => {
    await api.patch(base, { ...Object.fromEntries(Object.entries(f).map(([k, x]) => [k, x.value])), description: desc.value, featured: featured.checked });
    await api.put(base + "/access", { visibility: vis.value, users: vis.value === "chosen" ? [...who.querySelectorAll("input:checked")].map((x) => x.value) : [] });
    if (newIcon) await api.sendFile("PUT", base + "/icon", newIcon);
    if (newBanner) await api.sendFile("PUT", base + "/banner", newBanner); else if (dropBanner) await api.del(base + "/banner");
    for (const sha of a.shots) if (!shots.some((s) => s.sha === sha)) await api.del(`${base}/shots/${sha}`);
    for (const s of shots) if (s.file) s.sha = (await api.sendFile("POST", base + "/shots", s.file)).sha;
    const order = [...new Set(shots.map((s) => s.sha))];
    if (order.length > 1) await api.put(base + "/shots/order", { shots: order });
    toast("Saved", "good"); render();
  } }]);
}
