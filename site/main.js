"use strict";
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
/** Runs `on(true|false)` as an element comes into view or leaves, or the tab is hidden. */
function whileSeen(el, on) {
  let seen = false, now = false;
  const tell = () => { const v = seen && !document.hidden; if (v !== now) on(now = v); };
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; tell(); }).observe(el);
  document.addEventListener("visibilitychange", tell);
}

/* ---- the yard: app tiles shunting into whichever space is free, towards the pointer ---- */
(() => {
  const c = $("#yard"), x = c.getContext("2d"), hero = c.parentElement, P = 92, S = 78, R = 20;
  const inks = ["#1b191f", "#1b191f", "#1f1c23", "#1b191f", "#24212a", "#1f1c23"];
  let w, h, cols, rows, cell = [], gaps = [], moves = [], run = false, next = 0, mx = -1, my = -1;
  const size = () => {
    const d = Math.min(2, devicePixelRatio || 1); w = c.clientWidth; h = c.clientHeight; c.width = w * d; c.height = h * d; x.setTransform(d, 0, 0, d, 0, 0);
    cols = Math.ceil(w / P) + 1; rows = Math.ceil(h / P) + 1; moves = []; gaps = [];
    cell = Array.from({ length: cols * rows }, (_, i) => { const q = Math.abs(Math.sin(i * 12.9898 + 4) * 43758.5) % 1; return { ink: q > .965 ? "#E5398A" : q > .93 ? "#57515f" : q > .905 ? "#c9c4cc" : inks[i % inks.length], lit: 0 }; });
    const n = Math.max(4, Math.round(cols * rows / 22));
    for (let k = 0; k < n; k++) { const i = Math.floor(((k + .5) / n) * cols * rows + ((k * 7) % 5) - 2); if (cell[i]) { cell[i] = null; gaps.push(i); } }
    draw(0);
  };
  const box = (px, py, s) => { x.beginPath(); x.roundRect(px + (P - s) / 2, py + (P - s) / 2, s, s, R * s / S); x.fill(); };
  const shunt = () => {
    const g = gaps[Math.floor(Math.random() * gaps.length)], gx = g % cols, gy = Math.floor(g / cols);
    let nb = [[1, 0], [-1, 0], [0, 1], [0, -1]].map(([a, b]) => [gx + a, gy + b]).filter(([a, b]) => a >= 0 && b >= 0 && a < cols && b < rows).map(([a, b]) => b * cols + a).filter((i) => cell[i] && !moves.some((m) => m.to === i));
    if (!nb.length || moves.some((m) => m.to === g)) return;
    if (mx >= 0) nb.sort((a, b) => Math.hypot(a % cols - mx / P, Math.floor(a / cols) - my / P) - Math.hypot(b % cols - mx / P, Math.floor(b / cols) - my / P));
    const from = mx >= 0 && Math.random() < .65 ? nb[0] : nb[Math.floor(Math.random() * nb.length)];
    moves.push({ from, to: g, t0: performance.now(), tile: cell[from] }); cell[g] = cell[from]; cell[from] = null; gaps[gaps.indexOf(g)] = from;
  };
  function draw(t) {
    x.clearRect(0, 0, w, h);
    moves = moves.filter((m) => t - m.t0 < 320);
    if (run && t > next) { shunt(); next = t + (mx >= 0 ? 130 : 300); }
    cell.forEach((k, i) => {
      if (!k) return;
      let px = (i % cols) * P, py = Math.floor(i / cols) * P; const m = moves.find((v) => v.to === i);
      if (m) { const e = 1 - (1 - Math.min(1, (t - m.t0) / 320)) ** 3, fx = (m.from % cols) * P, fy = Math.floor(m.from / cols) * P; px = fx + (px - fx) * e; py = fy + (py - fy) * e; }
      const near = mx < 0 ? 0 : Math.max(0, 1 - Math.hypot(px + P / 2 - mx, py + P / 2 - my) / 210); k.lit += (near - k.lit) * .12;
      x.globalAlpha = 1; x.fillStyle = k.ink; box(px, py, S);
      if (k.lit > .02) { x.globalAlpha = k.lit * .5; x.fillStyle = "#E5398A"; box(px, py, S); }
    });
    x.globalAlpha = 1; if (run) requestAnimationFrame(draw);
  }
  addEventListener("resize", size); size();
  if (fine) { hero.addEventListener("pointermove", (e) => { const r = c.getBoundingClientRect(); mx = e.clientX - r.left; my = e.clientY - r.top; }, { passive: true }); hero.addEventListener("pointerleave", () => { mx = my = -1; }); }
  if (!reduce) whileSeen(hero, (v) => { run = v; if (v) requestAnimationFrame(draw); });
})();

/* ---- the headline's word is shunted out by the next one ---- */
const swap = $("#swap"), words = ["app", "game", "tool", "demo", "toy"];
if (!reduce) (async () => {
  await (document.fonts ? document.fonts.ready : null);
  for (let i = 1; ; i++) {
    await wait(2600);
    if (document.hidden) { i--; continue; }
    const old = swap.firstElementChild, from = old.getBoundingClientRect().width;
    swap.style.width = from + "px"; old.style.position = "absolute"; old.style.left = 0; old.className = "out";
    const s = document.createElement("span"); s.textContent = words[i % words.length]; s.className = "into"; swap.append(s);
    requestAnimationFrame(() => { swap.style.width = s.offsetWidth + "px"; });
    await wait(430); old.remove(); swap.style.width = "";
  }
})();

/* ---- made-up apps for the demo ---- */
const art = (bg, inner) => `<svg viewBox="0 0 100 100" aria-hidden="true"><rect width="100" height="100" rx="25" fill="${bg}"/>${inner}</svg>`;
const APPS = [
  { name: "Pocket Radio", v: "1.3.0", up: "1.4.0", file: "pocket-radio-1.4.0.apk", icon: art("#FFB82E", '<circle cx="50" cy="50" r="27" fill="none" stroke="#3b2200" stroke-width="9"/><circle cx="50" cy="50" r="9" fill="#3b2200"/>') },
  { name: "Tidepool", v: "2.0.3", up: "2.1.0", file: "tidepool-2.1.0.apk", icon: art("#0FA596", '<path d="M18 46q16-16 32 0t32 0M18 66q16-16 32 0t32 0" fill="none" stroke="#04302b" stroke-width="9" stroke-linecap="round"/>') },
  { name: "Rook", v: "1.3.2", up: "1.4.0", file: "rook-1.4.0.apk", icon: art("#F4F1F5", '<path d="M30 78V48l-6-6V24h12v8h8v-8h12v8h8v-8h12v18l-6 6v30z" fill="#1c1a1f"/>') },
];
$("#rows").innerHTML = APPS.map((a) => `<li>${a.icon}<div><b>${a.name}</b><small>${a.v}</small></div><em>Open</em></li>`).join("");
$("#ban").innerHTML = APPS[0].icon;
$("#gap").innerHTML = "<span></span><span></span><span class=hole></span><span></span>";

/* ---- the live demo: the agent publishes, the phone updates ---- */
(async () => {
  const stage = $("#stage"), term = $("#term"), ping = $("#ping"), tap = $("#tap"), phone = $(".phone");
  const done = (a) => `<b>› publish this build to AppYard</b>\n<i>●</i> ${a.file}\n<i>●</i> signed with the same key\n<i>●</i> wrote the release notes\n<b>${a.name} ${a.up} is in the store.</b>`;
  if (reduce) { term.innerHTML = done(APPS[0]); const li = $("#rows li"); $("em", li).textContent = "Update"; $("em", li).className = "up"; return; }
  let on = false; whileSeen(stage, (v) => { on = v; });
  const ready = async () => { while (!on) await wait(300); };
  for (let i = 0; ; i++) {
    const a = APPS[i % APPS.length], li = $$("#rows li")[i % APPS.length], b = $("em", li), small = $("small", li);
    if (i % APPS.length === 0) $$("#rows li").forEach((l, k) => { $("small", l).textContent = APPS[k].v; });
    await ready(); term.innerHTML = "<b></b>"; term.className = "typing";
    const ask = "› publish this build to AppYard", line = term.firstChild;
    for (let k = 1; k <= ask.length; k++) { line.textContent = ask.slice(0, k); await wait(26); }
    term.className = ""; await wait(450);
    for (const t of [`\n<i>●</i> ${a.file}`, "\n<i>●</i> signed with the same key", "\n<i>●</i> wrote the release notes", `\n<b>${a.name} ${a.up} is in the store.</b>`]) { term.insertAdjacentHTML("beforeend", t); await wait(560); }
    await ready();
    $("#ping-t").textContent = `${a.name} ${a.up}`; ping.classList.add("on"); $("#ban").innerHTML = a.icon;
    b.textContent = "Update"; b.className = "up"; await wait(1700); ping.classList.remove("on"); await wait(500);
    const p = phone.getBoundingClientRect(), r = b.getBoundingClientRect(), k = p.width / phone.offsetWidth;
    tap.style.left = (r.left + r.width / 2 - p.left) / k - phone.clientLeft + "px"; tap.style.top = (r.top + r.height / 2 - p.top) / k - phone.clientTop + "px"; tap.classList.remove("on"); void tap.offsetWidth; tap.classList.add("on"); await wait(260);
    b.textContent = "Installing"; b.className = "busy"; await wait(1400);
    b.textContent = "Open"; b.className = ""; small.textContent = a.up; await wait(1500);
  }
})();

/* ---- count-ups ---- */
const counts = new IntersectionObserver((es) => es.forEach((e) => {
  if (!e.isIntersecting) return; counts.unobserve(e.target);
  const to = +e.target.dataset.count, from = +(e.target.dataset.from || 0), t0 = performance.now();
  const step = (t) => { const k = Math.min(1, (t - t0) / 600); e.target.textContent = Math.round(from + (to - from) * (1 - (1 - k) ** 3)); if (k < 1) requestAnimationFrame(step); };
  if (!reduce) requestAnimationFrame(step);
}), { threshold: .6 });
$$("[data-count]").forEach((b) => counts.observe(b));

/* ---- feature tiles slide a little towards the pointer, like tiles with room to move ---- */
if (fine && !reduce) $$(".tile").forEach((el) => {
  el.addEventListener("pointermove", (e) => { const r = el.getBoundingClientRect(); el.style.setProperty("--tx", ((e.clientX - r.left) / r.width - .5) * 14 + "px"); el.style.setProperty("--ty", ((e.clientY - r.top) / r.height - .5) * 14 + "px"); }, { passive: true });
  el.addEventListener("pointerleave", () => { el.style.setProperty("--tx", "0px"); el.style.setProperty("--ty", "0px"); });
});

/* ---- screens ---- */
(() => {
  const tabs = $$(".tabs [role=tab]"), img = $("#shot-img"), phones = $("#shot-phones"), panel = $("#shot");
  const pick = (t, focus) => {
    tabs.forEach((x) => { x.setAttribute("aria-selected", String(x === t)); x.tabIndex = x === t ? 0 : -1; });
    panel.setAttribute("aria-labelledby", t.id);
    const phone = t.dataset.set === "phone"; phones.hidden = !phone; img.hidden = phone;
    if (!phone) { img.src = `assets/shots/${t.dataset.set}.webp`; img.alt = t.dataset.alt; }
    const el = phone ? phones : img; el.classList.remove("swapin"); void el.offsetWidth; el.classList.add("swapin");
    if (focus) t.focus();
  };
  tabs.forEach((t, i) => { t.onclick = () => pick(t); t.onkeydown = (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) pick(tabs[(i + d + tabs.length) % tabs.length], true); }; });
})();

/* ---- copy buttons, with a fallback for plain-HTTP pages ---- */
$$(".copy").forEach((b) => b.addEventListener("click", async () => {
  const text = $("code", b.parentElement).textContent; let ok = true;
  try { await navigator.clipboard.writeText(text); } catch { const t = document.createElement("textarea"); t.value = text; t.style.cssText = "position:fixed;opacity:0"; document.body.append(t); t.select(); ok = document.execCommand("copy"); t.remove(); }
  b.textContent = ok ? "Copied" : "Select and copy"; setTimeout(() => { b.textContent = "Copy"; }, 1600);
}));

/* ---- launch film reveal & player ---- */
(() => {
  const slab = $("#film-slab"), box = $("#film-box"), vid = $("#film-vid"), play = $("#film-play"), err = $("#film-err");
  if (!slab || !box || !vid || !play) return;
  if (reduce) slab.classList.add("seen");
  else new IntersectionObserver(([e], o) => { if (e.isIntersecting) { slab.classList.add("seen"); o.disconnect(); } }, { threshold: .12 }).observe(slab);
  const fail = () => { box.classList.remove("playing"); if (err) err.hidden = false; };
  play.addEventListener("click", () => {
    if (err) err.hidden = true;
    const p = vid.play();
    if (p && p.catch) p.catch(fail);
  });
  vid.addEventListener("play", () => box.classList.add("playing"));
  vid.addEventListener("ended", () => box.classList.remove("playing"));
  vid.addEventListener("error", fail);
  $("source", vid)?.addEventListener("error", fail);
})();
