// The store's line icons, drawn on a 24 grid.
const PATHS = {
  home: "M4 11 12 4l8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z",
  chart: "M5 20v-7M12 20V5M19 20v-10",
  grid: "M5 4h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM14 4h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM5 13h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1zM14 13h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-5a1 1 0 0 1-1-1v-5a1 1 0 0 1 1-1z",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon: "M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z",
  device: "M4 5h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM9 21h6M12 17v4",
  download: "M12 4v11M7 11l5 5 5-5M5 20h14",
  share: "M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8.6 13.5l6.8 4M15.4 6.5l-6.8 4",
  qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 18h2v2h-2zM18 14h2M14 18v2",
  edit: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  upload: "M12 20V9M7 13l5-5 5 5M5 4h14",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  shield: "M12 3l8 3v6c0 4.5-3.2 7.7-8 9-4.8-1.3-8-4.5-8-9V6z",
  person: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6",
  left: "M15 5l-7 7 7 7", right: "M9 5l7 7-7 7", back: "M20 12H5M11 5l-7 7 7 7", forward: "M4 12h15M13 5l7 7-7 7",
  out: "M9 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4M15 8l4 4-4 4M19 12H9",
  close: "M6 6l12 12M18 6L6 18", globe: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18",
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5", info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5v.1",
  note: "M6 3h9l4 4v14H6zM9 11h7M9 15h7", play: "M7 4l13 8-13 8z", wrench: "M14.5 6.5a4.5 4.5 0 0 0-6 6L3.5 17.5l3 3 5-5a4.5 4.5 0 0 0 6-6l-3 3-3-3z",
  palette: "M12 3a9 9 0 1 0 0 18c1.5 0 2-1 2-2s-.8-1.500-.8-2.500 1-1.500 2-1.500H18a3 3 0 0 0 3-3c0-5-4-9-9-9zM7.500 11v.1M10 7.500v.1M15 7.500v.1",
  chat: "M4 5h16v11H9l-5 4z", heart: "M12 20s-8-5-8-11a4.500 4.500 0 0 1 8-2.800A4.500 4.500 0 0 1 20 9c0 6-8 11-8 11z", cap: "M2 9l10-5 10 5-10 5zM6 11.500V17c3.500 2.500 8.500 2.500 12 0v-5.500", game: "M7 8h10a5 5 0 0 1 1 9.900c-1.500.2-2.500-1.900-4-1.900h-4c-1.500 0-2.500 2.100-4 1.900A5 5 0 0 1 7 8zM8 11v3M6.500 12.500h3M16 12.500v.1", box: "M12 3l8 4.500v9L12 21l-8-4.500v-9zM4 7.500l8 4.500 8-4.500M12 12v9",
};
const STAR = "M12 2.500l2.900 6.200 6.600.8-4.900 4.600 1.300 6.700L12 17.500l-5.900 3.300 1.300-6.700L2.500 9.500l6.600-.8z";
const NS = "http://www.w3.org/2000/svg";

export function icon(name, size = 22) {
  const s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", size); s.setAttribute("height", size);
  s.setAttribute("aria-hidden", "true"); s.setAttribute("class", "ic" + (name === "star" ? " star" : ""));
  p.setAttribute("d", name === "star" ? STAR : PATHS[name] || PATHS.box);
  s.append(p);
  return s;
}

const CATEGORY = { productivity: "note", tools: "wrench", entertainment: "play", "developer tools": "code", "art & design": "palette", communication: "chat", health: "heart", education: "cap", games: "game", music: "play", utilities: "wrench" };
export const CATEGORIES = ["Productivity", "Tools", "Developer tools", "Entertainment", "Art & design", "Communication", "Education", "Games", "Health"];
export const categoryIcon = (c, size) => icon(CATEGORY[c.toLowerCase()] || "box", size);
