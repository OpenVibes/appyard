import * as api from "../api.js";
import { field, h } from "../ui.js";
import { go, render, state } from "../app.js";

function card(title, text, fields, label, submit, ...after) {
  const err = h("p", { class: "err", role: "alert" });
  const btn = h("button", { class: "btn primary wide", type: "submit" }, label);
  return h("div", { class: "gate" }, h("form", { class: "gate-card", onsubmit: async (e) => {
    e.preventDefault(); err.textContent = ""; btn.disabled = true;
    try { await submit(Object.fromEntries(new FormData(e.target))); } catch (x) { err.textContent = x.message; } finally { btn.disabled = false; }
  } }, h("img", { src: "icon.svg", alt: "", width: 64, height: 64 }), h("h1", {}, title), h("p", { class: "dim" }, text), ...fields, err, btn, ...after));
}
const email = () => field("Email", h("input", { name: "email", type: "email", required: true, autocomplete: "username", autofocus: true }));
const pass = (ac, hint) => field("Password", h("input", { name: "password", type: "password", required: true, minlength: ac === "new-password" ? 8 : 1, autocomplete: ac }), hint);
const name = () => field("Name", h("input", { name: "name", autocomplete: "name" }));
const enter = async (r) => { state.me = r.user; go("#/"); await render(); };

export const signIn = (open) => card("Apkyard", "Every app you build, one tap away.", [email(), pass("current-password")], "Sign in",
  async (v) => enter(await api.post("/auth/login", { ...v, device: "Browser" })),
  open ? h("button", { class: "link", type: "button", onclick: (e) => e.target.closest(".gate").replaceWith(join()) }, "Make an account") : null);
const join = () => card("Make an account", "This server lets anyone who can reach it join.", [name(), email(), pass("new-password", "At least 8 characters.")], "Make the account",
  async (v) => enter(await api.post("/auth/register", v)));
export const firstRun = () => card("Welcome to Apkyard", "Make the first account. It owns this store: it publishes apps and invites people.",
  [name(), email(), pass("new-password", "At least 8 characters.")], "Make the owner account", async (v) => enter(await api.post("/auth/register", v)));
export const invite = (token) => card("You're invited", "Set a password to join this app store.", [name(), email(), pass("new-password", "At least 8 characters.")], "Join",
  async (v) => enter(await api.post("/invites/use", { ...v, token })));
export const reset = (token) => card("New password", "Pick a new password for your account.", [pass("new-password", "At least 8 characters.")], "Set the password",
  async (v) => enter(await api.post("/invites/use", { ...v, token })));
