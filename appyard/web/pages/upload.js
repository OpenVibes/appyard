import * as api from "../api.js";
import { android, bytes, field, h, oops, toast } from "../ui.js";

const SAYS = { new: ["good", "New app"], update: ["good", "Update"], older: ["beta", "Older version"], same: ["", "Already in the store"], conflict: ["bad", "Can't publish"], "other-signer": ["bad", "Signed with another key"] };

export async function uploadPage() {
  const input = h("input", { type: "file", accept: ".apk,application/vnd.android.package-archive", multiple: true, hidden: true, onchange: () => { add(input.files); input.value = ""; } });
  const queue = h("div", { class: "queue" });
  const drop = h("button", { class: "drop", type: "button", onclick: () => input.click() }, h("img", { src: "icon.svg", alt: "", width: 56, height: 56 }), h("strong", {}, "Drop APKs here"), h("span", { class: "dim" }, "or choose files. You'll see what's inside before anything is published."));
  const add = (files) => [...files].forEach((f) => queue.prepend(item(f)));
  const page = h("div", { class: "page narrow" }, h("h1", {}, "Upload"), drop, input, queue,
    h("p", { class: "dim small" }, "Agents can publish too: make an API key in ", h("a", { href: "#/account" }, "your account"), " and connect them over MCP."));
  page.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  page.addEventListener("dragleave", (e) => { if (!page.contains(e.relatedTarget)) drop.classList.remove("over"); });
  page.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); add(e.dataTransfer.files); });
  return page;
}

function item(file) {
  const bar = h("i"), status = h("p", { class: "dim small" }, "Uploading…");
  const box = h("article", { class: "up" }, h("div", { class: "up-h" }, h("strong", {}, file.name), h("span", { class: "dim small" }, bytes(file.size))), h("div", { class: "prog" }, bar), status);
  run().catch((e) => { box.classList.add("failed"); status.className = "err small"; status.textContent = e.message; });
  return box;

  async function run() {
    const up = await api.post("/uploads", { filename: file.name, size: file.size });
    await api.putFile(up.url, file, (f) => { bar.style.width = f * 100 + "%"; if (f === 1) status.textContent = "Reading the APK…"; });
    ready(up.id, await api.get(`/uploads/${up.id}/inspect`));
  }

  function ready(id, i) {
    const [cls, word] = SAYS[i.status];
    const notes = h("textarea", { rows: 4, placeholder: "What's new? Markdown works." });
    const beta = h("input", { type: "checkbox" }), force = h("input", { type: "checkbox", onchange: () => (btn.disabled = !force.checked) });
    const stuck = i.status === "conflict" || i.status === "same";
    const btn = h("button", { class: "btn primary", disabled: i.status === "other-signer", onclick: publish }, "Publish");
    box.replaceChildren(
      h("div", { class: "up-app" }, h("img", { class: "icon", src: i.icon, alt: "", width: 56, height: 56 }),
        h("div", {}, h("strong", {}, i.label), " ", h("span", { class: "dim" }, `${i.name} (${i.code})`), h("div", { class: "dim small" }, [i.package, bytes(i.size), android(i.min_sdk)].join(" · "))),
        h("span", { class: "tag " + cls }, word)),
      i.message ? h("p", { class: i.status === "conflict" || i.status === "other-signer" ? "err small" : "dim small" }, i.message) : null,
      ...(stuck ? [h("button", { class: "btn", onclick: () => box.remove() }, "Dismiss")] : [
        field("Release notes", notes),
        h("div", { class: "row" }, h("label", { class: "check" }, beta, " Publish as a beta"), i.status === "other-signer" ? h("label", { class: "check bad" }, force, " Publish anyway and use this key from now on") : null),
        h("div", { class: "row" }, btn, h("button", { class: "btn ghost", onclick: () => box.remove() }, "Discard"))]));

    async function publish() {
      btn.disabled = true;
      try {
        const v = await api.post(`/uploads/${id}/finish`, { notes: notes.value, channel: beta.checked ? "beta" : "stable", force_signer: force.checked });
        toast(`${i.label} ${v.name} is in the store`, "good");
        box.replaceChildren(h("div", { class: "up-app" }, h("img", { class: "icon", src: i.icon, alt: "", width: 40, height: 40 }), h("div", {}, h("strong", {}, i.label), " ", h("span", { class: "dim" }, v.name), i.status === "new" ? h("div", { class: "dim small" }, "Open it to add a banner, screenshots and a description.") : null), h("a", { class: "btn small", href: "#/app/" + i.package }, "Open")));
      } catch (e) { oops(e); btn.disabled = false; }
    }
  }
}
