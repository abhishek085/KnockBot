// The UI: jobs, their chats and knocks, the house rules and the brain.
import { refreshAdvanced, showAdvanced } from "./advanced.js";
import { refreshBots, showBots } from "./bots.js";
import { drawDashboard } from "./dashboard.js";
import { $, api, daysAgo, el, said, toast, when } from "./dom.js";
import { face, watchPointer } from "./faces.js";
import { refreshFiles, showFiles } from "./files.js";
import { feedback, refreshImprove, showImprove } from "./improve.js";
import { learned, minded, refreshMemory, showMemory, wireMemory } from "./memory.js";
import { ask as sure } from "./pane.js";
import { refreshWorkflows, showWorkflows } from "./workflows.js";

const keep = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };

let state = null;          // everything but the chats
const chats = {};          // job id: the last chat we saw, so switching is instant
const drafts = {};         // job id: what you were typing
let page = "jobs", current = null, chosenBot = null;
function botOf(id) { return state.bots.find((b) => b.id === id) || { id, name: id, color: "#85858d", shape: "arch", role: "" }; }
const wide = matchMedia("(min-width: 861px)");

// ---- where you are: #new, #job/id, #list, #start/bot, #dashboard, #files/path, #bots/id/tab, #memory/tab/thing, #workflows/id, #improve, #rules, #brain, #advanced/what
const PAGES = ["dashboard", "files", "bots", "memory", "workflows", "improve", "rules", "brain", "advanced"];
const SHOW = { files: showFiles, bots: showBots, memory: showMemory, workflows: showWorkflows, improve: showImprove, advanced: showAdvanced }, REFRESH = { files: refreshFiles, bots: refreshBots, memory: refreshMemory, workflows: refreshWorkflows, improve: refreshImprove, advanced: refreshAdvanced };
const tools = { botOf, stepWords: (s) => stepWords(s), startWith: (text) => { $("starttext").value = text; location.hash = "new"; requestAnimationFrame(() => { grow($("starttext")); $("starttext").focus(); }); } };
function route() {
  const [name, ...parts] = location.hash.slice(1).split("/"), id = parts[0];
  if (name === "start" && id) chosenBot = id;
  page = PAGES.includes(name) ? name : "jobs";
  current = name === "job" ? id : null;
  const view = page !== "jobs" ? page : current ? "job" : name === "list" ? "list" : "start";
  document.body.dataset.page = page;
  document.body.dataset.view = view;
  for (const p of ["start", "job", ...PAGES]) $(p).hidden = p !== (view === "list" ? "start" : view);
  document.querySelectorAll(".rail a").forEach((a) => a.toggleAttribute("aria-current", a.dataset.page === page));
  if (!state) return;
  if (view === "job") { shownJob = null; drawJob(); loadJob(); }
  else $("watch").hidden = true;
  if (view === "start") { drawStart(); if (wide.matches) $("starttext").focus(); }
  SHOW[view]?.(parts, state, tools);
  if (view === "dashboard") loadDashboard();
  if (view === "brain") pick(state.brain.provider || "local");
  drawList();
}
wireMemory();
addEventListener("hashchange", route);

// ---- the list
function group(j) {
  if (j.mood === "knock") return "Needs you";
  if (j.mood === "work" || j.mood === "queue") return "Working";
  const days = daysAgo(j.updated);
  return days < 1 ? "Today" : days < 2 ? "Yesterday" : days < 7 ? "This week" : "Earlier";
}
function lineOf(j) {
  if (j.mood === "knock") return state.knocks.find((k) => k.root === j.id && k.kind !== "tell")?.title || "";
  return j.mood === "queue" ? "Waiting for its turn" : j.line;
}
function drawList() {
  const find = $("search").value.trim().toLowerCase();
  const jobs = state.jobs.filter((j) => !find || (j.title + " " + j.line).toLowerCase().includes(find));
  const groups = new Map(["Needs you", "Working", "Today", "Yesterday", "This week", "Earlier"].map((g) => [g, []]));
  jobs.forEach((j) => groups.get(group(j)).push(j));
  const top = $("joblist").scrollTop, held = document.activeElement?.closest?.("#joblist a")?.hash;
  $("joblist").replaceChildren(...[...groups].filter(([, js]) => js.length).map(([name, js]) => el("section", { attrs: { "aria-label": name } }, el("h3", { textContent: name }),
    js.map((j) => el("a", { href: `#job/${j.id}`, className: `item ${j.mood}`, attrs: { "aria-current": j.id === current ? "true" : null } },
      face(botOf(j.bot), 38, j.mood === "stuck" ? "sleep" : j.mood),
      el("span", {}, el("b", { textContent: j.title }), el("small", { textContent: lineOf(j) })),
      j.mood === "knock" ? el("i", { className: "dot gold", attrs: { title: "Knocking" } }) : j.mood === "work" ? el("i", { className: "dot busy", attrs: { title: "Working" } })
        : j.news && j.id !== current ? el("i", { className: "dot", attrs: { title: "New" } }) : el("time", { textContent: when(j.updated) }))))));
  if (!jobs.length) $("joblist").append(el("p", { className: "soft none", textContent: find ? "No job with those words." : "Your jobs show up here." }));
  $("joblist").scrollTop = top;
  if (held) document.querySelector(`#joblist a[href="${held}"]`)?.focus();
  const knocking = state.jobs.filter((j) => j.mood === "knock").length;
  $("count").hidden = !knocking;
  $("count").textContent = knocking;
  $("count").setAttribute("aria-label", `${knocking} knocking`);
  $("guesscount").hidden = !state.guesses;
  $("guesscount").textContent = state.guesses;
  $("guesscount").setAttribute("aria-label", `${state.guesses} to look at`);
  $("ideacount").hidden = !state.ideas;
  $("ideacount").textContent = state.ideas;
  $("ideacount").setAttribute("aria-label", `${state.ideas} to decide`);
  document.title = knocking ? `(${knocking}) Knock knock` : "KnockBot";
  navigator.setAppBadge?.(knocking).catch(() => {});
}
$("search").oninput = drawList;

// ---- a new job
const IDEAS = ["Find three quiet desk fans, compare them, and save the comparison in my shared folder", "Read the files in my shared folder and tell me what's in them", "Write a packing list for a weekend by the sea and save it"];
function drawStart() {
  const free = state.bots.filter((b) => b.on), bot = free.find((b) => b.id === chosenBot) || free[0];
  if (!bot) { $("hello").textContent = "Every bot is switched off"; $("startform").hidden = true; $("ideas").replaceChildren(el("a", { className: "btn main", href: "#bots", textContent: "Switch one on" })); return; }
  if ($("greeter").dataset.bot !== bot.id + bot.color + bot.shape) { $("greeter").dataset.bot = bot.id + bot.color + bot.shape; $("greeter").replaceChildren(face(bot, 132)); }
  const ready = Boolean(state.brain.model);
  $("hello").textContent = ready ? `What should ${bot.name} do?` : "First, choose a brain for your bots";
  $("startform").hidden = !ready;
  $("pickbot").replaceChildren(...(ready && free.length > 1 ? free.map((b) => el("button", { type: "button", className: "chip", attrs: { "aria-pressed": String(b === bot) }, onclick: () => { chosenBot = b.id; drawStart(); } }, face(b, 24), b.name)) : []));
  $("ideas").replaceChildren(...(ready ? (state.jobs.length < 3 ? IDEAS : []).map((t) => el("button", { type: "button", className: "chip idea", textContent: t, onclick: () => { $("starttext").value = t; grow($("starttext")); $("starttext").focus(); } }))
    : [el("a", { className: "btn main", href: "#brain", textContent: "Choose a brain" })]));
}
$("startform").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("starttext").value.trim(), button = e.target.querySelector("button");
  if (!text || button.disabled) return $("starttext").focus();
  button.disabled = true;
  try {
    const { id } = await api("jobs", "POST", { text, bot: state.bots.find((b) => b.id === chosenBot)?.on ? chosenBot : undefined });
    $("starttext").value = ""; grow($("starttext"));
    state = await api("state");
    location.hash = `job/${id}`;
  } catch (err) { said(err); }
  button.disabled = false;
};
function grow(box) { box.style.height = "auto"; box.style.height = Math.min(box.scrollHeight, 200) + "px"; }
function enterSends(box, form) {
  box.addEventListener("input", () => grow(box));
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } });
}
enterSends($("starttext"), $("startform"));
watchPointer($("greeter"));

// ---- one job
const STEP = {
  browser_navigate: "Opened", browser_navigate_back: "Went back", browser_snapshot: "Read the page", browser_find: "Looked for",
  browser_wait_for: "Waited", browser_click: "Clicked", browser_type: "Typed", browser_fill_form: "Filled in a form", load_page_parts: "Loaded missing parts", web_search: "Searched the web for",
  browser_select_option: "Chose an option", browser_press_key: "Pressed", list_files: "Looked in your files", read_file: "Read", write_file: "Saved", make_pdf: "Made", move_file: "Moved", delete_file: "Deleted",
  remember: "Remembered:", find_links: "Looked in your links", open_skill: "Used its skill", suggest_change: "Suggested a change", suggest_bot: "Suggested a bot:", hand_off: "Handed over:",
};
const PLAIN = new Set(["browser_snapshot", "browser_navigate_back", "browser_wait_for", "browser_fill_form", "browser_select_option", "list_files", "load_page_parts", "find_links"]);
const stepWords = (s) => s.tool === "suggest_change" && s.about.startsWith("skill:") ? ["Improved its skill", s.about.slice(6).trim()] : [STEP[s.tool] || "Took a step", PLAIN.has(s.tool) || /^e\d+$/.test(s.about) ? "" : s.about.replace(/^https?:\/\/(www\.)?/, "")];
const fileLink = (path) => el("a", { href: "#files/" + path.split("/").map(encodeURIComponent).join("/"), textContent: path, title: "Open the file" });
function linked(text) {  // web addresses, and files this job made
  const files = (chats[current]?.files || []).toSorted((a, b) => b.length - a.length);
  const inFiles = (t) => { const f = files.find((x) => t.includes(x)); if (!f) return [t]; const i = t.indexOf(f); return [...inFiles(t.slice(0, i)), fileLink(f), ...inFiles(t.slice(i + f.length))]; };
  return text.split(/(https?:\/\/[^\s<>"')\]]+[^\s<>"')\].,;:!?])/).map((t, i) => i % 2 ? el("a", { href: t, textContent: t, target: "_blank", rel: "noopener noreferrer" }) : inFiles(t)).flat();
}
const ANSWER = { copy: "You had it saved as a new file", back: "You sent it back", yes: "You said yes", no: "You said no", stopped: "You stopped this", text: "You answered" };
function past(k) {  // a knock that's behind you
  if (k.kind === "tell") return el("div", { className: "told" }, el("b", { textContent: k.title }), k.detail ? el("p", {}, linked(k.detail)) : null);
  const a = k.answer;
  if (k.kind === "review" && a?.answer === "yes") return el("div", { className: "asked" }, el("b", { textContent: "You approved this" }), el("details", {}, el("summary", { textContent: k.title }), el("p", { textContent: a.note || k.draft })));
  return el("div", { className: "asked" }, a ? el("b", { textContent: (ANSWER[a.answer] || "Answered") + (a.note ? `: ${a.note}` : "") }) : null, el("span", { textContent: k.title }));
}
const PART = { knock: "Knocking", work: "Working", queue: "Waiting for its turn", stuck: "Paused" };
function handed(c) {
  const bot = botOf(c.bot);
  return el("a", { className: "handed", href: `#job/${c.id}` }, face(bot, 34, c.mood === "stuck" ? "sleep" : c.mood), el("span", {}, el("b", { textContent: `${bot.name}: ${c.title}` }), el("small", { textContent: PART[c.mood] || c.line || "Done" })));
}
function drawSteps(steps, live) {
  const rows = steps.map((s) => { const [verb, about] = stepWords(s); return el("li", {}, el("b", { textContent: verb }), ...(about ? [" ", ...linked(about)] : [])); });
  if (live) return el("ul", { className: "steps live" }, rows.slice(-1));
  if (steps.length < 3) return el("ul", { className: "steps" }, rows);
  const sites = new Set(steps.filter((s) => s.tool === "browser_navigate").map((s) => { try { return new URL(s.about).hostname.replace(/^www\./, ""); } catch { return null; } }).filter(Boolean));
  return el("details", { className: "steps" }, el("summary", { textContent: `${steps.length} steps` + (sites.size ? ` on ${[...sites].slice(0, 3).join(", ")}${sites.size > 3 ? " and more" : ""}` : "") }), el("ul", {}, rows));
}
// Turn messages into blocks: what you said, what the bot said, and runs of steps in between.
function blocks(chat) {
  const out = [];
  let used = [];  // the memories the latest answer started from
  for (const m of chat.messages) {
    if (m.role === "user") used = []; else if (m.minded?.length) used = m.minded;
    if (m.role === "user" || m.role === "notice") { out.push({ type: m.role, key: "m" + m.id, m }); continue; }
    if (m.text) out.push({ type: "said", key: "m" + m.id, m, used });
    for (const [i, s] of m.steps.entries()) {
      if (s.child) { out.push({ type: "handoff", key: "h" + s.child.id, c: s.child }); continue; }
      if (s.knock && s.knock.kind !== "tell" && s.knock.status === "open") continue;  // it's in the dock
      if (s.knock) { out.push({ type: "knock", key: "k" + s.knock.id, k: s.knock }); continue; }
      if (s.tool.startsWith("knock_")) continue;
      const last = out.at(-1);
      if (last?.type === "steps") last.steps.push(s); else out.push({ type: "steps", key: `s${m.id}.${i}`, steps: [s] });
    }
  }
  const last = out.at(-1);
  if (last?.type === "steps") last.live = chat.mood === "work";
  const over = chat.mood === "idle" || chat.mood === "stuck";
  out.forEach((b, i) => { if ((b.type === "said" || b.type === "notice") && (i === out.length - 1 ? over : b.type === "said" && out[i + 1].type === "user")) b.done = true; });
  if (over && chat.learned?.length) out.push({ type: "learned", key: "learned", facts: chat.learned.slice(-5) });
  return out;
}
let shownJob = null, nodes = new Map(), dockKey = "", dockSince = 0;
function drawJob() {
  const chat = chats[current], info = state.jobs.find((j) => j.id === current) || (chat?.parent ? chat : null);
  if (!info) { if (shownJob !== current) return; toast("That job is gone."); location.hash = "new"; return; }
  const bot = botOf(info.bot), mood = info.mood, fresh = shownJob !== current;
  if (document.activeElement !== $("title") || fresh) $("title").value = info.title;
  $("title").readOnly = Boolean(chat?.parent);
  $("delete").hidden = !chat || Boolean(chat.parent);
  $("toflow").hidden = !chat || Boolean(chat.parent || chat.workflow) || mood !== "idle";
  if (!chat) { shownJob = null; $("messages").replaceChildren(); $("dock").replaceChildren(); dockKey = ""; $("watch").hidden = true; return; }
  const thread = $("thread"), atEnd = fresh || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 90;
  if (fresh) { nodes = new Map(); dockKey = ""; }
  let speaker = null;
  const next = new Map();
  for (const b of blocks({ ...chat, mood })) {
    const lead = b.type !== "user" && b.type !== "notice" && speaker !== "bot";
    speaker = b.type === "user" || b.type === "notice" ? b.type : "bot";
    const lastNotice = b.type === "notice" && b.m.retry && mood === "stuck" && b.m === chat.messages.at(-1);
    const sum = JSON.stringify([b, lead, lastNotice]), old = nodes.get(b.key);
    if (old?.sum === sum) { next.set(b.key, old); continue; }
    const inner = b.type === "user" ? el("div", { className: "you", textContent: b.m.text })
      : b.type === "notice" ? el("div", { className: "note" }, el("span", { textContent: b.m.text }), lastNotice ? el("button", { className: "btn", type: "button", textContent: "Carry on", onclick: () => api(`jobs/${current}/retry`, "POST").catch(said) }) : null, b.done ? feedback(chat.id, b.m) : null)
      : b.type === "said" ? b.done ? el("div", {}, el("div", { className: "words" }, linked(b.m.text)), el("div", { className: "under-answer" }, feedback(chat.id, b.m), b.used?.length ? minded(b.used) : null)) : el("div", { className: "words" }, linked(b.m.text)) : b.type === "knock" ? past(b.k) : b.type === "handoff" ? handed(b.c) : b.type === "learned" ? learned(b.facts) : drawSteps(b.steps, b.live);
    if (old?.node.querySelector("details[open]")) inner.open = true;
    next.set(b.key, { sum, node: speaker === "bot" ? el("div", { className: lead ? "bot lead" : "bot" }, lead ? face(bot, 40) : null, lead ? el("b", { className: "who", textContent: bot.name }) : null, inner) : inner });
  }
  if (mood === "work" || mood === "queue") next.set("busy", { sum: mood, node: nodes.get("busy")?.sum === mood ? nodes.get("busy").node : el("div", { className: "busy" }, face(bot, 40, "work"), el("span", { textContent: chat.workflow ? "Running the steps" : mood === "queue" ? `${bot.name} starts when another job is done` : `${bot.name} is working` })) });
  nodes = next;
  const want = [...next.values()].map((n) => n.node), have = $("messages");
  want.forEach((n, i) => { if (have.children[i] !== n) have.insertBefore(n, have.children[i] || null); });
  while (have.children.length > want.length) have.lastChild.remove();
  shownJob = current;
  drawDock(bot, mood);
  drawBrowser(chat, bot);
  if (atEnd) thread.scrollTop = thread.scrollHeight;
}

// The dock: the message box, or the knock you need to answer. Always in the same place.
function drawDock(bot, mood) {
  const k = mood === "knock" ? state.knocks.find((x) => (x.root === current || x.job === current) && x.kind !== "tell") : null, chat = chats[current];
  const key = k ? "knock" + k.id : "box" + current + bot.name + (chat.workflow || chat.parent ? mood : "");
  if (key !== dockKey) {
    const moved = dockKey && !dockKey.startsWith("box" + current) ? true : Boolean(dockKey);
    dockKey = key; dockSince = performance.now();
    $("dock").replaceChildren(k ? knockDock(k, botOf(k.bot), moved) : chat.workflow || chat.parent ? follows(chat, mood) : messageBox(bot));
    if (!k && wide.matches && !getSelection().toString()) $("dock").querySelector("textarea")?.focus({ preventScroll: true });
  }
  if (!k && !chat.workflow && !chat.parent) {
    const going = mood === "work" || mood === "queue", form = $("dock").firstChild;
    form.querySelector(".send").hidden = going;
    form.querySelector(".stop").hidden = !going;
  }
}
function follows(chat, mood) {  // a part of another job, or a workflow's run: nothing to type here
  const going = mood === "work" || mood === "queue";
  return el("div", { className: "note" }, el("span", { textContent: chat.parent ? "This is part of a bigger job." : going ? "This run follows its workflow." : "This run is over." }), chat.parent ? el("a", { className: "btn", href: `#job/${chat.parent}`, textContent: "Open the whole job" }) : el("a", { className: "btn", href: `#workflows/${chat.workflow}`, textContent: "Open the workflow" }),
    going ? el("button", { className: "btn", type: "button", textContent: "Stop", onclick: () => api(`jobs/${chat.id}/stop`, "POST").catch(said) }) : null);
}
function review(k, bot, moved) {  // a workflow's "ask me first": approve it, change the words, send it back or stop
  let sent = false;
  const answer = async (body) => { if (sent || performance.now() - dockSince < 600) return; sent = true; try { await api("knocks/" + k.id, "POST", body); } catch (err) { sent = false; said(err); } };
  const text = el("textarea", { className: "write short", value: k.draft, attrs: { "aria-label": "The result. You can change it" } }), note = el("input", { placeholder: "What should be different?", autocomplete: "off", attrs: { "aria-label": "Send it back with a note" } });
  const yes = el("button", { className: "btn main", type: "button", onclick: () => answer({ answer: "yes", note: text.value }) }, "Approve", el("kbd", { textContent: "⌘↩" }));
  note.oninput = () => (yes.disabled = Boolean(note.value.trim()));  // a note means "not yet", so approving can't lose it
  requestAnimationFrame(() => (text.style.height = Math.min(text.scrollHeight + 2, innerHeight * 0.45) + "px"));
  dockYes = () => { if (note.value.trim()) answer({ answer: "back", note: note.value }); else answer({ answer: "yes", note: text.value }); };
  return el("section", { className: moved ? "knock arrive" : "knock", attrs: { "aria-label": "Your turn" } }, face(bot, 76, "knock", true), el("div", { className: "what full" }, el("p", { className: "kk", textContent: "Knock knock. Your turn" }), el("h2", { textContent: k.title }), text),
    el("div", { className: "row" }, yes, el("button", { className: "btn quiet", type: "button", textContent: "Stop the run", onclick: () => answer({ answer: "stop" }) })),
    el("form", { className: "reply", onsubmit: (e) => { e.preventDefault(); if (note.value.trim()) answer({ answer: "back", note: note.value }); } }, note, el("button", { className: "btn", textContent: "Send back" })));
}
function messageBox(bot) {
  const job = current;
  const box = el("textarea", { rows: 1, value: drafts[job] || "", placeholder: `Tell ${bot.name} what's next`, attrs: { "aria-label": `Message ${bot.name}` }, oninput: () => (drafts[job] = box.value) });
  const form = el("form", { className: "composer", onsubmit: async (e) => {
    e.preventDefault();
    const text = box.value.trim();
    if (!text || !form.querySelector(".stop").hidden) return;
    box.value = drafts[job] = ""; grow(box);
    try { await api(`jobs/${job}/messages`, "POST", { text }); } catch (err) { box.value = drafts[job] = text; said(err); }
  } }, box, el("button", { className: "btn main send", textContent: "Send" }), el("button", { className: "btn stop", type: "button", textContent: "Stop", hidden: true, onclick: () => api(`jobs/${job}/stop`, "POST").catch(said) }));
  enterSends(box, form);
  requestAnimationFrame(() => grow(box));
  return form;
}
let dockYes = null;  // what ⌘↩ does
function knockDock(k, bot, moved) {
  if (k.kind === "review") return review(k, bot, moved);
  let sent = false;
  const answer = async (body) => {
    if (sent || performance.now() - dockSince < 600) return;  // it just appeared: that press was meant for something else
    sent = true;
    try { await api("knocks/" + k.id, "POST", body); } catch (err) { sent = false; said(err); }
  };
  const ask = k.kind === "ask", opens = k.opens?.length, gives = k.gives?.length;
  const note = el("input", { placeholder: ask ? "Type your answer" : "Or say what to do instead", autocomplete: "off", attrs: { "aria-label": ask ? "Your answer" : "Say no, and what to do instead" } });
  const reply = el("form", { className: "reply", onsubmit: (e) => { e.preventDefault(); if (note.value.trim()) answer({ answer: ask ? "text" : "no", note: note.value }); } }, note, el("button", { className: "btn", textContent: ask ? "Answer" : "Send" }));
  const yes = { answer: "yes" };
  dockYes = () => { if (note.value.trim()) reply.requestSubmit(); else if (!ask) answer(yes); };  // words you typed are never a yes
  const buttons = ask ? (k.choices || []).map((c) => el("button", { className: "btn", type: "button", textContent: c, onclick: () => answer({ answer: "text", note: c }) })) : [
    el("button", { className: "btn main", type: "button", onclick: () => answer(yes) }, gives ? "Yes, this time" : opens ? "Yes, for this job" : "Yes, go ahead", el("kbd", { textContent: "⌘↩" })),
    k.copy ? el("button", { className: "btn", type: "button", textContent: "Save as a new file", title: k.copy, onclick: () => answer({ answer: "copy" }) }) : null,
    el("button", { className: "btn", type: "button", textContent: "No", onclick: () => answer({ answer: "no" }) }),
    gives ? k.keep && el("button", { className: "btn quiet", type: "button", textContent: `Always give ${k.gives_to} ${gives > 1 ? "these" : "this"}`, onclick: () => answer({ answer: "always" }) }) : opens || k.site ? el("button", { className: "btn quiet", type: "button", textContent: opens ? (opens > 1 ? "Always allow these sites" : `Always allow ${k.opens[0]}`) : `Stop asking on ${k.site}`, onclick: () => answer({ answer: "always" }) }) : null];
  return el("section", { className: moved ? "knock arrive" : "knock", attrs: { "aria-label": `${bot.name} is knocking` } }, face(bot, 76, "knock", true),
    el("div", { className: "what" }, el("p", { className: "kk", textContent: ask ? "Knock knock. A question" : "Knock knock. May I?" }), el("h2", { textContent: k.title }),
      gives ? el("ul", { className: "gives" }, k.gives.map((g) => el("li", {}, el("b", { textContent: g.shown }), g.where ? ` in ${g.where === "the web address" ? g.where : `“${g.where}”`}` : ""))) : null, k.detail ? el("p", { className: "detail", textContent: k.detail }) : null,
      k.diff?.length ? k.diff.every((r) => r[0] === "+") ? el("div", { className: "fresh", textContent: k.diff.map((r) => r.slice(1)).join("\n") })  // all new: just the text
        : el("pre", { className: "diff" }, k.diff.map((r) => el("span", { className: r[0] === "+" ? "add" : r[0] === "-" ? "cut" : "", textContent: `${r}\n` }))) : null),
    k.picture ? el("button", { className: "shot", type: "button", attrs: { "aria-label": "See the page as it was" }, onclick: () => bigger(`/api/knocks/${k.id}.jpg`) }, el("img", { src: `/api/knocks/${k.id}.jpg`, alt: "The page when the bot knocked" })) : null,
    buttons.length ? el("div", { className: "row" }, buttons) : null, reply);
}

// ---- the browser panel
const roomy = matchMedia("(min-width: 1021px)");  // below this the panel floats over the chat, so it starts shut
let panelOpen = roomy.matches && keep.get("panel") !== "shut";
roomy.addEventListener("change", () => { panelOpen = roomy.matches && keep.get("panel") !== "shut"; if (current && state) drawJob(); });
function drawBrowser(chat, bot) {
  const b = chat.browser, has = Boolean(b?.picture);
  $("panel").hidden = !has;
  $("panel").setAttribute("aria-pressed", String(panelOpen));
  $("panel").title = panelOpen ? "Hide the browser" : "Show the browser";
  $("panel").setAttribute("aria-label", $("panel").title);
  $("watch").hidden = !(has && panelOpen);
  if (!has || !panelOpen) return;
  $("address").textContent = b.url.replace(/^https?:\/\/(www\.)?/, "");
  if ($("picture").dataset.of !== chat.stamp) { $("picture").dataset.of = chat.stamp; $("picture").src = `/api/jobs/${chat.browser_of}/browser.jpg?${encodeURIComponent(chat.stamp)}`; }
  $("stopped").replaceChildren(...(b.stopped.length ? [el("details", {}, el("summary", { textContent: `${b.stopped.length} other ${b.stopped.length > 1 ? "sites" : "site"} stopped` }),
    el("p", { className: "soft", textContent: "This page wanted these too. Most are ads or trackers. Allow one only if the page doesn't work without it." }),
    b.stopped.map((s) => siteLine(s, "Allow", () => api("sites", "POST", { site: s }).then(() => toast(`Allowed ${s}`)))))] : []));
}
$("panel").onclick = () => { panelOpen = !panelOpen; if (roomy.matches) keep.set("panel", panelOpen ? "open" : "shut"); drawJob(); };
function bigger(src) { $("big").firstChild.src = src; $("big").showModal(); }
$("zoom").onclick = () => bigger($("picture").src);
$("big").onclick = () => $("big").close();
$("title").onkeydown = (e) => { if (e.key === "Enter") e.target.blur(); if (e.key === "Escape") { e.target.value = state.jobs.find((j) => j.id === current)?.title || ""; e.target.blur(); } };
$("title").onblur = () => {
  const now = state.jobs.find((j) => j.id === current), title = $("title").value.trim();
  if (!now || title === now.title) return;
  if (!title) return void ($("title").value = now.title);
  now.title = title;
  api(`jobs/${current}`, "PATCH", { title }).catch(said);
};
$("toflow").onclick = () => (location.hash = `workflows/from/${current}`);
$("delete").onclick = () => $("sure").showModal();
$("sure").onclose = async () => {
  const yes = $("sure").returnValue === "yes", job = current;
  $("sure").returnValue = "";
  if (!yes) return;
  try { location.hash = "new"; await api(`jobs/${job}`, "DELETE"); delete chats[job]; toast("Job deleted"); } catch (err) { said(err); }
};

// ---- the dashboard
let dashTimer = 0, dashAt = 0;
async function loadDashboard() {
  clearTimeout(dashTimer);
  if (page !== "dashboard") return;
  if (document.visibilityState === "visible") {
    const soon = 800 - (performance.now() - dashAt);  // a busy bot changes things many times a second
    if (soon > 0) { dashTimer = setTimeout(loadDashboard, soon); return; }
    dashAt = performance.now();
    try {
      const d = await api(`dashboard?today=${new Date().setHours(0, 0, 0, 0) / 1000}`);
      if (page !== "dashboard") return;
      drawDashboard(d, state, { ...tools, stop: (job) => api(`jobs/${job}/stop`, "POST").catch(said) });
    } catch (err) { said(err); }
  }
  clearTimeout(dashTimer);
  dashTimer = setTimeout(loadDashboard, 15000);
}

$("stopall").onclick = async () => {
  if (state.paused) return void api("stop", "DELETE").then(() => toast("Schedules run again")).catch(said);
  if (!await sure({ title: "Stop everything?", about: "Every bot that is working stops now, and no schedule starts until you say so. Jobs that wait for your answer stay.", yes: "Stop everything", danger: true })) return;
  try { const { stopped } = await api("stop", "POST"); toast(stopped ? `Stopped ${stopped} ${stopped === 1 ? "job" : "jobs"}. Schedules are paused.` : "Schedules are paused."); } catch (err) { said(err); }
};

// ---- rules
function siteLine(site, button, act) {
  return el("div", { className: "rule site" }, el("b", { textContent: site }), el("button", { className: "btn", type: "button", textContent: button, attrs: { "aria-label": `${button} ${site}` }, onclick: () => act().catch(said) }));
}
function drawRules() {
  const held = document.activeElement?.dataset?.rule;
  $("rulelist").replaceChildren(...state.rules.map((r) => el("div", { className: "rule" }, el("div", {}, el("b", { textContent: r.title }), el("p", { className: "soft", textContent: r.about })),
    el("div", { className: "segments", attrs: { role: "group", "aria-label": r.title } }, ["allow", "knock", "block"].map((l) => el("button", { type: "button", textContent: l[0].toUpperCase() + l.slice(1), disabled: l === "allow" && r.no_allow,
      attrs: { class: l, "aria-pressed": String(l === r.level), "data-rule": r.key + l, title: l === "allow" && r.no_allow ? "This one always asks or stays blocked" : null }, onclick: () => api("rules", "PUT", { [r.key]: l }).catch(said) }))))));
  if (held) document.querySelector(`[data-rule="${held}"]`)?.focus();
  $("sitelist").replaceChildren(...(state.sites.length ? state.sites.map((s) => siteLine(s, "Remove", () => api("sites/" + encodeURIComponent(s), "DELETE")))
    : [el("p", { className: "soft none", textContent: "No sites yet. Bots knock before they open one." })]));
  $("minelist").replaceChildren(...(state.mine.length ? state.mine.map((m) => el("div", { className: "rule site" }, el("div", {}, el("b", { textContent: m.label }), el("p", { className: "soft", textContent: m.shown })),
    el("button", { className: "btn", type: "button", textContent: "Remove", attrs: { "aria-label": `Remove ${m.label}` }, onclick: () => api("mine/" + m.id, "DELETE").catch(said) })))
    : [el("p", { className: "soft none", textContent: "Nothing yet. Start with your full name and your home address." })]));
  $("given").replaceChildren(...(state.given.length ? [el("h2", { textContent: "Sites that may have some details" }), el("p", { className: "soft", textContent: "Bots give them these without asking." }),
    el("div", { className: "card" }, state.given.map((g) => el("div", { className: "rule site" }, el("div", {}, el("b", { textContent: g.site }), el("p", { className: "soft", textContent: g.kinds.join(", ") })),
      el("button", { className: "btn", type: "button", textContent: "Ask me again", attrs: { "aria-label": `Ask me again on ${g.site}` }, onclick: () => api("given/" + encodeURIComponent(g.site), "DELETE").catch(said) }))))] : []));
  $("grants").replaceChildren(...(state.grants.length ? [el("h2", { textContent: "Sites where buttons don't knock" }), el("p", { className: "soft", textContent: "Bots still knock before anything that looks like buying, sending or deleting." }),
    el("div", { className: "card" }, state.grants.map((g) => siteLine(g, "Ask me again", () => api("grants/" + encodeURIComponent(g), "DELETE"))))] : []));
}
$("addsite").onsubmit = async (e) => {
  e.preventDefault();
  $("sitesays").textContent = "";
  if (!$("newsite").value.trim()) return $("newsite").focus();
  try { await api("sites", "POST", { site: $("newsite").value }); $("newsite").value = ""; } catch (err) { $("sitesays").textContent = err.message; }
};

$("addmine").onsubmit = async (e) => {
  e.preventDefault();
  $("minesays").textContent = "";
  const [label, value] = [$("minelabel"), $("minevalue")], empty = [label, value].find((i) => !i.value.trim());
  if (empty) return empty.focus();
  try { await api("mine", "POST", { label: label.value, value: value.value }); label.value = value.value = ""; label.focus(); } catch (err) { $("minesays").textContent = err.message; }
};

// ---- brain
let provider = "local", asked = "", which = "main";
const brainNow = () => which === "main" ? state.brain : state.brain.others[which] || { provider: "", others: {} };
function pick(id) {
  const b = brainNow(), p = state.brain.presets[id], same = b.provider === id;
  $("brainname").value = $("brainname").value || b.name || "";
  $("namerow").hidden = which === "main";
  $("price_in").value = (same && b.price_in) || ""; $("price_out").value = (same && b.price_out) || "";
  $("brainwhich").replaceChildren(...[["main", "Main"], ...Object.entries(state.brain.others).map(([k, o]) => [k, o.name]), ["new", "Add another"]].map(([k, t]) => el("button", { type: "button", className: "chip", textContent: t, attrs: { "aria-pressed": String(k === which) }, onclick: () => { which = k; $("brainname").value = ""; pick(brainNow().provider || "local"); } })));
  $("brainremove").hidden = which === "main" || which === "new";
  provider = id;
  $("model").value = same ? b.model : p.model;
  $("model").placeholder = "Model name";
  $("url").value = same ? b.url : p.url;
  $("urlrow").hidden = id !== "local";
  $("key").value = "";
  $("key").placeholder = same && b.has_key ? "Saved. Leave empty to keep it" : id === "local" ? "Only if your server needs one" : "";
  $("brainsays").textContent = ""; $("found").replaceChildren(); $("models").replaceChildren(); asked = "";
  $("presets").replaceChildren(...Object.entries(state.brain.presets).map(([k, v]) => el("button", { type: "button", textContent: v.label, attrs: { "aria-pressed": String(k === id) }, onclick: () => pick(k) })));
  findModels();
}
async function findModels() {  // ask the server what it has, so nobody has to type a model's name
  const url = $("url").value.trim(), ask = provider + url + $("key").value;
  if (provider !== "local" || !url || ask === asked) return;
  asked = ask;
  try {
    const { models } = await api("brain/models", "POST", { url, key: $("key").value });
    if (ask !== asked) return;
    $("models").replaceChildren(...models.map((m) => el("option", { value: m })));
    const draw = () => $("found").replaceChildren(el("span", { className: "soft", textContent: models.length ? "Found there:" : "That server has no models yet." }), ...models.slice(0, 12).map((m) => el("button", { type: "button", className: "chip", textContent: m, attrs: { "aria-pressed": String($("model").value === m) }, onclick: () => { $("model").value = m; draw(); } })));
    if (!$("model").value && models.length) $("model").value = models[0];
    draw();
  } catch (err) { if (ask === asked) $("found").replaceChildren(el("span", { className: "soft", textContent: err.message })); }
}
$("url").onchange = $("key").onchange = findModels;
$("brainform").onsubmit = async (e) => {
  e.preventDefault();
  const button = e.target.querySelector(".main");
  button.disabled = true;
  $("brainsays").textContent = "Saying hello to it…";
  try {
    const r = await api("brain", "PUT", { id: which, name: $("brainname").value, provider, model: $("model").value, url: $("url").value, key: $("key").value, price_in: $("price_in").value, price_out: $("price_out").value });
    const old = new Set(Object.keys(state.brain.others));
    state = await api("state");
    if (which === "new") { which = Object.keys(state.brain.others).find((k) => !old.has(k)) || "main"; pick(provider); }
    $("key").value = "";
    $("brainsays").replaceChildren(r.tools ? "It works. " : "It answers, but it didn't use a tool when asked. Bots need that for almost everything, so another model may work better. ", el("a", which === "main" ? { href: "#new", textContent: "Start a job" } : { href: "#bots", textContent: "Pick a bot to use it" }));
  } catch (err) { $("brainsays").textContent = err.message; }
  button.disabled = false;
};

$("brainremove").onclick = async () => {
  try { await api("brains/" + which, "DELETE"); which = "main"; $("brainname").value = ""; state = await api("state"); pick(state.brain.provider || "local"); toast("Removed. Bots that used it are back on the main brain."); } catch (err) { said(err); }
};
$("capform").onsubmit = async (e) => { e.preventDefault(); try { await api("settings", "PUT", { cap: $("cap").value }); $("cap").blur(); toast(Number($("cap").value) ? `Bots stop at $${Number($("cap").value)} a day` : "No daily limit"); } catch (err) { said(err); } };

// ---- knocks reach you outside this window too: two soft thuds and a notification
let audio = null;
const seen = new Set();
const alertsOn = () => keep.get("alerts") === "on";
function thud(at) {
  const o = audio.createOscillator(), g = audio.createGain();
  o.frequency.setValueAtTime(190, at); o.frequency.exponentialRampToValueAtTime(70, at + 0.09);
  g.gain.setValueAtTime(0.5, at); g.gain.exponentialRampToValueAtTime(0.001, at + 0.16);
  o.connect(g).connect(audio.destination); o.start(at); o.stop(at + 0.17);
}
async function knockSound() {
  audio ||= new AudioContext();
  await audio.resume();
  thud(audio.currentTime + 0.02); thud(audio.currentTime + 0.24);
}
function drawAlerts() {
  $("alerts").classList.toggle("on", alertsOn());
  $("alerts").setAttribute("aria-pressed", String(alertsOn()));
  $("alerts").lastChild.textContent = "Sound";
  $("alerts").title = alertsOn() ? "Knocks make a sound and a notification" : "Knocks are silent";
}
$("alerts").onclick = async () => {
  keep.set("alerts", alertsOn() ? "off" : "on");
  drawAlerts();
  if (!alertsOn()) return;
  knockSound().catch(() => {});
  if ("Notification" in window) await Notification.requestPermission();
};
function announce(first) {
  const fresh = state.knocks.filter((k) => !seen.has(k.id));
  fresh.forEach((k) => seen.add(k.id));
  if (first || !fresh.length) return;
  const away = !document.hasFocus(), other = fresh.find((k) => k.root !== current && k.job !== current), k = away ? fresh[0] : other;
  if (alertsOn() && (away || other)) knockSound().catch(() => {});
  if (!k) return;
  const name = botOf(k.bot).name;
  if (away && alertsOn() && "Notification" in window && Notification.permission === "granted") {
    const n = new Notification(k.kind === "tell" ? `${name}: ${k.title}` : `${name} is knocking`, { body: k.kind === "tell" ? k.detail : k.title, icon: "/icon-512.png", tag: k.id });
    n.onclick = () => { window.focus(); location.hash = `job/${k.root}`; n.close(); };
  } else if (!away) {
    toast(k.kind === "tell" ? k.title : `${name} is knocking: ${k.title}`, { href: `#job/${k.root}`, seconds: 8 });
  }
}

// ---- keeping up
async function loadJob() {
  const job = current;
  if (!job) return;
  try {
    const chat = await api(`jobs/${job}`);
    chat.stamp = `${chat.messages.at(-1)?.id}.${chat.messages.at(-1)?.steps.length}.${chat.browser?.url}.${chat.mood}.${JSON.stringify(chat.learned)}`;
    chats[job] = chat;
    if (job !== current) return;
    drawJob();
    const info = state.jobs.find((j) => j.id === job);
    if (document.visibilityState === "visible" && (info?.news || state.knocks.some((k) => k.job === job && k.kind === "tell"))) await api(`jobs/${job}/seen`, "POST");
  } catch (err) { if (err.status === 404 && job === current) { toast("That job is gone."); location.hash = "new"; } }
}
let busy = false, again = false;
async function refresh() {
  if (busy) { again = true; return; }
  busy = true;
  try {
    const first = !state;
    state = await api("state");
    if (first) { drawAlerts(); const tz = Intl.DateTimeFormat().resolvedOptions().timeZone; if (tz && tz !== state.tz) api("settings", "PUT", { tz }).catch(() => {}); if (!location.hash && !state.brain.model) location.hash = "new"; route(); }
    else { drawList(); if (page === "jobs" && !current) drawStart(); if (page === "dashboard") loadDashboard(); await REFRESH[page]?.(state); await loadJob(); }
    drawRules();
    $("stopall").textContent = state.paused ? "Start schedules again" : "Stop everything";
    if (document.activeElement !== $("cap")) $("cap").value = state.cap || "";
    $("spent").textContent = state.spent ? `About $${state.spent.toFixed(2)} so far today, from the prices you entered.` : "Counted from the prices you enter above. Local models are free.";
    announce(first);
  } catch (err) { console.error(err); }
  busy = false;
  if (again) { again = false; refresh(); }
}
let lost = 0;
const events = new EventSource("/api/events");
events.onmessage = () => { if (lost) { clearTimeout(lost); lost = 0; toast(""); } refresh(); };
events.onerror = () => { lost ||= setTimeout(() => toast("KnockBot isn't running. Start it, and this page picks up again.", { stay: true }), 2500); };
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && state) refresh(); });

addEventListener("keydown", (e) => {
  const typing = e.target.matches?.("input, textarea, select"), open = document.querySelector("dialog[open]");
  if (open) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); if (page !== "jobs") location.hash = "new"; requestAnimationFrame(() => { $("search").focus(); $("search").select(); }); }
  else if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && $("dock").querySelector(".knock") && page === "jobs" && current) { e.preventDefault(); dockYes?.(); }
  else if (e.key === "Escape" && typing) { if (e.target.id === "search") { e.target.value = ""; drawList(); } e.target.blur(); }
  else if (!typing && !e.metaKey && !e.ctrlKey && !e.altKey && e.key.toLowerCase() === "n") { e.preventDefault(); location.hash = "new"; if (current === null) $("starttext").focus(); }
  else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && (e.target.id === "search" || e.target.closest?.("#joblist"))) {
    const items = [...document.querySelectorAll("#joblist a")], at = items.indexOf(e.target) + (e.key === "ArrowDown" ? 1 : -1);
    e.preventDefault(); (at < 0 ? $("search") : items[Math.min(at, items.length - 1)])?.focus();
  }
});
