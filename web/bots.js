// The Bots screen: what each bot is, knows and may do.
import { $, api, el, said, toast, when } from "./dom.js";
import { face } from "./faces.js";
import { ICONS, ask, button, dirty, editor, icon, picked } from "./pane.js";

const COLORS = ["#6a5cff", "#0f9f9a", "#e8612c", "#d6408f", "#2f7de1", "#6b8e23", "#b7791f", "#64748b"];
const rarest = (colors, bots) => { const used = (c) => bots.filter((b) => b.color === c).length; return colors.reduce((a, c) => (used(c) < used(a) ? c : a)); };  // so bots look different
const SHAPES = { arch: "Arch", square: "Square", gable: "Gable", twin: "Twin" };
const TABS = { about: "About", instructions: "Instructions", skills: "Skills", memory: "Memory", rules: "Rules" };
let state = null, id = "", tab = "about", skill = "", bot = null, shown = "", draft = null;

export async function showBots(parts, now) {
  [id = "", tab = "about", skill = ""] = parts;
  if (!TABS[tab]) tab = "about";
  if (id === "new") draft ||= { name: "", role: "", color: rarest(COLORS, now.bots), shape: Object.keys(SHAPES)[now.bots.length % 4], instructions: "", can: ["browser", "files"] };
  shown = "";
  picked("bots", Boolean(id));
  await refreshBots(now);
}
export async function refreshBots(now) {
  state = now;
  $("botlist").replaceChildren(...now.bots.map((b) => el("a", { className: "item" + (b.on ? "" : " dim"), href: `#bots/${b.id}`, attrs: { "aria-current": b.id === id ? "true" : null } }, face(b, 38, b.on ? "idle" : "sleep"), el("span", {}, el("b", { textContent: b.name }), el("small", { textContent: b.on ? b.role : "Switched off" })))));
  if (id === "new") { if (!shown) { shown = "new"; drawNew(); } return; }
  const which = id || now.bots[0]?.id;
  if (!which) return $("botpane").replaceChildren(el("h1", { textContent: "No bots yet" }));
  let got;
  try { got = await api("bots/" + which); } catch (e) { if (e.status === 404) location.hash = "bots"; return said(e); }
  if (id === "new" || (id && id !== which)) return;
  bot = got;
  const key = JSON.stringify([bot, tab, skill, now.brain.others]);
  const box = document.activeElement?.closest?.("#botpane input, #botpane textarea");
  if (key === shown || (shown && (box || dirty(`bot:${bot.id}:${tab}:${skill}`)))) return;  // you're typing: redraw later
  shown = key;
  draw();
}
const change = (what) => api("bots/" + bot.id, "PATCH", what).catch(said);
function draw() {
  const pane = $("botpane"), scroll = pane.scrollTop, on = el("button", { type: "button", className: "switch", attrs: { role: "switch", "aria-checked": String(bot.on), "aria-label": `${bot.name} is on` }, onclick: flip }, el("i"));
  pane.replaceChildren(el("header", {}, el("a", { className: "btn ghost back", href: "#bots", attrs: { "aria-label": "Back to all bots" } }, icon(ICONS.back)), face(bot, 64, bot.on ? "idle" : "sleep"), el("div", {}, el("h1", { textContent: bot.name }), el("small", { textContent: bot.role || "No description yet" })), el("div", { className: "row" }, el("span", { className: "soft", textContent: bot.on ? "On" : "Off" }), on)),
    el("nav", { className: "tabs", attrs: { "aria-label": bot.name } }, Object.entries(TABS).map(([t, name]) => el("a", { href: `#bots/${bot.id}/${t}`, textContent: name + (t === "skills" && bot.skills.length ? ` ${bot.skills.length}` : ""), attrs: { "aria-current": t === tab ? "page" : null } }))),
    { about, instructions, skills, memory, rules }[tab]());
  pane.scrollTop = scroll;
}
async function flip() {
  const busy = state.jobs.filter((j) => j.bot === bot.id && ["work", "queue"].includes(j.mood));
  if (bot.on && busy.length && await ask({ title: `${bot.name} is working`, about: "Stop its jobs too? If you cancel, it finishes them and takes no new ones.", yes: "Stop its jobs" })) for (const j of busy) await api(`jobs/${j.id}/stop`, "POST").catch(said);
  change({ on: !bot.on });
}

// ---- about
function looks(now, set) {
  return [el("div", { className: "field" }, el("span", { textContent: "Color" }), el("div", { className: "row" }, COLORS.map((c) => { const b = el("button", { type: "button", className: "swatch", attrs: { "aria-label": `Color ${c}`, "aria-pressed": String(c === now.color) }, onclick: () => set({ color: c }) }); b.style.background = c; return b; }))),
    el("div", { className: "field" }, el("span", { textContent: "Shape" }), el("div", { className: "row" }, Object.entries(SHAPES).map(([s, name]) => el("button", { type: "button", className: "chip look", attrs: { "aria-label": name, "aria-pressed": String(s === now.shape) }, onclick: () => set({ shape: s }) }, face({ ...now, shape: s }, 40)))))];
}
function uses(now, set) {
  const has = (c) => now.can.includes(c);
  return el("div", { className: "field" }, el("span", { textContent: "It can use" }), el("div", { className: "row" }, [["browser", "Its browser"], ["files", "Your shared files"]].map(([c, name]) => el("button", { type: "button", className: "chip", textContent: name, attrs: { "aria-pressed": String(has(c)) }, onclick: () => set({ can: has(c) ? now.can.filter((x) => x !== c) : [...now.can, c] }) }))));
}
function line(name, value, save, placeholder = "") {
  const box = el("input", { value, placeholder, autocomplete: "off", maxLength: name === "Name" ? 30 : 80, onblur: () => { if (box.value.trim() !== value) save(box.value.trim()); }, onkeydown: (e) => { if (e.key === "Enter") box.blur(); } });
  return el("label", { className: "field" }, el("span", { textContent: name }), box);
}
function about() {
  const brains = [["main", `Main brain${state.brain.model ? `: ${state.brain.model}` : ""}`], ...Object.entries(state.brain.others).map(([k, b]) => [k, `${b.name}: ${b.model}`])];
  const pick = el("select", { onchange: () => change({ brain: pick.value }) }, brains.map(([k, t]) => el("option", { value: k, textContent: t, selected: k === bot.brain })));
  return el("div", { className: "card form" }, line("Name", bot.name, (name) => name && change({ name })), line("What it does", bot.role, (role) => change({ role }), "Finds things on the web"), ...looks(bot, change), uses(bot, change),
    el("label", { className: "field" }, el("span", { textContent: "Brain" }), pick),
    el("div", { className: "row ends" }, el("a", { className: "btn", href: `#start/${bot.id}`, textContent: `Give ${bot.name} a job` }), el("a", { className: "btn", href: `/api/bots/${bot.id}/export`, attrs: { download: `${bot.id}.zip` }, textContent: "Export", title: "Its look, instructions and skills. Never memory, chats or keys" }), button("Delete bot", async () => {
      if (await ask({ title: `Delete ${bot.name}?`, about: "Its instructions, skills and memory go. Its past jobs and your files stay.", yes: "Delete bot", danger: true })) { try { await api("bots/" + bot.id, "DELETE"); location.hash = "bots"; } catch (e) { said(e); } }
    }, "quiet")));
}

// ---- instructions and skills
const saveOwn = (name) => { let was = null; return (text, old) => api(`bots/${bot.id}/file`, "PUT", { name, text, was: was ?? old }).then(() => { was = text.trimEnd() + "\n"; }); };
function instructions() {
  const save = saveOwn("instructions.md"), old = bot.instructions;
  return el("section", {}, el("p", { className: "soft", textContent: `What ${bot.name} reads before every step. A saved change counts from its next step on. With its lasting memory, that's ${bot.reads} words.${bot.reads > 800 ? " That's a lot for a small model: try moving parts into skills." : ""}` }),
    editor({ key: `bot:${bot.id}:instructions:`, text: old, label: `${bot.name}'s instructions`, versions: bot.versions, save: (t) => save(t, old) }));
}
const TEMPLATE = (title) => `# ${title}\n\nUse when: \n\n1. \n`;
function skills() {
  const one = bot.skills.find((s) => s.name === skill);
  if (one) {
    const save = saveOwn(`skills/${one.name}.md`), others = state.bots.filter((b) => b.id !== bot.id);
    return el("section", {}, el("div", { className: "row" }, el("a", { className: "btn ghost", href: `#bots/${bot.id}/skills` }, icon(ICONS.back), "All skills"), el("h2", { textContent: one.title })),
      editor({ key: `bot:${bot.id}:skills:${skill}`, text: one.text, label: one.title, versions: one.versions, save: (t) => save(t, one.text) }),
      el("div", { className: "row ends" }, others.map((b) => button(`Copy to ${b.name}`, async () => { try { await api(`bots/${b.id}/file`, "PUT", { name: `skills/${one.name}.md`, text: one.text, was: "" }); toast(`${b.name} has it too`); } catch (e) { said(e.status === 409 ? new Error(`${b.name} already has a skill with this name.`) : e); } })),
        button("Delete skill", async () => { if (await ask({ title: `Delete ${one.title}?`, yes: "Delete skill", danger: true })) { await api(`bots/${bot.id}/skills/${one.name}`, "DELETE").catch(said); location.hash = `bots/${bot.id}/skills`; } }, "quiet")));
  }
  return el("section", {}, el("p", { className: "soft", textContent: `A skill explains how to do one kind of job. ${bot.name} always sees each skill's title and its "Use when" line, and opens the rest when it fits.` }),
    el("div", { className: "card" }, bot.skills.length ? bot.skills.map((s) => el("div", { className: "rule" + (s.on ? "" : " dim") }, el("div", {}, el("a", { href: `#bots/${bot.id}/skills/${s.name}`, textContent: s.title }), el("p", { className: "soft", textContent: s.when ? `Use when ${s.when}` : "It has no “Use when” line, so the bot may not know when to open it" })),
      el("button", { type: "button", className: "switch", attrs: { role: "switch", "aria-checked": String(s.on), "aria-label": `${s.title} is on` }, onclick: () => change({ skills_off: bot.skills.filter((x) => (x.name === s.name ? x.on : !x.on)).map((x) => x.name) }) }, el("i")))) : el("p", { className: "soft none", textContent: "No skills yet." })),
    el("div", { className: "row" }, button("New skill", async () => {
      const title = await ask({ title: "New skill", about: "Name the kind of job, such as Compare prices.", input: "", yes: "Make it" });
      if (!title) return;
      const name = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50) || "skill";
      try { await api(`bots/${bot.id}/file`, "PUT", { name: `skills/${name}.md`, text: TEMPLATE(title), was: "" }); location.hash = `bots/${bot.id}/skills/${name}`; } catch (e) { said(e.status === 409 ? new Error("It already has a skill with that name.") : e); }
    }, "main")));
}

// ---- memory
function memory() {
  const act = (m, act, more = {}) => api(`bots/${bot.id}/memory`, "POST", { act, text: m.text, kind: m.kind, everyone: !m.bot, ...more }).then(() => (shown = "")).catch(said);
  const adder = (kind, placeholder) => {
    const box = el("input", { placeholder, autocomplete: "off", maxLength: 300, attrs: { "aria-label": kind === "hard" ? "Always remember" : "May help" } });
    const all = el("input", { type: "checkbox" });
    return el("form", { className: "adder", onsubmit: async (e) => { e.preventDefault(); if (!box.value.trim()) return box.focus(); try { await api(`bots/${bot.id}/memory`, "POST", { act: "add", kind, text: box.value, everyone: all.checked }); box.value = ""; box.blur(); shown = ""; refreshBots(state); } catch (err) { said(err); } } }, box, el("label", { className: "tick" }, all, "Every bot"), el("button", { className: "btn", textContent: "Add" }));
  };
  const rows = (kind) => bot.memories.filter((m) => m.kind === kind).map((m) => el("div", { className: "rule site" + (m.faded ? " dim" : "") }, el("div", {}, el("b", { textContent: m.text }), el("p", { className: "soft", textContent: [m.bot ? "" : "Every bot knows this.", kind === "soft" ? (m.faded ? "Faded: it isn't used any more." : m.used ? `Helped ${m.used} ${m.used === 1 ? "time" : "times"}, last ${when(m.at)}.` : "Not used yet.") : ""].filter(Boolean).join(" ") })),
    el("div", { className: "row" }, m.faded ? button("Use it again", () => act(m, "refresh")) : null, kind === "soft" ? button("Always remember", () => act(m, "harden")) : null, button("Forget", () => act(m, "forget"), "quiet"))));
  const part = (kind, none) => { const r = rows(kind); return el("div", { className: "lines" }, r.length ? r : el("p", { className: "soft none", textContent: none })); };
  return el("section", {}, el("h2", { textContent: "Always true" }), el("p", { className: "soft", textContent: `${bot.name} reads all of this before every step. Only you can change it. A limit that must hold belongs under Rules, where code enforces it.` }),
    el("div", { className: "card" }, adder("hard", "No meetings before 9 AM"), part("hard", "Nothing yet.")),
    el("h2", { textContent: "Picked up along the way" }), el("p", { className: "soft", textContent: `${bot.name} adds these itself and uses them when they fit the job. One that isn't used for 30 days fades.` }),
    el("div", { className: "card" }, adder("soft", "Prefers nonstop flights"), part("soft", "Nothing yet. It learns as you work together.")));
}

// ---- rules: the house rules, or stricter
function rules() {
  const order = ["allow", "knock", "block"];
  return el("section", {}, el("p", { className: "soft" }, `${bot.name} can be stricter than the `, el("a", { href: "#rules", textContent: "house rules" }), ", never looser."), el("div", { className: "card" }, bot.rules.map((r) => el("div", { className: "rule" }, el("b", { textContent: r.title }), el("div", { className: "segments", attrs: { role: "group", "aria-label": r.title } }, order.map((l) => el("button", { type: "button", textContent: l[0].toUpperCase() + l.slice(1), disabled: order.indexOf(l) < order.indexOf(r.house), attrs: { class: l, "aria-pressed": String(l === r.level), title: order.indexOf(l) < order.indexOf(r.house) ? "The house rules are stricter" : null }, onclick: () => change({ rules: { ...bot.own_rules, [r.key]: l } }) })))))));
}

// ---- a new bot
function drawNew() {
  const set = (what) => { Object.assign(draft, what); drawNew(); }, words = el("textarea", { className: "write short", value: draft.instructions, placeholder: "You find the best price for things I want to buy. Check at least three shops, count shipping, and save a table.", oninput: () => (draft.instructions = words.value), attrs: { "aria-label": "What it should do" } });
  const name = el("input", { value: draft.name, placeholder: "Scout", maxLength: 30, autocomplete: "off", oninput: () => (draft.name = name.value) }), role = el("input", { value: draft.role, placeholder: "Finds things on the web", maxLength: 80, autocomplete: "off", oninput: () => (draft.role = role.value) });
  $("botpane").replaceChildren(el("header", {}, el("a", { className: "btn ghost back", href: "#bots", attrs: { "aria-label": "Back to all bots" } }, icon(ICONS.back)), face(draft, 64), el("div", {}, el("h1", { textContent: "New bot" }), el("small", { textContent: "It's ready as soon as you make it" }))),
    el("form", { className: "card form", onsubmit: async (e) => {
      e.preventDefault();
      if (!draft.name.trim()) return name.focus();
      try { const r = await api("bots", "POST", draft); draft = null; location.hash = `bots/${r.id}`; toast(`${name.value.trim()} is ready`); } catch (err) { said(err); }
    } }, el("label", { className: "field" }, el("span", { textContent: "Name" }), name), el("label", { className: "field" }, el("span", { textContent: "What it does" }), role), el("label", { className: "field" }, el("span", { textContent: "Instructions" }), words), ...looks(draft, set), uses(draft, set), el("div", { className: "row ends" }, el("button", { className: "btn main", textContent: "Make bot" }))));
}
$("bringbot").onclick = () => $("botzip").click();
$("botzip").onchange = async () => {
  const file = $("botzip").files[0];
  $("botzip").value = "";
  if (!file) return;
  try {
    const r = await fetch("/api/import", { method: "POST", headers: { "X-KnockBot": "1" }, body: file }), d = await r.json();
    if (!r.ok) throw new Error(d.detail);
    location.hash = `bots/${d.id}/instructions`;
    toast("It's switched off and asks before everything. Read its instructions, then switch it on.");
  } catch (e) { said(e); }
};
