// Shared by the Files, Bots and Workflows screens: dialogs, an editor with history, and safe previews.
import { $, api, el, said, toast, when } from "./dom.js";

export const icon = (d) => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); const p = document.createElementNS(s.namespaceURI, "path"); p.setAttribute("d", d); s.append(p); return s; };
export const ICONS = { folder: "M3 6.500h6l2 2.500h10v10H3z", file: "M6 3h8l4 4v14H6zM14 3v4h4", lock: "M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3", hidden: "M3 12s3.500-6 9-6 9 6 9 6-3.500 6-9 6-9-6-9-6zM4 4l16 16", open: "M9 6l6 6-6 6", up: "M12 16V5M7 10l5-5 5 5M4 19h16", plus: "M12 5v14M5 12h14", back: "M15 5l-7 7 7 7" };
export function size(b) {
  if (b < 1000) return `${b} ${b === 1 ? "byte" : "bytes"}`;
  const i = Math.min(3, Math.floor(Math.log10(b) / 3)), n = b / 1000 ** i;
  return `${n < 10 ? n.toFixed(1) : Math.round(n)} ${["", "KB", "MB", "GB"][i]}`;
}
export const button = (text, onclick, more = "") => el("button", { type: "button", className: `btn ${more}`, textContent: text, onclick });

// A question in a dialog. Resolves to true, or to the text if it has an input; null when you back out.
export function ask({ title, about, yes = "OK", input, danger }) {
  return new Promise((done) => {
    const box = input === undefined ? null : el("input", { value: input, autocomplete: "off", spellcheck: false, attrs: { "aria-label": title } });
    const d = el("dialog", { className: "ask" }, el("form", { method: "dialog", onsubmit: (e) => { e.preventDefault(); if (box && !box.value.trim()) return; d.close("yes"); } }, el("h2", { textContent: title }), about ? el("p", { className: "soft", textContent: about }) : null, box,
      el("div", { className: "row" }, button("Cancel", () => d.close()), el("button", { className: `btn ${danger ? "danger" : "main"}`, textContent: yes }))));
    d.addEventListener("close", () => { d.remove(); done(d.returnValue === "yes" ? (box ? box.value.trim() : true) : null); });
    document.body.append(d);
    d.showModal();
    if (box) { box.focus(); const dot = input.lastIndexOf("."); box.setSelectionRange(input.lastIndexOf("/") + 1, dot > input.lastIndexOf("/") + 1 ? dot : input.length); }
  });
}

// ---- text you can edit. Only you change what is in the box: a refresh never does
const unsaved = new Map();
addEventListener("beforeunload", (e) => { if (unsaved.size) e.preventDefault(); });
export const dirty = (key) => unsaved.has(key);
export const prefill = (key, text) => unsaved.set(key, text);  // opens in the editor, not saved yet
export function editor({ key, text, label, versions = [], save, placeholder = "" }) {
  const box = el("textarea", { className: "write", value: unsaved.get(key) ?? text, placeholder, attrs: { "aria-label": label } });
  const go = el("button", { type: "button", className: "btn main", textContent: "Save" }), undo = button("Undo changes", () => { box.value = text; mark(); box.focus(); }, "quiet"), says = el("span", { className: "soft", attrs: { role: "status" } });
  const mark = () => { const changed = box.value !== text; go.disabled = undo.hidden = !changed; undo.hidden = !changed; if (changed) unsaved.set(key, box.value); else unsaved.delete(key); };
  go.onclick = async () => {
    const now = box.value;
    go.disabled = true;
    try { await save(now); text = now; says.textContent = "Saved"; setTimeout(() => (says.textContent = ""), 2500); } catch (e) { said(e); }
    mark();
  };
  box.oninput = mark;
  box.onkeydown = (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (!go.disabled) go.click(); } };
  mark();
  return el("div", { className: "editor" }, box, el("div", { className: "row" }, go, undo, says, history(versions, (t) => { box.value = t; mark(); box.focus(); toast("The old text is in the editor. Save to bring it back."); })));
}
export function history(versions, use) {
  if (!versions.length) return null;
  return el("details", { className: "history" }, el("summary", { textContent: versions.length > 1 ? `${versions.length} older versions` : "1 older version" }), el("ul", {}, versions.map((v) => el("li", {}, el("span", { textContent: `Until ${when(v.at)}, ${size(v.size)}` }),
    button(use ? "Look at it" : "Bring it back", async () => {
      try {
        if (use) { const old = await api("versions/" + v.id); if (old.text === null) throw new Error("That version isn't text."); use(old.text); }
        else { await api(`versions/${v.id}/restore`, "POST"); toast("Brought back"); }
      } catch (e) { said(e); }
    }, "quiet")))));
}

// ---- previews. Everything becomes text nodes, so nothing in a file can run
function inline(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s<>"'`)\]]*[^\s<>"'`)\].,;:!?])/).map((t, i) => {
    if (!(i % 2)) return t;
    if (t[0] === "*") return el("b", { textContent: t.slice(2, -2) });
    if (t[0] === "`") return el("code", { textContent: t.slice(1, -1) });
    const plain = t.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
    const [, name, href] = t[0] === "[" ? t.match(/^\[([^\]]+)\]\((.+)\)$/) : ["", plain.length > 48 ? plain.slice(0, 47) + "…" : plain, t];
    return el("a", { href, textContent: name, target: "_blank", rel: "noopener noreferrer" });
  });
}
const grid = (rows) => el("div", { className: "scroll" }, el("table", { className: "sheet" }, el("thead", {}, el("tr", {}, rows[0].map((c) => el("th", { attrs: { scope: "col" } }, inline(c))))), el("tbody", {}, rows.slice(1).map((r) => el("tr", {}, r.map((c) => el("td", {}, inline(c))))))));
export function markdown(text) {
  const out = el("article", { className: "prose" }), lines = text.replace(/\r/g, "").split("\n");
  let list = null, para = [];
  const flush = () => { if (para.length) out.append(el("p", {}, inline(para.join(" ")))); para = []; };
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i], item = line.match(/^(\s*)([-*+]|\d+[.)])\s+(?:\[([ xX])\]\s+)?(.*)/), head = line.match(/^(#{1,6})\s+(.*)/);
    if (item) {
      flush();
      const kind = /\d/.test(item[2]) ? "ol" : "ul";
      if (list?.tagName.toLowerCase() !== kind) out.append(list = el(kind));
      const li = el("li", {}, item[3] !== undefined ? (item[3] === " " ? "☐ " : "☑ ") : null, inline(item[4]));
      li.style.marginLeft = `${Math.min(item[1].length, 8) * 8}px`;
      if (item[3] !== undefined) li.style.listStyle = "none";
      list.append(li);
      continue;
    }
    list = null;
    if (/^```/.test(line)) {
      flush();
      const code = [];
      while (++i < lines.length && !/^```/.test(lines[i])) code.push(lines[i]);
      out.append(el("pre", { textContent: code.join("\n") }));
    } else if (/^\s*\|.*\|\s*$/.test(line)) {
      flush();
      const rows = [];
      for (; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i += 1) { const cells = lines[i].trim().slice(1, -1).split("|").map((c) => c.trim()); if (!cells.every((c) => /^:?-+:?$/.test(c))) rows.push(cells); }
      i -= 1;
      if (rows.length) out.append(grid(rows));
    } else if (head) { flush(); out.append(el(`h${Math.min(6, head[1].length + 1)}`, {}, inline(head[2]))); }
    else if (line.trim()) para.push(line.trim());
    else flush();
  }
  flush();
  return out;
}
export function table(text, tab) {
  const rows = [[""]], gap = tab ? "\t" : ",";
  let quoted = false;
  for (let i = 0; i < text.length && rows.length <= 1001; i += 1) {
    const c = text[i], row = rows.at(-1);
    if (quoted) { if (c !== '"') row[row.length - 1] += c; else if (text[i + 1] === '"') { row[row.length - 1] += c; i += 1; } else quoted = false; }
    else if (c === '"' && !row.at(-1)) quoted = true;
    else if (c === gap) row.push("");
    else if (c === "\n") rows.push([""]);
    else if (c !== "\r") row[row.length - 1] += c;
  }
  const full = rows.filter((r) => r.some(Boolean));
  if (!full.length) return el("p", { className: "soft", textContent: "This table is empty." });
  return el("div", {}, grid(full.slice(0, 1000)), full.length > 1000 ? el("p", { className: "soft small", textContent: "The first 1,000 rows." }) : null);
}

// Which part a narrow window shows: the list, or what you picked from it.
export const picked = (screen, yes) => $(screen).classList.toggle("picked", yes);
