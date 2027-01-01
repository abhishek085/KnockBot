// The Memory screen: the map, the list, About you, and the links you shared.
import { $, api, el, fill, said, toast, when } from "./dom.js";
import { face } from "./faces.js";
import { drawMap } from "./map.js";
import { ICONS, ask, button, dirty, editor, icon, prefill } from "./pane.js";

export const YOU = "you";
const TABS = { list: "List", map: "Map", about: "About you", links: "Links" };
const START = [["name", "Your name", "Sam Rivera"], ["place", "Where you live", "Lisbon, Portugal"], ["work", "Your work", "Product designer"], ["goal", "What you're working towards", "Learn Spanish, find a remote job"], ["project", "Your projects", "A cookbook, the school website"], ["interest", "Interests", "Hiking, jazz, photography"], ["way", "How you like things done", "Short answers, prices in euros"]];
let state = null, tools = null, tab = "list", chosen = "", d = null, links = [], shown = "", turn = 0, find = "", only = "", type = "", starting = false, drafting = false;

export async function showMemory(parts, now, helpers) {
  const before = tab; tools = helpers; tab = TABS[parts[0]] ? parts[0] : "list"; if (tab !== before) find = ""; chosen = tab === "map" ? parts[1] || "" : ""; shown = "";
  if (d) draw();
  await refreshMemory(now);
}
export async function refreshMemory(now) {
  const mine = ++turn;
  state = now;
  let got, more;
  try { [got, more] = await Promise.all([api("memory"), api("links")]); } catch (e) { return said(e); }
  if (mine !== turn) return;  // a newer answer is on its way
  const key = JSON.stringify([got, more, now.bots, tab, chosen]), typing = document.activeElement?.closest?.("#memorybody input:not([type=search]), #memorybody textarea");
  if (key === shown || (shown && (typing || dirty("about")))) return;
  shown = key; d = got; links = more.links;
  draw();
}
const act = (path, method, body, words) => api(path, method, body).then((r) => { if (words) toast(words); return r; }).catch(said);
const nameOf = (id) => id === YOU ? "You" : d.things.find((t) => t.id === id)?.name || "";
const myName = () => d.facts.find((f) => f.sure && f.start === YOU && /^(is called|(is )?named|name is|goes by)$/i.test(f.link) && f.target)?.target;

function draw() {
  const guesses = d.facts.filter((f) => !f.sure).length, count = { list: guesses, about: d.draft ? 1 : 0 };
  fill($("memorytabs"), Object.entries(TABS).map(([t, name]) => el("a", { href: `#memory/${t}`, attrs: { "aria-current": t === tab ? "page" : null } }, name, count[t] ? el("i", { className: "pin", textContent: count[t], attrs: { "aria-label": `${count[t]} to look at` } }) : null)));
  const body = $("memorybody"), held = document.activeElement?.id, at = document.activeElement?.selectionStart;
  body.className = `in-${tab}`;  // plain names such as list belong to other screens
  fill(body, { list, map, about, links: shelf }[tab]());
  if (tab === "map") paint();
  if (held && body.contains($(held)) && $(held) !== document.activeElement) { $(held).focus(); if (at !== null && at !== undefined) $(held).setSelectionRange?.(at, at); }
}

// ---- who may use it, and editing
function who(f) {
  if (f.who === null) return "Every bot";
  const names = f.who.map((b) => tools.botOf(b).name);
  return names.length ? names.join(", ") : "No bot";
}
function edit(f = null, start = {}) {
  const now = { text: "", kind: "soft", who: null, link: "", target: null, start: YOU, ...(f || {}), ...start }, thing = d.things.find((t) => t.id === now.target);
  let kind = now.kind, bots = now.who;
  const text = el("textarea", { value: now.text, rows: 2, maxLength: 300, placeholder: "Prefers trains to planes", attrs: { "aria-label": "The memory" } });
  const to = el("input", { value: thing?.name || "", maxLength: 60, placeholder: "Trains", autocomplete: "off", attrs: { "aria-label": "Connected to", list: "allthings" } });
  const link = el("input", { value: now.link, maxLength: 40, placeholder: "prefers", autocomplete: "off", attrs: { "aria-label": "How it's connected" } });
  const from = el("select", { attrs: { "aria-label": "From" } }, [[YOU, "You"], ...d.things.filter((t) => t.id !== now.target).map((t) => [t.id, t.name])].map(([v, n]) => el("option", { value: v, textContent: n, selected: v === now.start })));
  const sort = el("select", { attrs: { "aria-label": "Kind of thing" } }, Object.entries(d.types).map(([v, n]) => el("option", { value: v, textContent: n, selected: v === (thing?.type || "interest") })));
  const kinds = el("div", { className: "segments", attrs: { role: "group", "aria-label": "How bots use it" } }), people = el("div", { className: "chips" }), says = el("p", { className: "soft small" });
  const paintKind = () => { fill(kinds, [["soft", "Picked up"], ["hard", "Always true"]].map(([k, n]) => el("button", { type: "button", textContent: n, attrs: { "aria-pressed": String(k === kind) }, onclick: () => { kind = k; paintKind(); } }))); says.textContent = kind === "hard" ? "Bots read it before every step." : "Bots get it when it fits the job."; };
  const paintBots = () => fill(people, el("button", { type: "button", className: "chip", textContent: "Every bot", attrs: { "aria-pressed": String(bots === null) }, onclick: () => { bots = bots === null ? [] : null; paintBots(); } }),
    state.bots.map((b) => el("button", { type: "button", className: "chip", attrs: { "aria-pressed": String(bots !== null && bots.includes(b.id)) }, onclick: () => { bots = bots === null ? [b.id] : bots.includes(b.id) ? bots.filter((x) => x !== b.id) : [...bots, b.id]; paintBots(); } }, face(b, 22), b.name)), bots?.length === 0 ? el("span", { className: "soft", textContent: "No bot can use it" }) : null);
  paintKind(); paintBots();
  const box = el("dialog", { className: "ask memo" }, el("form", { onsubmit: async (e) => {
    e.preventDefault();
    const body = { text: text.value, kind, who: bots, to: to.value.trim(), link: link.value, type: sort.value, start: from.value === YOU ? "" : from.value };
    try { await api(f ? `memory/${f.id}` : "memory", f ? "PATCH" : "POST", body); box.close(); } catch (err) { said(err); }
  } }, el("h2", { textContent: f ? "Edit this memory" : "Add a memory" }), text, kinds, says,
    el("div", { className: "field" }, el("span", { textContent: "Who can use it" }), people),
    el("details", { attrs: { open: !f || now.target ? "" : null } }, el("summary", { textContent: "Place on the map" }), el("div", { className: "link" }, from, link, to, sort), el("datalist", { id: "allthings" }, d.things.map((t) => el("option", { value: t.name })))),
    el("div", { className: "row" }, f ? button("Forget", async () => { box.close(); await forget(f); }, "quiet left") : null, button("Cancel", () => box.close()), el("button", { className: "btn main", textContent: "Save" }))));
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal(); text.focus();
}
const forget = async (f) => { if (await ask({ title: "Forget this?", about: f.text, yes: "Forget", danger: true })) act(`memory/${f.id}`, "DELETE", undefined, "Forgotten"); };

// ---- the list
function guess(f) {
  const old = f.instead && d.facts.find((x) => x.id === f.instead);
  return el("div", { className: "rule" }, el("div", {}, el("b", { textContent: f.text }), el("p", { className: "soft" }, old ? `Instead of “${old.text}”. ` : "", f.quote ? `From your words “${f.quote}”` : "A guess", f.job ? [", in ", el("a", { href: `#job/${f.job}`, textContent: f.title })] : "")),
    el("div", { className: "row" }, button("Yes", () => act(`memory/${f.id}/yes`, "POST")), button("Edit", () => edit(f), "quiet"), button("No", () => act(`memory/${f.id}`, "DELETE"), "quiet")));
}
function row(f) {
  const notes = [f.who === null ? "" : `Only for ${who(f).replace("No bot", "no bot")}`, f.rests ? "Resting: used only when it fits" : f.kind === "soft" && f.used ? `Helped ${f.used} ${f.used === 1 ? "time" : "times"}` : "", f.before.length ? `Before: ${f.before.at(-1)}` : ""].filter(Boolean);
  return el("button", { type: "button", className: "fact" + (f.rests ? " dim" : ""), onclick: () => edit(f) }, el("b", { textContent: f.text }), el("small", { textContent: [...notes, when(f.at)].join(". ") }));
}
function matches(f) {
  const t = d.things.find((x) => x.id === f.target);
  return (!find || [f.text, t?.name, nameOf(f.start)].join(" ").toLowerCase().includes(find.toLowerCase())) && (!only || f.who === null || f.who.includes(only));
}
function learning() {
  const from = el("select", { attrs: { "aria-label": "Learn from a file" }, onchange: () => { if (from.value) act("memory/learn", "POST", { file: from.value }); from.value = ""; } }, el("option", { value: "", textContent: "Learn from a file…" }));
  api("files").then(({ files }) => from.append(...files.filter((f) => f.level !== "hidden" && /\.(pdf|txt|md)$/i.test(f.path)).slice(0, 100).map((f) => el("option", { value: f.path, textContent: f.path })))).catch(() => {});
  const on = el("button", { type: "button", className: "switch", attrs: { role: "switch", "aria-checked": String(d.learn), "aria-label": "Learn from what I write" }, onclick: () => act("settings", "PUT", { learn: !d.learn }) }, el("i"));
  return el("div", { className: "card" },
    el("div", { className: "rule" }, el("div", {}, el("b", { textContent: "Learn from what I write" }), el("p", { className: "soft", textContent: "After each job KnockBot reads your own words, never websites or files. It takes one short call to that bot's model." })), on),
    el("div", { className: "rule" }, el("div", {}, el("b", { textContent: "Catch up" }), el("p", { className: "soft", textContent: d.busy ? `${d.busy}…` : d.last || (d.unread ? `${d.unread} earlier ${d.unread === 1 ? "job" : "jobs"} it hasn't learned from. You say what's right.` : "Read a file about you, such as your resume. You say what's right.") })),
      el("div", { className: "row" }, d.busy ? button("Stop", () => act("memory/learn", "DELETE")) : [d.unread ? button("Learn from earlier jobs", () => act("memory/learn", "POST", {})) : null, from])));
}
function begin() {
  const boxes = START.map(([k, label, hint]) => [k, el("input", { placeholder: hint, autocomplete: "off", maxLength: 300 }), label]);
  return el("form", { className: "card form begin", onsubmit: async (e) => { e.preventDefault(); const r = await act("memory/start", "POST", Object.fromEntries(boxes.map(([k, b]) => [k, b.value]))); if (r) { starting = false; toast(r.saved ? `Saved ${r.saved} ${r.saved === 1 ? "memory" : "memories"}` : "Nothing new to save"); location.hash = r.saved ? "memory/map" : "memory/list"; } } },
    el("h2", { textContent: "Tell your bots about you" }), el("p", { className: "soft", textContent: "Skip what you like. A comma starts a new one." }),
    boxes.map(([, b, label]) => el("label", { className: "field" }, el("span", { textContent: label }), b)),
    el("div", { className: "row" }, el("button", { className: "btn main", textContent: "Save" }), d.facts.length ? button("Cancel", () => { starting = false; draw(); }, "quiet") : null));
}
function list() {
  const guesses = d.facts.filter((f) => !f.sure), sure = d.facts.filter((f) => f.sure);
  const box = el("input", { id: "memofind", type: "search", value: find, placeholder: "Find a memory", autocomplete: "off", attrs: { "aria-label": "Find a memory" }, oninput: () => { find = box.value; draw(); } });
  const bot = el("select", { attrs: { "aria-label": "Which bot can use it" }, onchange: () => { only = bot.value; draw(); } }, [["", "All memories"], ...state.bots.map((b) => [b.id, `What ${b.name} can use`])].map(([v, n]) => el("option", { value: v, textContent: n, selected: v === only })));
  const hit = sure.filter(matches).toReversed(), hard = hit.filter((f) => f.kind === "hard"), soft = hit.filter((f) => f.kind === "soft"), most = only ? d.words[only] || 0 : Math.max(0, ...Object.values(d.words));
  const groups = [...Object.entries(d.types), ["none", "Not on the map yet"]].map(([k, n]) => [n, soft.filter((f) => (d.things.find((t) => t.id === f.target)?.type || "none") === k)]).filter(([, fs]) => fs.length);
  return [
    guesses.length ? [el("div", { className: "headline" }, el("h2", { textContent: "Is this right?" }), guesses.length > 1 ? button("Yes to all", async () => { for (const f of guesses) await act(`memory/${f.id}/yes`, "POST"); }, "quiet") : null), el("p", { className: "soft", textContent: "Bots don't use these until you say yes." }), el("div", { className: "card" }, guesses.map(guess))] : null,
    d.alike.length ? [el("h2", { textContent: "These look alike" }), el("div", { className: "card" }, d.alike.map(([a, b]) => [a, b].map((id) => d.facts.find((f) => f.id === id))).filter(([a, b]) => a && b).map(([a, b]) => el("div", { className: "rule" }, el("div", {}, el("p", { textContent: a.text }), el("p", { textContent: b.text })), el("div", { className: "row" }, button("Keep the first", () => act(`memory/${b.id}`, "DELETE")), button("Keep the second", () => act(`memory/${a.id}`, "DELETE")), button("Keep both", () => act("memory/not-alike", "POST", { ids: [a.id, b.id] }), "quiet")))))] : null,
    starting || !d.facts.length ? begin() : null,
    sure.length ? [el("div", { className: "sift" }, box, bot),
      el("div", { className: "headline" }, el("h2", { textContent: "Always true" }), el("span", { className: "soft small", textContent: `${most} of ${d.full} words` })), el("p", { className: "soft", textContent: "Bots read all of this before every step. Something that must never happen belongs under Rules, where code enforces it." }),
      el("div", { className: "card facts2" }, hard.length ? hard.map(row) : el("p", { className: "soft none", textContent: find ? "Nothing here matches." : "Nothing yet. Say “always…” in a job, or add one." })),
      el("h2", { textContent: "Picked up along the way" }), el("p", { className: "soft", textContent: "A bot gets the ones that fit the job." }),
      groups.length ? groups.map(([n, fs]) => [el("h3", { className: "group", textContent: n }), el("div", { className: "card facts2" }, fs.map(row))]) : el("p", { className: "soft none", textContent: find ? "Nothing here matches." : "Nothing yet. It learns from your jobs." })] : null,
    el("h2", { textContent: "How it learns" }), learning(),
    d.facts.length ? el("div", { className: "row after" }, starting ? null : button("Tell it more about you", () => { starting = true; draw(); $("memory").scrollTop = 0; }), el("a", { className: "btn", href: "/api/memory/export", attrs: { download: "knockbot-memory.json" }, textContent: "Export" }),
      button("Forget everything", async () => { if (await ask({ title: "Forget everything about you?", about: "All memories and About you go. Your links, jobs and files stay. This can't be undone.", yes: "Forget everything", danger: true })) act("memory", "DELETE", undefined, "Forgotten"); }, "quiet")) : null,
  ];
}

// ---- the map
const openThing = (id) => { location.hash = id === chosen ? "memory/map" : `memory/map/${id}`; };
function map() {
  if (!d.facts.some((f) => f.target)) return [el("div", { className: "hello" }, el("h1", { textContent: "Your map is empty" }), el("p", { className: "soft", textContent: "It grows from what you tell your bots. A few answers give it a start." }), el("a", { className: "btn main", href: "#memory/list", textContent: "Tell it about you", onclick: () => { starting = true; } }))];
  const used = new Set(d.things.map((t) => t.type));
  return [el("div", { className: "chips kinds", attrs: { role: "group", "aria-label": "Show" } }, [["", "Everything"], ...Object.entries(d.types).filter(([k]) => used.has(k))].map(([k, n]) => el("button", { type: "button", className: `chip ${k}`, attrs: { "aria-pressed": String(type === k) }, onclick: () => { type = k; chosen = ""; draw(); } }, k ? el("i") : null, n))),
    el("div", { className: "mapwrap" }, el("div", { id: "map" }), chosen ? panel() : null), el("p", { id: "mapsays", className: "soft small" })];
}
function paint() {
  const box = $("map");
  if (!box) return;
  const t = new Map(d.things.map((x) => [x.id, x.type])), me = myName(), facts = d.facts.filter((f) => f.target && f.target !== me && (!type || t.get(f.target) === type || t.get(f.start) === type));
  const left = drawMap(box, { facts, things: d.things.filter((x) => x.id !== me), types: d.types, name: me && nameOf(me), chosen, open: openThing });
  const off = d.facts.filter((f) => !f.target).length;
  $("mapsays").textContent = [d.facts.some((f) => !f.sure) ? "A dashed line is a guess." : "", left > 0 ? `${left} more ${left === 1 ? "thing" : "things"}: choose a kind above.` : "", off ? `${off} ${off === 1 ? "memory isn't" : "memories aren't"} on the map yet.` : ""].filter(Boolean).join(" ");
}
let wait = 0;
addEventListener("resize", () => { clearTimeout(wait); wait = setTimeout(() => { if (d && tab === "map" && !$("memory").hidden) paint(); }, 120); });
function panel() {
  const t = d.things.find((x) => x.id === chosen), facts = d.facts.filter((f) => f.start === chosen || f.target === chosen);
  if (!t && chosen !== YOU) return null;
  const close = el("a", { className: "btn ghost", href: "#memory/map", attrs: { "aria-label": "Close" } }, icon("M6 6l12 12M18 6L6 18"));
  const head = t ? t.name : myName() ? nameOf(myName()) : "You";
  const others = t ? d.things.filter((x) => x.id !== t.id) : [];
  const same = el("select", { attrs: { "aria-label": "Same as" }, onchange: async () => { const o = others.find((x) => x.id === same.value); if (await ask({ title: `Is ${t.name} the same as ${o.name}?`, about: `They become one, called ${o.name}.`, yes: "Yes, the same" })) { const r = await act(`things/${t.id}`, "PATCH", { same_as: o.id }); if (r) location.hash = `memory/map/${r.id}`; } else same.value = ""; } }, el("option", { value: "", textContent: "Same as…" }), others.map((x) => el("option", { value: x.id, textContent: x.name })));
  const sort = t && el("select", { attrs: { "aria-label": "Kind of thing" }, onchange: () => act(`things/${t.id}`, "PATCH", { type: sort.value }) }, Object.entries(d.types).map(([v, n]) => el("option", { value: v, textContent: n, selected: v === t.type })));
  return el("aside", { className: "card thing", attrs: { "aria-label": head } }, el("header", {}, el("h2", { textContent: head }), close),
    t ? el("div", { className: "row" }, sort, button("Rename", async () => { const name = await ask({ title: "What is it called?", input: t.name, yes: "Save" }); if (name) { const r = await act(`things/${t.id}`, "PATCH", { name }); if (r) location.hash = `memory/map/${r.id}`; } }), others.length ? same : null) : null,
    el("div", { className: "facts2" }, facts.toReversed().map((f) => f.sure ? row(f) : guess(f))),
    button("Add a memory here", () => edit(null, t ? { start: t.id } : {})));
}

// ---- About you
function about() {
  const now = d.about?.text || "", size = el("p", { className: "soft small", textContent: `Up to ${d.about_most.toLocaleString()} characters.` });
  const write = async (b) => { drafting = true; b.disabled = true; b.textContent = "Writing…"; try { await api("memory/about", "POST"); } catch (e) { said(e); } drafting = false; shown = ""; refreshMemory(state); };
  const go = button(drafting ? "Writing…" : now ? "Suggest an update" : "Write it from my memories", () => write(go)); go.disabled = drafting || !d.ready || !d.facts.some((f) => f.sure);
  return [el("p", { className: "soft", textContent: "A short text about you that every bot reads before every step. It's what makes them understand you, so you approve each word." }),
    d.draft ? [el("h2", { textContent: now ? "A new version for you" : "A first version for you" }), el("div", { className: "card pad" }, el("p", { className: "words", textContent: d.draft.text }), el("div", { className: "row after" }, button("Use this", () => act("memory/about", "PUT", { text: d.draft.text }, "Saved. Bots read it from their next step."), "main"), button("Edit it first", () => { prefill("about", d.draft.text); draw(); toast("It's in the editor below. Bots read it once you save."); $("memorybody").querySelector(".write").focus(); }, "quiet"), button("No thanks", () => act("memory/about", "DELETE"), "quiet")))] : null,
    el("h2", { textContent: d.draft && now ? "What bots read now" : "About you" }), editor({ key: "about", text: now, label: "About you", placeholder: "Nothing yet. Write it yourself, or let KnockBot write a first version.", save: (text) => api("memory/about", "PUT", { text }) }), size,
    d.draft ? null : el("div", { className: "row after" }, go, d.news && now ? el("span", { className: "soft", textContent: `${d.news} ${d.news === 1 ? "thing" : "things"} changed since this was written.` }) : !d.facts.some((f) => f.sure) ? el("span", { className: "soft", textContent: "Add a few memories first." }) : null)];
}

// ---- links
const plain = (u) => u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");
function shelf() {
  const url = el("input", { placeholder: "example.com/article", autocomplete: "off", attrs: { "aria-label": "Link" } }), why = el("input", { placeholder: "Why you're keeping it", autocomplete: "off", maxLength: 300, attrs: { "aria-label": "Why" } });
  const box = el("input", { id: "linkfind", type: "search", value: find, placeholder: "Find a link", autocomplete: "off", attrs: { "aria-label": "Find a link" }, oninput: () => { find = box.value; draw(); } });
  const hit = links.filter((x) => !find || [x.url, ...x.shares.map((s) => s.why)].join(" ").toLowerCase().includes(find.toLowerCase()));
  const one = (x) => { const s = x.shares.at(-1); return el("div", { className: "rule linkrow" }, el("div", {}, el("a", { href: x.url, textContent: plain(x.url), target: "_blank", rel: "noopener noreferrer" }), el("p", { textContent: s.why || "No words with it" }), el("p", { className: "soft" }, `Shared ${when(s.at)}`, s.job ? [", in ", el("a", { href: `#job/${s.job}`, textContent: "this job" })] : "", x.shares.length > 1 ? `. ${x.shares.length} times in all, first ${when(x.shares[0].at)}` : "")),
    el("div", { className: "row" }, button("Research this", () => tools.startWith(`Research this link and tell me what matters: ${x.url}${s.why ? `\nWhy I kept it: ${s.why}` : ""}`)), x.later ? button("Done", () => act(`links/${x.id}`, "PATCH", { later: false }), "quiet") : button("For later", () => act(`links/${x.id}`, "PATCH", { later: true }), "quiet"), button("Edit", async () => { const words = await ask({ title: "Why are you keeping it?", input: s.why, yes: "Save" }); if (words) act(`links/${x.id}`, "PATCH", { why: words }); }, "quiet"), button("Remove", () => act(`links/${x.id}`, "DELETE", undefined, "Removed"), "quiet"))); };
  const later = hit.filter((x) => x.later), rest = hit.filter((x) => !x.later);
  return [el("p", { className: "soft", textContent: "Every link you share in a job is kept here, with the day and your words. KnockBot doesn't open them for this, and bots look here only when you ask for a link." }),
    el("form", { className: "adder", onsubmit: async (e) => { e.preventDefault(); if (!url.value.trim()) return url.focus(); try { await api("links", "POST", { url: url.value, why: why.value }); url.value = why.value = ""; document.activeElement.blur(); shown = ""; refreshMemory(state); } catch (err) { said(err); } } }, url, why, el("button", { className: "btn", textContent: "Keep" })),
    links.length > 4 || find ? box : null,
    later.length ? [el("h2", { textContent: "For later" }), el("div", { className: "card" }, later.map(one))] : null,
    rest.length ? [el("h2", { textContent: later.length ? "The others" : "Your links" }), el("div", { className: "card" }, rest.map(one))] : null,
    hit.length ? null : el("p", { className: "soft none", textContent: find ? "No link matches." : "No links yet." })];
}

// ---- in a job: what it started from, and what it learned
export const minded = (texts) => el("details", { className: "minded" }, el("summary", { textContent: `Used ${texts.length} ${texts.length === 1 ? "memory" : "memories"}` }), el("ul", {}, texts.map((t) => el("li", { textContent: t }))), el("a", { href: "#memory", textContent: "Open Memory" }));
export const learned = (facts) => el("div", { className: "learned" }, facts.map((f) => el("div", {}, el("span", {}, el("b", { textContent: f.sure ? f.kind === "hard" ? "Always: " : "Remembered: " : "Is this right? " }), f.text),
  el("span", { className: "row" }, f.sure ? button("Undo", () => act(`memory/${f.id}/undo`, "POST", undefined, f.changed ? "Back to what it said before" : "Forgotten"), "quiet") : [button("Yes", () => act(`memory/${f.id}/yes`, "POST"), "quiet"), button("No", () => act(`memory/${f.id}`, "DELETE"), "quiet")],
    button("Edit", async () => { const text = await ask({ title: "What should it say?", input: f.text, yes: "Save" }); if (text) act(`memory/${f.id}`, "PATCH", { text }); }, "quiet")))));
export function wireMemory() { $("addmemory").onclick = () => d && edit(); }
