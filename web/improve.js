// The Improve screen: what went wrong, tested changes to approve, and the jobs kept as checks.
import { $, api, el, fill, said, toast, when } from "./dom.js";
import { face } from "./faces.js";
import { ask, button, icon } from "./pane.js";

const NAMES = { prompt: "the shared guidance for every bot", instructions: "its instructions", always: "what it always remembers" };
let tools = null, shown = "", turn = 0;

export async function showImprove(parts, now, helpers) { tools = helpers; shown = ""; await refreshImprove(now); }
export async function refreshImprove(now) {
  const mine = ++turn;
  let d;
  try { d = await api("improve"); } catch (e) { return said(e); }
  if (mine !== turn) return;  // a newer answer is on its way
  $("improvego").textContent = d.running ? "Stop" : "Find improvements";
  $("improvego").className = d.running ? "btn" : "btn main";
  $("improvego").disabled = !d.running && !d.ready;
  $("improvego").onclick = () => api("improve", d.running ? "DELETE" : "POST").catch(said);
  fill($("improvesays"), d.running ? el("i", { className: "dot busy" }) : null, d.running ? `${d.words}…` : d.ready ? last(d.last, d.checks.filter((c) => !c.tried).length) : "Choose a brain first, under Brain.");
  const key = JSON.stringify([d.ideas, d.checks, now.bots]);
  if (key === shown) return;
  const open = [...$("improvebody").querySelectorAll("details[open]")].map((x) => x.dataset.key);
  shown = key;
  draw(d);
  $("improvebody").querySelectorAll("details").forEach((x) => (x.open = open.includes(x.dataset.key)));
}
function last(l, waiting) {
  if (waiting) return `${waiting} new ${waiting === 1 ? "case" : "cases"} to look at.`;
  if (!l) return "It looks at jobs that went wrong, tries one small change, and shows you only what helped.";
  const jobs = l.looked === 1 ? "1 job" : `${l.looked} jobs`;
  const what = !l.looked ? (l.end ? "" : "Nothing went wrong since the last time.") : `Looked at ${jobs}. ${l.found ? `Found ${l.found} ${l.found === 1 ? "thing" : "things"} for you.` : "Nothing to change."}`;
  return `${when(l.at)}: ${l.end ? `${l.end} ` : ""}${what}${l.left ? ` ${l.left} more to look at: press the button again.` : ""}`;
}
function where(i) {
  const [kind, name] = i.where.split(":");
  if (kind === "skill") return i.diff.some((r) => r[0] === "-") || i.diff.some((r) => r[0] === " ") ? `its skill ${name}` : `a new skill: ${name}`;
  if (kind === "always") return "what it always remembers";
  return kind === "tool" ? `how every bot uses ${name}` : NAMES[kind];
}
const score = (label, n, of) => el("div", { className: "score" }, el("span", { className: "soft", textContent: label }), el("span", { className: "pips", attrs: { "aria-hidden": "true" } }, Array.from({ length: of }, (_, i) => el("i", { className: i < n ? "ok" : "" }))), el("b", { textContent: `${n} of ${of} right` }));
export const diff = (rows) => rows.every((r) => r[0] === "+") ? el("div", { className: "fresh", textContent: rows.map((r) => r.slice(1)).join("\n") })
  : el("pre", { className: "diff" }, rows.map((r) => el("span", { className: r[0] === "+" ? "add" : r[0] === "-" ? "cut" : "", textContent: `${r}\n` })));
const answer = (i, act, words) => api("ideas/" + i.id, "POST", { act }).then(() => toast(words)).catch(said);
const from = (i) => el("a", { className: "soft small", href: `#job/${i.job}`, textContent: "See the job" });
function idea(i) {
  const bot = tools.botOf(i.bot);
  if (i.kind === "bug") return el("article", { className: "card idea-card" }, el("header", {}, face(bot, 44), el("div", {}, el("small", { className: "soft", textContent: "This looks like a fault in KnockBot, so no change of words will fix it" }), el("h3", { textContent: i.title }))),
    el("p", { className: "told-bug", textContent: i.details }),
    el("div", { className: "row" }, button("Copy report", () => navigator.clipboard.writeText(`${i.title}\n\n${i.details}`).then(() => toast("Copied. Personal details KnockBot knows are left out, but read it before you share it."), () => toast("Your browser didn't allow copying.")), "main"), button("Dismiss", () => answer(i, "dismiss", "Dismissed"), "quiet"), from(i)));
  return el("article", { className: "card idea-card" }, el("header", {}, face(bot, 44), el("div", {}, el("small", { className: "soft", textContent: `${bot.name}, from “${i.title}”` }), el("h3", { textContent: `Change ${where(i)}` }))),
    el("p", { textContent: i.why }), diff(i.diff),
    el("div", { className: "scores" }, score("Before", i.before, i.runs), score("With this change", i.after, i.runs)),
    el("p", { className: "soft small", textContent: `Right means: ${i.want} ${i.others ? `${i.others} other ${i.others === 1 ? "case" : "cases"} didn't get clearly worse.` : ""}` }),
    el("div", { className: "row" }, button("Use this change", () => answer(i, "apply", "Saved. It counts from the bot's next step."), "main"), button("No thanks", () => answer(i, "dismiss", "Dismissed"), "quiet"), from(i)));
}
const DONE = { applied: "You used this", dismissed: "You said no", closed: "" };
function draw(d) {
  const open = d.ideas.filter((i) => i.status === "open"), past = d.ideas.filter((i) => i.status !== "open");
  fill($("improvebody"),
    open.length ? [el("h2", { textContent: "For you to decide" }), ...open.map(idea)] : null,
    el("h2", { textContent: "Saved cases" }),
    el("p", { className: "soft", textContent: "Press thumbs down under an answer, or at the end of a workflow's run, and its whole trace is kept here. Improve looks for the cause, and later changes must not make these jobs worse. A case goes when you delete its job." }),
    el("div", { className: "card" }, d.checks.length ? d.checks.map((c) => el("div", { className: "rule" }, el("div", {}, el("b", { textContent: c.want || "This went wrong" }), el("p", { className: "soft" }, `${tools.botOf(c.bot).name}, `, el("a", { href: `#job/${c.job}`, textContent: c.title }), c.tried ? "" : ". Not looked at yet")),
      el("div", { className: "row" }, button(c.want ? "Edit" : "Say what it should have done", async () => { const want = await ask({ title: "What should it have done?", input: c.want, yes: "Save" }); if (want) api("checks/" + c.id, "PATCH", { want }).catch(said); }), button("Remove", () => api("checks/" + c.id, "DELETE").catch(said), "quiet")))) : el("p", { className: "soft none", textContent: "No cases yet." })),
    past.length ? el("details", { className: "earlier", attrs: { "data-key": "past" } }, el("summary", { textContent: `Earlier (${past.length})` }), el("div", { className: "card" }, past.map((i) => el("div", { className: "rule" }, el("div", {}, el("b", { textContent: i.kind === "change" ? `Change ${where(i)}` : i.title }), el("p", { className: "soft", textContent: DONE[i.status] || i.reason }),
      i.diff ? el("details", { attrs: { "data-key": i.id } }, el("summary", { className: "soft small", textContent: "Show the change" }), diff(i.diff)) : null), from(i))))) : null);
}

// Thumbs down, under an answer or at the end of a run. One press saves the trace; words can follow.
const THUMB = "M7 4v10M7 14l4 6.500c1.500 0 2.200-1 2-2.500L12.500 14H18a2 2 0 0 0 2-2.300l-1-6A2 2 0 0 0 17 4H7M7 4H4v10h3";
export function feedback(job, m) {
  const it = m.wrong, thumb = el("button", { className: "thumb", type: "button", title: it ? "Take it back" : "This went wrong. Keep it as a case to improve", attrs: { "aria-pressed": String(Boolean(it)), "aria-label": "This went wrong" },
    onclick: () => { thumb.disabled = true; (it ? api("checks/" + it.id, "DELETE") : api(`jobs/${job}/wrong`, "POST", { message: m.id })).catch((e) => { thumb.disabled = false; said(e); }); } }, icon(THUMB));
  if (!it) return el("div", { className: "feedback" }, thumb);
  const box = el("input", { placeholder: "What should it have done? You can leave this empty", autocomplete: "off", maxLength: 600, attrs: { "aria-label": "What should it have done?" } });
  return el("div", { className: "feedback saved" }, thumb, el("span", {}, "Saved as a case for ", el("a", { href: "#improve", textContent: "Improve" }), it.want ? `. It should have: ${it.want}` : "."),
    it.want ? null : el("form", { onsubmit: (e) => { e.preventDefault(); if (box.value.trim()) api("checks/" + it.id, "PATCH", { want: box.value }).catch(said); } }, box, el("button", { className: "btn", textContent: "Add" })));
}
