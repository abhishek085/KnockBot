// The dashboard: what is running, what you have, and what the bots made.
import { $, api, day, daysAgo, el, said, when } from "./dom.js";
import { face } from "./faces.js";
import { size } from "./pane.js";

const plural = (n, one, many = one + "s") => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const compact = (n) => n < 10000 ? n.toLocaleString() : new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n);
function span(seconds) {
  const m = Math.floor(seconds / 60), h = Math.floor(m / 60);
  return m < 1 ? "under a minute" : m < 60 ? `${m} min` : h < 48 ? `${h} h ${m % 60} min` : `${Math.floor(h / 24)} days`;
}
const wait = (ms) => ms < 950 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;

function stats(d, state) {
  const running = d.active.filter((j) => j.mood === "work").length, waiting = d.active.filter((j) => j.mood === "queue").length;
  const knocking = d.active.filter((j) => j.mood === "knock").length;
  const cell = (value, label, about, href, mark) => el(href ? "a" : "div", { className: `stat ${mark || ""}`, ...(href ? { href } : {}) }, el("span", { textContent: label }), el("b", { textContent: value.toLocaleString() }), el("small", { textContent: about }));
  return [
    cell(running, "Running now", waiting ? `${waiting} in line, ${d.at_once} at once` : `up to ${d.at_once} at once`, "#new"),
    cell(knocking, "Knocking", knocking ? "waiting for your answer" : "nobody is waiting for you", knocking ? `#job/${d.active.find((j) => j.mood === "knock").id}` : null, knocking ? "gold" : ""),
    cell(d.bots.length, "Bots", plural(d.job_count, "job") + " so far", "#bots"),
    cell(d.skills, "Skills", d.skills ? "in your bots" : "teach a bot one", "#bots"),
    cell(state.sites.length, "Allowed sites", state.sites.length ? "see them under Rules" : "bots ask before each one", "#rules"),
    cell(d.file_count, "Files", d.file_count ? `${size(d.file_bytes)}, ${d.made} by bots` : "none yet", "#files"),
  ];
}

const DOING = { work: "Working", queue: "Waiting for its turn", stuck: "Paused" };
function active(d, { botOf, stepWords, stop }) {
  if (!d.active.length) return [el("p", { className: "soft none" }, "Nothing is running. ", el("a", { href: "#new", textContent: "Start a job" }))];
  return d.active.map((j) => {
    const [verb, about] = j.step && !j.step.tool.startsWith("knock_") ? stepWords(j.step) : ["", ""];
    return el("div", { className: "live" }, face(botOf(j.bot), 38, j.mood === "stuck" ? "sleep" : j.mood),
      el("a", { href: `#job/${j.id}` }, el("b", { textContent: j.title }), el("small", { textContent: j.mood === "knock" ? j.knock : j.mood === "work" && verb ? `${verb} ${about}` : DOING[j.mood] })),
      el("time", { textContent: span(d.system.now - j.since), title: "Since you last said something in this job" }),
      j.mood === "knock" ? el("a", { className: "btn gold", href: `#job/${j.id}`, textContent: "Answer" }) : j.mood === "stuck" ? el("a", { className: "btn", href: `#job/${j.id}`, textContent: "Open" })
        : el("button", { className: "btn", type: "button", textContent: "Stop", attrs: { "aria-label": `Stop ${j.title}` }, onclick: () => stop(j.id) }));
  });
}

function tip(node, head, line) {
  const show = () => {
    const r = node.getBoundingClientRect();
    $("tip").replaceChildren(el("b", { textContent: line }), el("span", { textContent: head }));
    $("tip").hidden = false;
    const w = $("tip").offsetWidth, h = $("tip").offsetHeight;
    $("tip").style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + "px";
    $("tip").style.top = Math.max(8, r.top - h - 6) + "px";
  };
  node.addEventListener("pointerenter", show);
  node.addEventListener("pointerleave", () => ($("tip").hidden = true));
  return node;
}

function chart(d) {
  const counts = Array(14).fill(0);
  d.started.forEach((t) => { const ago = daysAgo(t); if (ago < 14) counts[13 - ago] += 1; });
  const total = counts.reduce((a, b) => a + b, 0), max = Math.max(...counts);
  if (!total) return [el("p", { className: "soft none", textContent: "No jobs in the last two weeks." })];
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => max / s <= 4) || Math.ceil(max / 4), top = Math.ceil(max / step) * step;
  const date = (i, how = { month: "short", day: "numeric" }) => { const x = new Date(day(Date.now() / 1000)); x.setDate(x.getDate() - (13 - i)); return x.toLocaleDateString([], how); };
  const lines = Array.from({ length: top / step + 1 }, (_, i) => { const n = el("i", {}, el("span", { textContent: (i * step).toLocaleString() })); n.style.bottom = `${(i * step / top) * 100}%`; return n; });
  const columns = counts.map((n, i) => {
    const bar = el("i"); bar.style.height = `${(n / top) * 100}%`;
    return tip(el("div", { className: "col" }, bar), date(i, { weekday: "long", month: "short", day: "numeric" }), plural(n, "job"));
  });
  return [el("div", { className: "chart", attrs: { role: "img", "aria-label": `${plural(total, "job")} started in the last 14 days, at most ${max} in one day` } }, el("div", { className: "grid" }, lines), el("div", { className: "cols" }, columns)),
    el("div", { className: "dates" }, el("span", { textContent: date(0) }), el("span", { textContent: "Today" })),
    el("details", {}, el("summary", { textContent: "Show the numbers" }), el("table", {}, el("tbody", {}, counts.map((n, i) => n ? el("tr", {}, el("td", { textContent: date(i, { weekday: "short", month: "short", day: "numeric" }) }), el("td", { className: "num", textContent: plural(n, "job") })) : null)))),
    el("p", { className: "soft small", textContent: "Jobs you deleted aren't counted." })];
}

function types(d) {
  const most = Math.max(...d.types.map((t) => t.size), 1);
  return d.types.map((t) => {
    const fill = el("i"); fill.style.width = `${Math.max(t.size ? 1 : 0, (t.size / most) * 100)}%`;
    return tip(el("div", { className: "type" }, el("span", { textContent: t.type }), el("div", { className: "track" }, fill), el("span", { className: "num", textContent: size(t.size) })), t.type, `${plural(t.count, "file")}, ${size(t.size)}`);
  });
}

let all = false;
function files(d, tools) {
  const shown = all ? d.files : d.files.slice(0, 8);
  const redraw = () => { all = !all; drawFiles(d, tools); };
  return [el("table", {}, el("thead", {}, el("tr", {}, ["File", "Type", "Made by", "Changed", "Size"].map((h, i) => el("th", { textContent: h, className: i === 4 ? "num" : "", attrs: { scope: "col" } })))),
    el("tbody", {}, shown.map((f) => {
      const bot = f.bot && tools.botOf(f.bot), cut = f.path.lastIndexOf("/") + 1;
      return el("tr", {}, el("td", { className: "file" }, el("a", { href: "#files/" + f.path.split("/").map(encodeURIComponent).join("/"), textContent: f.path.slice(cut) }), cut ? el("small", { textContent: f.path.slice(0, cut) }) : null),
        el("td", { textContent: f.type }), el("td", {}, bot ? el("span", { className: "by" }, face(bot, 24), f.job ? el("a", { href: `#job/${f.job}`, textContent: bot.name, title: `From the job ${f.title}` }) : bot.name) : el("span", { className: "soft", textContent: "Not recorded", title: "You added it, or it's from a deleted job" })),
        el("td", { textContent: when(f.at) }), el("td", { className: "num", textContent: size(f.size) }));
    }))),
  d.files.length > 8 ? el("button", { className: "btn quiet", type: "button", textContent: all ? "Show fewer" : `Show all ${d.files.length}`, onclick: redraw }) : null,
  d.file_count > d.files.length ? el("p", { className: "soft small", textContent: `The newest ${d.files.length} of ${d.file_count.toLocaleString()}.` }) : null].filter(Boolean);
}
function drawFiles(d, tools) {
  $("dashfiles").replaceChildren(...(d.files.length ? [el("div", { className: "types" }, types(d)), el("div", { className: "scroll" }, files(d, tools))]
    : [el("p", { className: "soft none", textContent: "No files yet. Ask a bot to save something in your shared folder." })]));
}

const MOOD = { knock: "Knocking", work: "Working", queue: "In line", stuck: "Paused", idle: "Free" };
function bots(d, { botOf }) {
  return [el("table", {}, el("thead", {}, el("tr", {}, ["Bot", "Now", "Jobs", "Skills", "Files", "Last active"].map((h, i) => el("th", { textContent: h, className: i > 1 && i < 5 ? "num" : "", attrs: { scope: "col" } })))),
    el("tbody", {}, d.bots.map((b) => {
      const bot = botOf(b.id);
      return el("tr", {}, el("td", {}, el("span", { className: "by" }, face(bot, 32, b.mood === "stuck" ? "sleep" : b.mood), el("span", {}, el("a", { href: `#bots/${bot.id}`, textContent: bot.name }), bot.role ? el("small", { textContent: bot.role }) : null))),
        el("td", { textContent: MOOD[b.mood] }), ...[b.jobs, b.skills, b.files].map((n) => el("td", { className: "num", textContent: n.toLocaleString() })), el("td", { textContent: b.last ? when(b.last) : "Not yet" }));
    })))];
}

let older = [], heard = "";
async function activity(tools) {
  let news;
  try { news = (await api("activity")).activity; } catch (e) { return said(e); }
  if (heard !== String(news[0]?.id)) { heard = String(news[0]?.id); if (older.length && older[0].id < news.at(-1)?.id - 1) older = []; }
  const all_ = [...news, ...older.filter((o) => o.id < (news.at(-1)?.id ?? 0))];
  const box = $("dashactivity"), top = box.scrollTop;
  box.replaceChildren(...(all_.length ? all_.map((a) => el("div", { className: "did" }, face(tools.botOf(a.bot), 28), el("div", {}, el("b", { textContent: a.title }), el("small", {}, a.how + (a.in ? ", in " : ""), a.job ? el("a", { href: `#job/${a.job}`, textContent: a.in }) : null)), el("time", { textContent: when(a.at) })))
    : [el("p", { className: "soft none", textContent: "Nothing yet. Every step a bot takes shows up here, with the rule or the yes that allowed it." })]),
    ...(news.length === 50 || older.length ? [el("button", { type: "button", className: "btn quiet", textContent: "Show more", onclick: async () => { try { older.push(...(await api("activity?before=" + all_.at(-1).id)).activity); activity(tools); } catch (e) { said(e); } } })] : []));
  box.scrollTop = top;
}

const facts = (rows) => rows.filter(Boolean).map(([k, v, bad]) => el("div", {}, el("dt", { textContent: k }), el("dd", { textContent: v, className: bad ? "says" : "" })));

export function drawDashboard(d, state, tools) {
  $("tip").hidden = true;
  const open = $("dashchart").querySelector("details[open]"), held = document.activeElement?.closest?.("#dashboard") && document.activeElement;
  const spot = held && [held.tagName, held.getAttribute("href"), held.getAttribute("aria-label"), held.textContent].join();
  $("stats").replaceChildren(...stats(d, state));
  $("live").replaceChildren(...active(d, tools));
  $("dashchart").replaceChildren(...chart(d));
  if (open) $("dashchart").querySelector("details")?.setAttribute("open", "");
  drawFiles(d, tools);
  activity(tools);
  $("dashbots").replaceChildren(...bots(d, tools));
  const m = d.model, k = d.knocks, s = d.system;
  $("dashmodel").replaceChildren(...facts([["Model", state.brain.model || "None chosen"], ["Replies", (m.calls - m.failed).toLocaleString()], m.failed ? ["Failed", m.failed.toLocaleString(), true] : null,
    ["Typical wait", m.ms === null ? "No replies yet" : wait(m.ms)], ["Tokens read", m.tokens_in === null ? "Not reported" : compact(m.tokens_in)], ["Tokens written", m.tokens_out === null ? "Not reported" : compact(m.tokens_out)], m.cost ? ["Cost, about", `$${m.cost.toFixed(2)}`] : null,
    m.last ? ["Last reply", m.last.ok ? when(m.last.at) : `Failed, ${when(m.last.at)}`, !m.last.ok] : null]));
  $("dashknocks").replaceChildren(...facts([["Open now", k.open], ["You said yes", k.yes], ["You said no", k.no], ["Questions answered", k.answered], ["Just so you know", k.told], ["Details you listed", state.mine.length], ["Sites with your details", state.given.length]]));
  $("dashsystem").replaceChildren(...facts([["Bots' browser", s.browser ? "Ready" : "Not answering", !s.browser], ["Web search", s.search ? "Ready" : "Not answering", !s.search], ["Pages open", s.open_browsers], ["Running for", span(s.now - s.up_since)], ["KnockBot's own data", size(s.stored)]]));
  if (spot && !held.isConnected) [...$("dashboard").querySelectorAll("a, button, summary")].find((n) => [n.tagName, n.getAttribute("href"), n.getAttribute("aria-label"), n.textContent].join() === spot)?.focus({ preventScroll: true });
}
