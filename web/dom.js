// Small helpers every screen uses.
export const $ = (id) => document.getElementById(id);
export const el = (tag, props = {}, ...kids) => {
  const { attrs, ...rest } = props;
  const node = Object.assign(document.createElement(tag), rest);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) node.setAttribute(k, v);
  node.append(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));
  return node;
};
// Replaces what a node holds, leaving out the parts that aren't there.
export const fill = (node, ...kids) => node.replaceChildren(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false && k !== ""));
// How many days ago a moment was, by the calendar where you are.
export const day = (t) => { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); return d.getTime(); };
export const daysAgo = (t) => Math.round((day(Date.now() / 1000) - day(t)) / 864e5);
export const when = (t) => daysAgo(t) < 1 ? new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
  : new Date(t * 1000).toLocaleDateString([], { month: "short", day: "numeric" });
export async function api(path, method = "GET", body) {
  let r;
  try {
    r = await fetch("/api/" + path, { method, headers: { "Content-Type": "application/json", "X-KnockBot": "1" }, body: body && JSON.stringify(body) });
  } catch { throw new Error("KnockBot isn't running. Start it, and this page picks up again."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : "That didn't work."), { status: r.status });
  return data;
}
let toastTimer = 0;
export function toast(words, { stay = false, href = "", seconds = 4.5 } = {}) {  // href adds an Open link
  const hide = () => ($("toast").hidden = true);
  clearTimeout(toastTimer);
  $("toast").replaceChildren(el("span", { textContent: words }), ...(href ? [el("a", { href, textContent: "Open", onclick: hide })] : []));
  $("toast").hidden = !words;
  if (words && !stay) toastTimer = setTimeout(hide, seconds * 1000);
}
export const said = (e) => toast(e.message);
