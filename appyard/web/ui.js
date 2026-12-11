import { icon } from "./icons.js";

// Small DOM helpers. Text is always set as text, never as HTML.
export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "style" && typeof v === "object") for (const [p, x] of Object.entries(v)) p.startsWith("--") ? el.style.setProperty(p, x) : (el.style[p] = x);
    else if (k in el && !["list", "form", "type"].includes(k) && typeof v !== "string") el[k] = v;
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false));
  return el;
}

export const $ = (s, r = document) => r.querySelector(s);

export function toast(text, kind = "") {
  const t = h("div", { class: "toast " + kind }, text);
  $("#toasts").append(t);
  setTimeout(() => t.classList.add("out"), 3600);
  setTimeout(() => t.remove(), 4000);
}
export const oops = (e) => toast(e.message || String(e), "bad");

export function bytes(n) {
  if (n < 1000) return n + " B";
  for (const u of ["KB", "MB", "GB", "TB"]) { n /= 1000; if (n < 1000) return (n < 10 ? n.toFixed(1) : Math.round(n)) + " " + u; }
}
const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
export function ago(sec) {
  if (!sec) return "never";
  const d = sec - Date.now() / 1000, a = Math.abs(d);
  if (a < 60) return "just now";
  if (a < 3600) return rtf.format(Math.round(d / 60), "minute");
  if (a < 86400) return rtf.format(Math.round(d / 3600), "hour");
  if (a < 86400 * 30) return rtf.format(Math.round(d / 86400), "day");
  return new Date(sec * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
export const day = (sec) => new Date(sec * 1000).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
export const date = (sec) => new Date(sec * 1000).toLocaleString();
const SDK = { 21: "5", 22: "5.1", 23: "6", 24: "7", 25: "7.1", 26: "8", 27: "8.1", 28: "9", 29: "10", 30: "11", 31: "12", 32: "12L", 33: "13", 34: "14", 35: "15", 36: "16", 37: "17" };
export const android = (sdk) => (sdk ? `Android ${SDK[sdk] || "SDK " + sdk}+` : "");
export const iconUrl = (sha) => (sha ? `/api/v1/icons/${sha}.png` : "icon.svg");

// A safe, tiny Markdown: headings, bullets, paragraphs, **bold**, *italic*, `code`, links (http/https only).
export function markdown(src) {
  const out = h("div", { class: "md" });
  let list = null, para = null;
  for (const line of (src || "").replace(/\r/g, "").split("\n")) {
    const li = line.match(/^\s*[-*]\s+(.*)/), hd = line.match(/^#{1,4}\s+(.*)/);
    if (li) { if (!list) out.append((list = h("ul"))); list.append(h("li", {}, inline(li[1]))); para = null; continue; }
    list = null;
    if (hd) { out.append(h("h4", {}, inline(hd[1]))); para = null; continue; }
    if (!line.trim()) { para = null; continue; }
    if (!para) out.append((para = h("p"))); else para.append(h("br"));
    para.append(...inline(line));
  }
  return out;
}
function inline(s) {
  const out = []; let last = 0;
  for (const m of s.matchAll(/\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|\*([^*]+)\*/g)) {
    if (m.index > last) out.push(s.slice(last, m.index));
    if (m[1]) out.push(h("strong", {}, m[1]));
    else if (m[2]) out.push(h("code", {}, m[2]));
    else if (m[3]) out.push(h("a", { href: m[4], target: "_blank", rel: "noreferrer" }, m[3]));
    else out.push(h("em", {}, m[5]));
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}

export async function copy(text, done = "Copied") {
  try { await navigator.clipboard.writeText(text); } catch {  // plain-HTTP pages have no Clipboard API
    const t = h("textarea", { style: { position: "fixed", opacity: 0 } }); t.value = text;
    document.body.append(t); t.select(); document.execCommand("copy"); t.remove();
  }
  toast(done, "good");
}

export function dialog(title, body, actions = []) {
  const d = h("dialog", { class: "dlg", "aria-label": title });
  const close = () => d.close();
  d.append(h("form", { method: "dialog", class: "dlg-in", onsubmit: (e) => e.preventDefault() },
    h("header", {}, h("h2", {}, title), h("button", { type: "button", class: "x", "aria-label": "Close", onclick: close }, icon("close", 20))),
    h("div", { class: "dlg-body" }, body),
    actions.length ? h("footer", {}, actions.map((a) => h("button", {
      type: a.primary ? "submit" : "button", class: "btn " + (a.primary ? "primary" : a.danger ? "danger" : ""),
      onclick: async (e) => {
        e.preventDefault();
        const b = e.currentTarget; b.disabled = true;
        try { if (await a.run?.() !== false) close(); } catch (err) { oops(err); } finally { b.disabled = false; }
      } }, a.label))) : null));
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", (e) => e.target === d && close());
  document.body.append(d); d.showModal();
  return { el: d, close };
}
export const confirmBox = (title, text, label, run) =>
  dialog(title, h("p", {}, text), [{ label: "Cancel" }, { label, danger: true, run }]);

export function field(label, input, hint) {
  return h("label", { class: "field" }, h("span", {}, label), input, hint ? h("small", {}, hint) : null);
}
export const empty = (title, text, ...more) => h("div", { class: "empty" }, h("img", { src: "icon.svg", alt: "", width: 56, height: 56 }), h("h1", {}, title), h("p", {}, text), ...more);
