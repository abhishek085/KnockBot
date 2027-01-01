// The map of what KnockBot knows: you in the middle, things around you, and the facts as lines.
import { el } from "./dom.js";
import { YOU } from "./memory.js";

export const MOST = 40;
const SVG = "http://www.w3.org/2000/svg";

// Which things to show, and from where each is reached first. The most used and latest come first.
export function spread(facts, things, types, most = MOST) {
  const use = facts.filter((f) => f.target), known = new Map(things.map((t) => [t.id, t])), worth = new Map();
  const weigh = (id, f) => { const w = worth.get(id) || [0, 0]; worth.set(id, [w[0] + f.used + (f.kind === "hard" ? 5 : 1), Math.max(w[1], f.at)]); };
  use.forEach((f) => { weigh(f.target, f); if (f.start !== YOU) weigh(f.start, f); });
  const order = [...worth.keys()].filter((id) => known.has(id)).sort((a, b) => worth.get(b)[0] - worth.get(a)[0] || worth.get(b)[1] - worth.get(a)[1]);
  const keep = new Set(order.slice(0, most)), root = { id: YOU, kids: [] }, nodes = new Map([[YOU, root]]);
  const kinds = Object.keys(types), rank = (id) => kinds.indexOf(known.get(id).type);
  const grow = (parent) => {
    const next = [];
    for (const f of use) {
      const other = f.start === parent.id ? f.target : f.target === parent.id ? f.start : null;
      if (other && keep.has(other) && !nodes.has(other)) { const n = { id: other, thing: known.get(other), by: f, kids: [] }; nodes.set(other, n); parent.kids.push(n); next.push(n); }
    }
    parent.kids.sort((a, b) => rank(a.id) - rank(b.id));
    return next;
  };
  for (let ring = [root]; ring.length;) ring = ring.flatMap(grow);
  for (const id of order) if (keep.has(id) && !nodes.has(id)) {  // not linked to you yet
    const n = { id, thing: known.get(id), by: null, kids: [] };
    nodes.set(id, n); root.kids.push(n);
    for (let ring = [n]; ring.length;) ring = ring.flatMap(grow);
  }
  root.kids.sort((a, b) => rank(a.id) - rank(b.id));
  return { root, nodes, left: order.length - keep.size };
}

const leaves = (n) => n.kids.length ? n.kids.reduce((s, k) => s + leaves(k), 0) : 1;
function place(n, from, to, depth, size) {
  const mid = (from + to) / 2, far = depth === 0 ? 0 : depth === 1 ? 0.56 : Math.min(0.86 + (depth - 2) * 0.1, 1);
  n.x = size.w / 2 + Math.cos(mid) * far * (size.w / 2 - (size.w < 600 ? 60 : 90));
  n.y = size.h / 2 + Math.sin(mid) * far * (size.h / 2 - 34);
  let at = from;
  for (const k of n.kids) { const part = (to - from) * leaves(k) / leaves(n); place(k, at, at + part, depth + 1, size); at += part; }
}
// Push apart what overlaps, a little at a time. You stay in the middle.
function settle(all, size) {
  for (let turn = 0; turn < 600; turn += 1) {
    let moved = false;
    for (let i = 0; i < all.length; i += 1) for (let j = i + 1; j < all.length; j += 1) {
      const a = all[i], b = all[j], dx = b.x - a.x, dy = b.y - a.y, ox = (a.w + b.w) / 2 + 14 - Math.abs(dx), oy = (a.h + b.h) / 2 + 12 - Math.abs(dy);
      if (ox <= 0 || oy <= 0) continue;
      moved = true;
      const flat = (ox < oy) !== (turn > 150 && turn % 5 === 0),  // stuck between two: try the other way
         push = (flat ? ox : oy) / 2 + 0.5, way = (flat ? dx : dy) < 0 ? -1 : 1;
      for (const [n, s] of [[a, -way], [b, way]]) if (n.id !== YOU) n[flat ? "x" : "y"] += s * push * (a.id === YOU || b.id === YOU ? 2 : 1);
    }
    for (const n of all) { n.x = Math.max(n.w / 2 + 4, Math.min(size.w - n.w / 2 - 4, n.x)); n.y = Math.max(n.h / 2 + 4, Math.min(size.h - n.h / 2 - 4, n.y)); }
    if (!moved) return;
  }
}

// chosen: the id of the open thing. open(id) shows one.
export function drawMap(box, { facts, things, types, name, chosen, open }) {
  const { nodes, left, root } = spread(facts, things, types), all = [...nodes.values()];
  const size = { w: Math.max(box.clientWidth, 320), h: Math.max(440, Math.min(900, 300 + all.length * 15)) };
  if (size.w < 600) size.h = Math.max(440, 200 + all.length * 52);
  const near = new Set(chosen ? facts.filter((f) => f.start === chosen || f.target === chosen).flatMap((f) => [f.start, f.target]) : []);
  const lines = document.createElementNS(SVG, "svg");
  lines.setAttribute("aria-hidden", "true");
  lines.setAttribute("width", size.w); lines.setAttribute("height", size.h);
  box.style.height = `${size.h}px`;
  for (const n of all) {
    const me = n.id === YOU;
    n.node = el("button", { type: "button", className: `spot ${me ? "me" : n.thing.type}${n.by && !n.by.sure ? " guess" : ""}${chosen && !near.has(n.id) && chosen !== n.id ? " far" : ""}`, attrs: { "aria-pressed": String(chosen === n.id) }, onclick: () => open(n.id) },
      el("b", { textContent: me ? name || "You" : n.thing.name }), !me && n.by?.link && n.by.target === n.id ? el("small", { textContent: n.by.link + (n.by.sure ? "" : "?") }) : null);
  }
  box.replaceChildren(lines, ...all.map((n) => n.node));
  for (const n of all) { n.w = n.node.offsetWidth; n.h = n.node.offsetHeight; }
  place(root, -Math.PI, Math.PI, 0, size);
  settle(all, size);
  for (const n of all) { n.node.style.left = `${n.x - n.w / 2}px`; n.node.style.top = `${n.y - n.h / 2}px`; }
  const seen = new Set();
  for (const f of facts) {
    const a = nodes.get(f.start), b = nodes.get(f.target), pair = [f.start, f.target].sort().join();
    if (!a || !b || seen.has(pair + f.sure)) continue;
    seen.add(pair + f.sure);
    const line = document.createElementNS(SVG, "path"), bend = a.id === YOU || b.id === YOU ? 0 : 0.12;
    line.setAttribute("d", `M${a.x} ${a.y}Q${(a.x + b.x) / 2 + (b.y - a.y) * bend} ${(a.y + b.y) / 2 - (b.x - a.x) * bend} ${b.x} ${b.y}`);
    line.setAttribute("class", `${f.sure ? "" : "guess"}${chosen ? f.start === chosen || f.target === chosen ? " on" : " far" : ""}`);
    lines.append(line);
  }
  return left;
}
