// The Workflows screen: jobs with fixed steps, and when they run.
import { $, api, el, fill, said, toast, when } from "./dom.js";
import { face } from "./faces.js";
import { ICONS, ask, button, icon, picked } from "./pane.js";

const EVERY = { "": "Only when I start it", day: "Every day", weekdays: "Weekdays", weekend: "Weekends", monday: "Every Monday", tuesday: "Every Tuesday", wednesday: "Every Wednesday", thursday: "Every Thursday", friday: "Every Friday", saturday: "Every Saturday", sunday: "Every Sunday" };
const MOOD = { knock: "Waiting for you", work: "Running", queue: "In line", stuck: "Paused", idle: "Done" };
let state = null, tools = null, id = "", all = null, draft = null, draftOf = "", changed = false, shown = "";
addEventListener("beforeunload", (e) => { if (changed) e.preventDefault(); });

export async function showWorkflows(parts, now, with_) {
  tools = with_;
  const was = id;
  id = parts[0] || "";
  if (id === "from") {
    try { draft = await api(`jobs/${parts[1]}/plan`); draftOf = id = "new"; changed = true; } catch (e) { said(e); id = ""; }
  } else if (id !== was || !id) { draft = null; draftOf = ""; changed = false; }
  shown = "";
  picked("workflows", Boolean(id));
  await refreshWorkflows(now);
}
const say = (w) => w.problem || (w.start.every ? `${EVERY[w.start.every]} at ${clock(w.start.at)}` : "When you start it");
const clock = (t) => new Date(`2026-01-01T${t}`).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
export async function refreshWorkflows(now) {
  state = now;
  try { all = await api("workflows"); } catch (e) { return said(e); }
  $("flowlist").replaceChildren(...(all.paused ? [el("div", { className: "paused" }, el("p", { textContent: "Schedules are paused." }), button("Start them again", () => api("stop", "DELETE").catch(said)))] : []),
    ...all.workflows.map((w) => el("a", { className: "item" + (w.on ? "" : " dim"), href: `#workflows/${w.id}`, attrs: { "aria-current": w.id === id ? "true" : null } }, el("span", {}, el("b", { textContent: w.name }), el("small", { textContent: w.on ? say(w) : "Switched off" })), w.runs[0] && w.runs[0].mood !== "idle" ? el("i", { className: w.runs[0].mood === "knock" ? "dot gold" : "dot busy", title: MOOD[w.runs[0].mood] }) : null)));
  if (!all.workflows.length) $("flowlist").append(el("p", { className: "soft none", textContent: "No workflows yet." }));
  const w = all.workflows.find((x) => x.id === id);
  if (id && id !== "new" && !w) { location.hash = "workflows"; return; }
  if (!id) { shown = ""; return empty(); }
  if (draftOf !== id) { draft = w ? structuredClone(w) : { name: "", start: {}, on: true, steps: [{ bot: state.bots[0]?.id, do: "" }] }; draftOf = id; changed = false; }
  else if (w && !changed) draft = structuredClone(w);
  const key = JSON.stringify([id, w, changed && "mine", state.bots]);
  if (key === shown || ($("flowpane").contains(document.activeElement) && document.activeElement.matches("input, textarea, select") && shown)) return drawRuns(w);
  shown = key;
  draw(w);
}
function empty() {
  $("flowpane").replaceChildren(el("div", { className: "hello" }, el("h1", { textContent: "Jobs that repeat" }), el("p", { className: "soft", textContent: "A workflow is a job with fixed steps. Bots do them in order, and it stops where you want to check. Start it yourself or give it a time." }), el("a", { className: "btn main", href: "#workflows/new", textContent: "New workflow" }), el("p", { className: "soft small", textContent: "You can also open a finished job and choose “Make it a workflow”." })));
}
const touch = () => { changed = true; const b = $("flowpane").querySelector(".save"); if (b) b.disabled = false; };
function redraw() { touch(); draw(all.workflows.find((x) => x.id === id)); }
function draw(w) {
  const pane = $("flowpane"), scroll = pane.scrollTop, name = el("input", { className: "big", value: draft.name, placeholder: "Name this workflow", maxLength: 60, autocomplete: "off", oninput: () => { draft.name = name.value; touch(); }, attrs: { "aria-label": "Name" } });
  const every = el("select", { onchange: () => { draft.start = every.value ? { every: every.value, at: draft.start.at || "07:00" } : {}; redraw(); }, attrs: { "aria-label": "When" } }, Object.entries(EVERY).map(([k, t]) => el("option", { value: k, textContent: t, selected: k === (draft.start.every || "") })));
  const at = draft.start.every ? el("input", { type: "time", value: draft.start.at, oninput: () => { if (at.value) { draft.start.at = at.value; touch(); } }, attrs: { "aria-label": "Time" } }) : null;
  fill(pane, el("header", {}, el("a", { className: "btn ghost back", href: "#workflows", attrs: { "aria-label": "Back to all workflows" } }, icon(ICONS.back)), name,
    el("div", { className: "row" }, w ? button("Run now", async () => { if (changed) return toast("Save your changes first."); try { const r = await api(`workflows/${id}/run`, "POST"); location.hash = `job/${r.id}`; } catch (e) { said(e); } }) : null, el("button", { type: "button", className: "btn main save", textContent: "Save", disabled: !changed && Boolean(w), onclick: save }),
      w ? button("Delete", async () => { if (await ask({ title: `Delete ${w.name}?`, about: "Its past runs stay under Jobs.", yes: "Delete workflow", danger: true })) { await api("workflows/" + id, "DELETE").catch(said); changed = false; location.hash = "workflows"; } }, "quiet") : null)),
    w?.problem ? el("p", { className: "says", textContent: w.problem }) : null,
    el("div", { className: "canvas" }, el("div", { className: "node first" }, el("b", { textContent: "Start" }), el("div", { className: "row" }, every, at), draft.start.every ? el("small", { className: "soft", textContent: !draft.on ? "Switched off, so the clock doesn't start it." : w?.next && !changed ? `Next: ${new Date(w.next * 1000).toLocaleString([], { weekday: "long", hour: "numeric", minute: "2-digit" })}. ` + "It runs while your Mac is awake and Docker is on." : "A missed time runs once, when KnockBot is back." }) : null,
      draft.start.every ? el("label", { className: "tick" }, el("input", { type: "checkbox", checked: draft.on, onchange: (e) => { draft.on = e.target.checked; redraw(); } }), "Run on schedule") : null),
      draft.steps.map(node), el("div", { className: "row plus" }, button("Add a bot's step", () => { draft.steps.push({ bot: state.bots[0]?.id, do: "" }); redraw(); }), button("Ask me first", () => { draft.steps.push({ ask_me: "Is this right?" }); redraw(); }))),
    el("div", { id: "flowruns" }));
  drawRuns(w);
  pane.scrollTop = scroll;
}
function node(s, i) {
  const mine = s.ask_me !== undefined, move = (by) => { const [x] = draft.steps.splice(i, 1); draft.steps.splice(i + by, 0, x); redraw(); };
  const words = el("textarea", { rows: mine ? 1 : 3, value: mine ? s.ask_me : s.do, placeholder: mine ? "What should I ask you?" : "What should it do?", oninput: () => { if (mine) s.ask_me = words.value; else s.do = words.value; touch(); }, attrs: { "aria-label": mine ? "Question" : "Instruction" } });
  const who = mine ? null : el("select", { onchange: () => { s.bot = who.value; redraw(); }, attrs: { "aria-label": "Bot" } }, state.bots.map((b) => el("option", { value: b.id, textContent: b.name, selected: b.id === s.bot })), state.bots.some((b) => b.id === s.bot) ? null : el("option", { value: s.bot, textContent: "Choose a bot", selected: true }));
  const file = mine ? null : el("input", { value: s.save || "", placeholder: "Save as, such as fares.csv (optional)", autocomplete: "off", oninput: () => { s.save = file.value; touch(); }, attrs: { "aria-label": "Save the result as" } });
  return el("div", { className: "node" + (mine ? " mine" : "") }, el("div", { className: "row" }, mine ? el("b", { textContent: "Ask me first" }) : el("span", { className: "by" }, face(tools.botOf(s.bot), 32), who), el("span", { className: "tools" }, i ? button("↑", () => move(-1), "ghost") : null, i < draft.steps.length - 1 ? button("↓", () => move(1), "ghost") : null, el("button", { type: "button", className: "btn ghost", textContent: "Remove", onclick: () => { draft.steps.splice(i, 1); redraw(); } }))), words, file,
    mine ? el("small", { className: "soft", textContent: "You can approve it, change the words, send it back or stop. It waits as long as you take." }) : null);
}
async function save() {
  try {
    const r = await api("workflows/" + id, "PUT", draft);
    changed = false; toast("Saved");
    if (id === "new") { draftOf = ""; location.hash = `workflows/${r.id}`; } else { shown = ""; document.activeElement?.blur(); refreshWorkflows(state); }
  } catch (e) { said(e); }
}
function drawRuns(w) {
  const box = $("flowruns");
  if (!box) return;
  box.replaceChildren(...(w?.runs.length ? [el("h2", { textContent: "Runs" }), el("div", { className: "card" }, w.runs.map((r) => el("a", { className: "rule run", href: `#job/${r.id}` }, el("span", { textContent: new Date(r.at * 1000).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) }), el("b", { className: r.mood === "knock" ? "goldtext" : "", textContent: r.mood === "idle" && r.stopped ? "Stopped" : MOOD[r.mood] }))))] : []));
}
