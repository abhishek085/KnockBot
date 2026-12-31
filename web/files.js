// The Files screen: the folder tree, and one file or folder next to it.
import { $, api, el, fill, said, toast, when } from "./dom.js";
import { face } from "./faces.js";
import { ICONS, ask, button, dirty, editor, history, icon, markdown, picked, size, table } from "./pane.js";

const at = (path) => path.split("/").map(encodeURIComponent).join("/");
const link = (path) => "#files/" + at(path);
const base = (path) => path.slice(path.lastIndexOf("/") + 1);
const dir = (path) => path.slice(0, Math.max(0, path.lastIndexOf("/")));
const open = new Set();
let tree = null, state = null, tools = null, current = "", shown = "", mode = "look";

export async function showFiles(parts, now, with_) {
  state = now; tools = with_;
  try { current = parts.map(decodeURIComponent).join("/"); } catch { current = ""; }
  for (let up = dir(current); up; up = dir(up)) open.add(up);
  picked("files", Boolean(current));
  await refreshFiles(now);
}
export async function refreshFiles(now) {
  state = now;
  try { tree = await api("files"); } catch (e) { return said(e); }
  drawTree();
  await drawPane();
}

function row(node, depth, find) {
  const folder = node.kids !== undefined, isOpen = find || open.has(node.path);
  const line = el("div", { className: "leaf" + (node.level === "hidden" ? " dim" : ""), attrs: { "aria-current": node.path === current ? "true" : null } },
    folder ? el("button", { type: "button", className: "twist" + (isOpen ? " on" : ""), attrs: { "aria-label": `${isOpen ? "Close" : "Open"} ${node.path}`, "aria-expanded": String(isOpen) }, onclick: () => { if (open.has(node.path)) open.delete(node.path); else open.add(node.path); drawTree(); } }, icon(ICONS.open)) : el("i", { className: "twist" }),
    el("a", { href: link(node.path), draggable: true, onclick: () => { if (folder) open.add(node.path); } }, icon(folder ? ICONS.folder : ICONS.file), el("span", { textContent: base(node.path) })),
    node.level !== "edit" ? el("span", { className: "mark", title: node.level === "read" ? "Bots only read this" : "Bots don't see this" }, icon(node.level === "read" ? ICONS.lock : ICONS.hidden)) : null,
    node.bot ? el("span", { className: "mark", title: `${tools.botOf(node.bot).name} made this` }, face(tools.botOf(node.bot), 22)) : null);
  line.style.paddingLeft = `${depth * 16}px`;
  line.ondragstart = (e) => { e.dataTransfer.setData("text/x-knockbot", node.path); e.dataTransfer.effectAllowed = "move"; };
  if (folder) dropZone(line, node.path);
  return [line, ...(folder && isOpen ? node.kids.flatMap((k) => row(k, depth + 1, find)) : [])];
}
function drawTree() {
  const find = $("findfile").value.trim().toLowerCase(), top = $("tree").scrollTop, held = document.activeElement?.closest?.("#tree") && [document.activeElement.tagName, document.activeElement.getAttribute("aria-label"), document.activeElement.getAttribute("href")].join();
  const nodes = new Map([["", { path: "", kids: [] }]]);
  for (const f of tree.folders) nodes.set(f.path, { ...f, kids: [] });
  for (const f of tree.folders) nodes.get(dir(f.path))?.kids.push(nodes.get(f.path));
  for (const f of tree.files) if (!find || f.path.toLowerCase().includes(find)) nodes.get(dir(f.path))?.kids.push(f);
  const keep = (n) => n.kids === undefined || (n.kids = n.kids.filter(keep)).length || n.path.toLowerCase().includes(find);
  const top_ = nodes.get("");
  if (find) top_.kids = top_.kids.filter(keep);
  $("tree").replaceChildren(...top_.kids.flatMap((n) => row(n, 0, find)));
  if (!top_.kids.length) $("tree").append(el("p", { className: "soft none", textContent: find ? "No file with that name." : "No files yet. Drop some here, or ask a bot to save something." }));
  $("tree").scrollTop = top;
  if (held) [...$("tree").querySelectorAll("a, button")].find((n) => [n.tagName, n.getAttribute("aria-label"), n.getAttribute("href")].join() === held)?.focus({ preventScroll: true });
}

// ---- the file or folder you picked
async function drawPane() {
  const path = current, pane = $("filepane");
  const folder = tree.folders.find((f) => f.path === path), info = tree.files.find((f) => f.path === path);
  if (path && !folder && !info) {
    if (dirty("file:" + path)) return;  // it's gone, but your words aren't
    shown = "";
    return fill(pane, head("", "It isn't here any more"), el("p", { className: "soft", textContent: "It was moved, renamed or deleted." }), await gone());
  }
  if (!info) { shown = ""; return drawFolder(folder); }
  const key = JSON.stringify([info.path, info.size, info.at, info.level, info.title, mode]);
  if (key === shown || (dirty("file:" + path) && shown.startsWith(JSON.stringify([info.path]).slice(0, -1)))) return;
  let file;
  try { file = await api("file/" + at(path)); } catch (e) { return said(e); }
  if (path !== current) return;
  shown = key;
  const end = base(path).split(".").pop().toLowerCase(), nice = file.kind === "text" && ["md", "csv", "tsv"].includes(end), looking = nice && mode === "look" && !dirty("file:" + path);
  const by = info.bot ? el("span", { className: "by" }, face(tools.botOf(info.bot), 24), info.job ? el("span", {}, `${tools.botOf(info.bot).name} made it in `, el("a", { href: `#job/${info.job}`, textContent: info.title })) : `${tools.botOf(info.bot).name} made it`) : null;
  const body = file.kind === "picture" ? el("img", { className: "shown", src: `/api/picture/${at(path)}?${info.at}`, alt: base(path) })
    : file.kind === "pdf" ? el("div", { className: "sheets" }, Array.from({ length: Math.min(file.pages, 200) }, (_, i) => el("img", { loading: "lazy", src: `/api/page/${at(path)}?n=${i}&t=${info.at}`, alt: `Page ${i + 1} of ${file.pages}` })))
    : file.kind === "other" ? el("p", { className: "soft none", textContent: file.why })
    : looking ? (end === "md" ? markdown(file.text) : table(file.text, end === "tsv"))
    : file.cut ? el("div", {}, el("p", { className: "soft", textContent: "This file is long, so you see its start. Download it to read the rest." }), el("pre", { className: "plain", textContent: file.text }))
    : editor({ key: "file:" + path, text: file.text, label: base(path), versions: file.versions, save: async (text) => { const r = await api("file/" + at(path), "PUT", { text, was: file.mark }); file.mark = r.mark; } });
  const scroll = pane.scrollTop;
  fill(pane, head(path, base(path), info), el("p", { className: "facts-line" }, `${size(info.size)}, changed ${when(info.at)}`, by), access(path, file),
    nice && !file.cut ? el("div", { className: "segments", attrs: { role: "group", "aria-label": "View" } }, [["look", "Read"], ["edit", "Edit"]].map(([m, t]) => el("button", { type: "button", textContent: t, attrs: { "aria-pressed": String(looking === (m === "look")) }, onclick: () => { if (m === "look" && dirty("file:" + path)) return toast("Save or undo your changes first."); mode = m; shown = ""; drawPane(); } }))) : null,
    body, ...(file.kind !== "text" || looking || file.cut ? [history(file.versions, null)].filter(Boolean) : []));
  pane.scrollTop = scroll;
}
function head(path, name, file) {
  return el("header", {}, el("a", { className: "btn ghost back", href: "#files", attrs: { "aria-label": "Back to all files" } }, icon(ICONS.back)), el("div", {}, dir(path) ? el("small", { textContent: dir(path).replaceAll("/", " / ") }) : null, el("h1", { textContent: name })),
    path ? el("div", { className: "row" }, file ? button("Ask a bot", () => tools.startWith(`Read ${path} in my shared folder and `)) : null, button("Rename or move", () => rename(path)),
      file ? el("a", { className: "btn", href: "/api/download/" + at(path), attrs: { download: base(path) }, textContent: "Save to Mac", title: "Saves a copy outside KnockBot" }) : null, button("Delete", () => remove(path, file), "quiet")) : null);
}
const LEVEL = { edit: "Edit it", read: "Only read it", hidden: "Not see it" };
function access(path, item) {
  const above = item.own === "edit" && item.level !== "edit";
  return el("div", { className: "may" }, el("span", { textContent: "Bots may" }), el("div", { className: "segments", attrs: { role: "group", "aria-label": "What bots may do" } }, Object.entries(LEVEL).map(([l, t]) => el("button", { type: "button", textContent: t, disabled: above && l === "edit", attrs: { "aria-pressed": String(item.level === l) }, onclick: () => api("access/" + at(path), "PUT", { level: l }).then(() => { shown = ""; }).catch(said) }))),
    above ? el("small", { className: "soft", textContent: "Its folder decides this." }) : null);
}
async function drawFolder(folder) {
  const path = folder?.path || "", pane = $("filepane");
  const inside = (f) => dir(f.path) === path, folders = tree.folders.filter(inside), files = tree.files.filter(inside);
  const total = tree.files.filter((f) => !path || f.path.startsWith(path + "/"));
  const own = path ? { level: folder.level, own: folder.level !== "edit" && tree.folders.find((f) => f.path === dir(path))?.level === folder.level ? "edit" : folder.level } : null;
  const bin = path ? null : await gone();
  if (path !== current) return;
  fill(pane, head(path, path ? base(path) : "Files"), el("p", { className: "facts-line", textContent: path ? `${total.length} ${total.length === 1 ? "file" : "files"}, ${size(total.reduce((a, f) => a + f.size, 0))}` : "This folder lives inside KnockBot's container. Bots can reach these files and nothing else on your Mac." }), ...(own ? [access(path, own)] : []),
    el("div", { className: "row" }, el("button", { type: "button", className: "btn", onclick: () => choose(path) }, icon(ICONS.up), "Add files"), button("New file", () => newFile(path)), button("New folder", () => newFolder(path))),
    el("div", { className: "drop" }, folders.length + files.length ? el("div", { className: "tiles" }, [...folders, ...files].map((f) => el("a", { className: "tile" + (f.level === "hidden" ? " dim" : ""), href: link(f.path) }, icon(f.size === undefined ? ICONS.folder : ICONS.file), el("b", { textContent: base(f.path) }), el("small", { textContent: f.size === undefined ? "Folder" : `${size(f.size)}, ${when(f.at)}` }))))
      : el("p", { className: "soft none", textContent: "Nothing here yet. Drop files here, or add them with the button." })), ...(bin ? [bin] : []));
  dropZone(pane, path);
}
async function gone() {
  let files = [];
  try { files = (await api("deleted")).files; } catch { /* the list can wait */ }
  if (!files.length) return "";
  return el("details", { className: "history bin" }, el("summary", { textContent: `Deleted in the last 30 days (${files.length})` }), el("ul", {}, files.map((f) => el("li", {}, el("span", { textContent: `${f.path}, ${when(f.at)}` }), button("Bring it back", async () => { try { await api(`versions/${f.id}/restore`, "POST"); location.hash = link(f.path); } catch (e) { said(e); } }, "quiet")))));
}

// ---- doing things
async function rename(path) {
  const to = await ask({ title: "Rename or move", about: "Write a folder in front of the name to move it, such as Trips/list.txt.", input: path, yes: "Save" });
  if (!to || to === path) return;
  if (dirty("file:" + path)) return toast("Save or undo your changes first.");
  try { const r = await api("move", "POST", { path, to }); location.hash = link(r.path); } catch (e) { said(e); }
}
async function remove(path, file) {
  if (!await ask({ title: `Delete ${base(path)}?`, about: file ? "You can bring it back for 30 days." : "Everything inside goes too. You can bring files back for 30 days.", yes: "Delete", danger: true })) return;
  try { await api("file/" + at(path), "DELETE"); location.hash = dir(path) ? link(dir(path)) : "#files"; toast("Deleted"); } catch (e) { said(e); }
}
async function newFile(folder) {
  const name = await ask({ title: "New file", input: "notes.txt", yes: "Make it" });
  if (!name) return;
  try { const r = await api("file/" + at((folder ? folder + "/" : "") + name), "PUT", { text: "" }); mode = "edit"; location.hash = link(r.path); } catch (e) { said(e); }
}
async function newFolder(folder) {
  const name = await ask({ title: "New folder", input: "New folder", yes: "Make it" });
  if (!name) return;
  try { const r = await api("folder", "POST", { path: (folder ? folder + "/" : "") + name }); location.hash = link(r.path); } catch (e) { said(e); }
}
let into = "";
function choose(folder) { into = folder; $("chosen").value = ""; $("chosen").click(); }
$("chosen").onchange = () => add([...$("chosen").files].map((f) => [f.name, f]), into);
async function add(files, folder) {
  let done = 0;
  for (const [name, file] of files) {
    try {
      const r = await fetch("/api/upload/" + at((folder ? folder + "/" : "") + name), { method: "POST", headers: { "X-KnockBot": "1" }, body: file });
      if (!r.ok) throw new Error((await r.json()).detail);
      done += 1;
    } catch (e) { toast(`${name}: ${e.message}`); return; }
  }
  if (done) toast(done > 1 ? `Added ${done} files` : `Added ${files[0][0]}`);
}
async function dropped(transfer) {  // files and whole folders
  const out = [], walk = async (entry, lead) => {
    if (entry.name.startsWith(".")) return;
    if (entry.isFile) out.push([lead + entry.name, await new Promise((ok, no) => entry.file(ok, no))]);
    else { const reader = entry.createReader(); for (let some; (some = await new Promise((ok, no) => reader.readEntries(ok, no))).length;) for (const e of some) await walk(e, lead + entry.name + "/"); }
  };
  for (const entry of [...transfer.items].map((i) => i.webkitGetAsEntry?.()).filter(Boolean)) await walk(entry, "");
  return out;
}
function dropZone(node, folder) {
  node.ondragover = (e) => { if (![...e.dataTransfer.types].some((t) => t === "Files" || t === "text/x-knockbot")) return; e.preventDefault(); e.stopPropagation(); node.classList.add("over"); };
  node.ondragleave = (e) => { if (!node.contains(e.relatedTarget)) node.classList.remove("over"); };
  node.ondrop = async (e) => {
    e.preventDefault(); e.stopPropagation(); node.classList.remove("over");
    const from = e.dataTransfer.getData("text/x-knockbot");
    try {
      if (!from) return await add(await dropped(e.dataTransfer), folder);
      if (dir(from) !== folder && from !== folder) { const r = await api("move", "POST", { path: from, to: (folder ? folder + "/" : "") + base(from) }); if (current === from) location.hash = link(r.path); }
    } catch (err) { said(err); }
  };
}
dropZone($("tree"), "");
for (const kind of ["dragover", "drop"]) addEventListener(kind, (e) => { if (e.dataTransfer?.types.includes("Files")) e.preventDefault(); });  // a missed drop must not leave the page
$("findfile").oninput = drawTree;
$("addfiles").onclick = () => choose(tree?.folders.some((f) => f.path === current) ? current : dir(current));
