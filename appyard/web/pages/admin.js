import * as api from "../api.js";
import { ago, bytes, confirmBox, copy, dialog, field, h, oops, toast } from "../ui.js";
import { render, state } from "../app.js";

export async function adminPage() {
  const [users, invites, st] = await Promise.all([api.get("/users"), api.get("/invites"), api.get("/storage")]);
  const used = st.apks + st.icons + st.shots + (st.banners || 0) + st.trash + st.database, max = Math.max(1, ...st.apps.map((a) => a.bytes));
  return h("div", { class: "page narrow" }, h("h1", {}, "Admin"),
    h("section", {}, h("div", { class: "head" }, h("h2", {}, "People"), h("button", { class: "btn small", onclick: inviteBox }, "Invite someone")),
      h("ul", { class: "rows" }, users.map(person), invites.map((i) => h("li", {}, h("div", {}, i.email || "Anyone with the link", h("div", { class: "dim small" }, `Invited as ${i.role}, expires ${ago(i.expires)}`)),
        h("button", { class: "btn small ghost", onclick: () => api.del("/invites/" + i.id).then(render).catch(oops) }, "Cancel invite"))))),
    h("section", {}, h("h2", {}, "Storage"), h("p", { class: "dim" }, `${bytes(used)} used, ${bytes(st.disk.free)} free on the server's disk.`, st.trash ? ` ${bytes(st.trash)} of that is deleted versions, gone after 30 days.` : ""),
      h("ul", { class: "bars" }, st.apps.map((a) => h("li", {}, h("a", { href: "#/app/" + a.package }, a.label), h("span", { class: "meter" }, h("i", { style: { width: (a.bytes / max) * 100 + "%" } })), h("span", { class: "dim small" }, `${bytes(a.bytes)}, ${a.versions} version${a.versions === 1 ? "" : "s"}`))))));
}

function person(u) {
  const self = u.id === state.me.id, owner = u.role === "owner";
  const set = (b, t) => api.patch("/users/" + u.id, b).then(() => { toast(t, "good"); render(); }).catch(oops);
  return h("li", { class: u.disabled ? "off" : "" }, h("div", {}, u.name, self ? h("span", { class: "tag" }, "you") : null, h("div", { class: "dim small" }, `${u.email} · ${u.role}${u.disabled ? ", turned off" : ""} · signed in ${ago(u.last_login)}`)),
    self || owner ? null : h("div", { class: "row" },
      h("button", { class: "btn small ghost", onclick: () => set({ role: u.role === "admin" ? "member" : "admin" }, "Changed") }, u.role === "admin" ? "Make a member" : "Make an admin"),
      h("button", { class: "btn small ghost", onclick: () => set({ disabled: !u.disabled }, "Changed") }, u.disabled ? "Turn on" : "Turn off"),
      h("button", { class: "btn small ghost bad", onclick: () => confirmBox(`Delete ${u.name}'s account?`, "They're signed out everywhere. This can't be undone.", "Delete", async () => { await api.del("/users/" + u.id); render(); }) }, "Delete")));
}

function inviteBox() {
  const email = h("input", { type: "email", placeholder: "friend@example.com" });
  const role = h("select", {}, h("option", { value: "member" }, "Member: installs apps"), h("option", { value: "admin" }, "Admin: also publishes and invites"));
  dialog("Invite someone", h("div", { class: "stack" }, field("Email", email, "Leave it empty for a link anyone can use once."), field("Role", role)), [{ label: "Cancel" }, { label: "Make the link", primary: true, run: async () => {
    const r = await api.post("/invites", { email: email.value || null, role: role.value });
    const url = `${location.origin}/app/#/invite/${r.token}`;
    dialog("Invite link", h("div", { class: "stack" }, h("p", {}, "Send them this link. It works once, for 7 days."), h("code", { class: "block" }, url)), [{ label: "Copy the link", primary: true, run: () => copy(url) }]);
    render();
  } }]);
}
