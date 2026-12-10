import * as api from "../api.js";
import { ago, confirmBox, copy, dialog, field, h, oops, toast } from "../ui.js";
import { go, render, state } from "../app.js";

export async function accountPage() {
  const [keys, sessions] = await Promise.all([api.get("/keys"), api.get("/sessions")]);
  const cur = h("input", { type: "password", required: true, autocomplete: "current-password" }), nw = h("input", { type: "password", required: true, minlength: 8, autocomplete: "new-password" });
  const row = (k, kind) => h("li", {}, h("div", {}, k.name, k.scope === "read" ? h("span", { class: "tag" }, "read only") : null, k.current ? h("span", { class: "tag good" }, "this browser") : null,
    h("div", { class: "dim small" }, `${k.prefix}… · used ${ago(k.last_used)}`)),
  k.current ? null : h("button", { class: "btn small ghost", onclick: () => confirmBox(kind === "key" ? `Delete the key “${k.name}”?` : "Sign this device out?", kind === "key" ? "Anything using it stops working." : "It will have to sign in again.", kind === "key" ? "Delete" : "Sign out", async () => { await api.del("/keys/" + k.id); render(); }) }, kind === "key" ? "Delete" : "Sign out"));
  return h("div", { class: "page narrow" }, h("div", { class: "head" }, h("div", {}, h("h1", {}, state.me.name), h("p", { class: "dim" }, `${state.me.email} · ${state.me.role}`)),
    h("button", { class: "btn", onclick: async () => { await api.post("/auth/logout").catch(() => {}); state.me = null; go("#/"); render(); } }, "Sign out")),
  h("section", {}, h("div", { class: "head" }, h("h2", {}, "AI access"), h("button", { class: "btn small", onclick: newKey }, "New API key")),
    h("p", { class: "dim" }, "An API key lets an agent or a script use the store as you. Make one per agent."), keys.length ? h("ul", { class: "rows" }, keys.map((k) => row(k, "key"))) : h("p", { class: "dim small" }, "No keys yet.")),
  h("section", {}, h("h2", {}, "Signed-in devices"), h("ul", { class: "rows" }, sessions.map((s) => row(s, "session"))),
    h("button", { class: "btn small", onclick: () => api.post("/me/signout-all").then((r) => { toast(`Signed out ${r.signed_out} other device${r.signed_out === 1 ? "" : "s"}`, "good"); render(); }).catch(oops) }, "Sign out everywhere else")),
  h("section", {}, h("h2", {}, "Password"), h("form", { class: "stack slim", onsubmit: async (e) => { e.preventDefault(); try { await api.post("/me/password", { current: cur.value, new: nw.value }); toast("Password changed", "good"); render(); } catch (x) { oops(x); } } },
    field("Current password", cur), field("New password", nw, "At least 8 characters. Other devices are signed out."), h("button", { class: "btn", type: "submit" }, "Change the password"))));
}

function newKey() {
  const name = h("input", { placeholder: "Claude Code on my laptop", required: true });
  const scope = h("select", {}, h("option", { value: "full" }, "Full: can publish"), h("option", { value: "read" }, "Read only"));
  dialog("New API key", h("div", { class: "stack" }, field("Name", name), field("What it can do", scope)), [{ label: "Cancel" }, { label: "Make the key", primary: true, run: async () => {
    const k = await api.post("/keys", { name: name.value || "API key", scope: scope.value });
    const cmd = `claude mcp add --scope user --transport http apkyard ${location.origin}/mcp --header "Authorization: Bearer ${k.token}"`;
    dialog("Your new key", h("div", { class: "stack" }, h("p", {}, "Copy it now: it's only shown once."), h("code", { class: "block" }, k.token), h("button", { type: "button", class: "btn small", onclick: () => copy(k.token) }, "Copy the key"),
      h("p", {}, "To connect Claude Code, run:"), h("code", { class: "block" }, cmd)), [{ label: "Done" }, { label: "Copy the command", primary: true, run: async () => { await copy(cmd); return false; } }]);
    render();
  } }]);
}
