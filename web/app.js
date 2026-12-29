const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const { attrs, ...rest } = props;
  const node = Object.assign(document.createElement(tag), rest);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== false) node.setAttribute(k, v);
  node.append(...kids.filter((k) => k !== null && k !== undefined && k !== false));
  return node;
};
async function api(path, method = "GET", body) {
  const r = await fetch("/api/" + path, { method, headers: { "Content-Type": "application/json", "X-KnockBot": "1" }, body: body && JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "That didn't work.");
  return data;
}

// The bots' faces. The eyes show what a bot is doing.
const BODY = {
  arch: "M12 34a20 20 0 0 1 40 0V58a4 4 0 0 1-4 4H16a4 4 0 0 1-4-4Z",
  square: "M6 32a8 8 0 0 1 8-8H50a8 8 0 0 1 8 8V54a8 8 0 0 1-8 8H14a8 8 0 0 1-8-8Z",
  gable: "M12 24L30 5.500a2.800 2.800 0 0 1 4 0L52 24L57 58a3.500 3.500 0 0 1-3.500 4H10.500a3.500 3.500 0 0 1-3.500-4Z",
  twin: "M10 24H54V40a22 22 0 0 1-44 0Z",
};
const HAT = [
  ["path", { d: "M19.5 8.500C25 2 27-6 30-13.500Q36-18 43-12Q37.500-12.500 38.500-8C39.500-2 41.500 4 44.500 8.500Z", fill: "#18181b" }],
  ["ellipse", { cx: 32, cy: 8.5, rx: 20, ry: 3.6, fill: "#18181b" }],
  ["path", { d: "M22.6 4.200Q32 7 42.200 4.200L43.600 7.400Q32 10.600 20.500 7.400Z", fill: "#ffc42e" }],
  ["path", { d: "M33.5-9L34.900-5.900L38.200-5.500L35.800-3.200L36.400 .1L33.500-1.500L30.600 .1L31.200-3.200L28.800-5.500L32.100-5.900Z", fill: "#ffc42e" }],
];
function face(bot, size) {
  const svg = (tag, attrs, ...kids) => {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    n.append(...kids);
    return n;
  };
  const dx = { work: 3, knock: 0 }[bot.mood] ?? 1, y = { work: 21, knock: 17 }[bot.mood] ?? 19;
  const eyes = [21.5, 42.5].flatMap((x) => [
    svg("circle", { cx: x, cy: 20, r: 11.5, fill: bot.color }), svg("circle", { cx: x, cy: 19, r: 9, fill: "#fff" }),
    svg("circle", { cx: x + dx, cy: y, r: 5, fill: "#0d0a26" }), svg("circle", { cx: x + dx + 1.9, cy: y - 2, r: 1.7, fill: "#fff" })]);
  const waves = bot.mood === "knock" ? ["M56 42q3.400 5 0 10", "M8 42q-3.400 5 0 10"].map((d) =>
    svg("path", { d, fill: "none", stroke: "#ffc42e", "stroke-width": 2.8, "stroke-linecap": "round" })) : [];
  return svg("svg", { viewBox: "0 0 64 64", width: size, height: size, class: "face", "aria-hidden": "true" },
    svg("g", { transform: "translate(6.4 13.6) scale(.8)" }, svg("path", { d: BODY[bot.shape] || BODY.arch, fill: bot.color }),
      ...eyes, ...waves, ...HAT.map(([t, a]) => svg(t, a))));
}

let state = null, current = null, page = null, provider = "claude";
const seen = new Set();
const MOOD = { idle: "Ready", work: "Working", knock: "Knocking" };
const STEP = {
  browser_navigate: "Opened", browser_navigate_back: "Went back", browser_snapshot: "Read the page", browser_find: "Looked for",
  browser_wait_for: "Waited", browser_click: "Clicked", browser_type: "Typed", browser_fill_form: "Filled in a form",
  browser_select_option: "Chose an option", browser_press_key: "Pressed a key", list_files: "Looked in the shared folder",
  read_file: "Read", write_file: "Saved",
};
const said = (e) => alert(e.message);

function show(name) {
  page = name;
  for (const p of ["chat", "rules", "brain"]) $(p).hidden = p !== name;
  document.querySelectorAll(".rail button").forEach((b) => b.toggleAttribute("aria-current", b.dataset.page === name));
}

// One knock: may I (approve), a question (ask), or just so you know (tell)
function knockCard(k, live) {
  const answer = (body) => api("knocks/" + k.id, "POST", body).catch(said);
  if (k.status !== "open") {
    const a = k.answer || {};
    const word = { yes: "You said yes", no: "You said no", stopped: "You stopped this", seen: "Knocked to tell you", text: "You answered" }[a.answer] || "";
    return el("div", { className: "knockcard done" }, el("b", { textContent: k.title }),
      k.kind === "tell" && k.detail ? el("p", { textContent: k.detail }) : null, el("span", { className: "soft", textContent: a.note ? `${word}: ${a.note}` : word }));
  }
  const heading = k.kind === "approve" ? "Knock knock. May I do this?" : k.kind === "ask" ? "Knock knock. A question:" : "Knock knock. Just so you know:";
  const card = el("section", { className: "knockcard", attrs: { "aria-label": heading } }, el("b", { textContent: heading }), el("p", { textContent: k.title }));
  if (k.detail) card.append(el("p", { className: "soft", textContent: k.detail }));
  if (k.kind === "approve") {
    const picture = live?.picture && el("img", { src: `/api/knocks/${k.id}.jpg`, alt: "The page as it looked when the bot knocked", onload: () => ($("thread").scrollTop = $("thread").scrollHeight) });
    const note = el("input", { placeholder: "If not, what should it do instead?", attrs: { "aria-label": "Note for the bot", "data-keep": k.id } });
    card.append(note, el("div", { className: "row" },
      el("button", { className: "main", textContent: "Yes, go ahead", onclick: () => answer({ answer: "yes" }) }),
      el("button", { textContent: "No", onclick: () => answer({ answer: "no", note: note.value }) }),
      live?.site ? el("button", { textContent: `Yes, and stop asking on ${live.site}`, onclick: () => answer({ answer: "always" }) }) : null));
    if (picture) card.querySelector("p").after(picture);
  } else if (k.kind === "ask") {
    const box = el("input", { attrs: { "aria-label": "Your answer", "data-keep": k.id } });
    if (live?.choices?.length) card.append(el("div", { className: "row" }, ...live.choices.map((c) => el("button", { textContent: c, onclick: () => answer({ answer: "text", note: c }) }))));
    card.append(el("form", { className: "row", onsubmit: (e) => { e.preventDefault(); if (box.value.trim()) answer({ answer: "text", note: box.value }); } }, box, el("button", { className: "main", textContent: "Answer" })));
  } else card.append(el("div", { className: "row" }, el("button", { className: "main", textContent: "Got it", onclick: () => answer({ answer: "seen" }) })));
  return card;
}

let drawn = "";
function drawThread(bot, messages) {
  const live = Object.fromEntries(state.knocks.map((k) => [k.id, k]));
  const now = JSON.stringify([bot, messages, live]);
  if (now === drawn) return;
  drawn = now;
  const box = $("thread"), typed = {}, focus = document.activeElement?.dataset?.keep;
  box.querySelectorAll("[data-keep]").forEach((i) => (typed[i.dataset.keep] = i.value));
  const nodes = messages.map((m, i) => {
    if (m.role === "user") return el("div", { className: "you", textContent: m.text });
    if (m.role === "notice") return el("div", { className: "note" }, m.text + " ", m.retry && i === messages.length - 1 ? el("button", { className: "plain", textContent: "Carry on", onclick: () => api(`bots/${bot.id}/retry`, "POST").catch(said) }) : null);
    const more = messages[i - 1]?.role === "assistant";
    return el("div", { className: more ? "said more" : "said" }, more ? null : face({ ...bot, mood: "idle" }, 44), el("div", {}, more ? null : el("b", { textContent: bot.name }),
      m.text ? el("div", { className: "words", textContent: m.text }) : null,
      ...m.steps.map((s) => s.knock ? knockCard(s.knock, live[s.knock.id]) : el("div", { className: "step", textContent: `${STEP[s.tool] || "Next step"} ${s.about}`.trim() }))));
  });
  if (!messages.length) nodes.push(el("div", { className: "note" }, state.brain.model ? "Give it a job. It knocks when it needs you." : "First, choose a brain for your bots. ",
    state.brain.model ? null : el("button", { className: "main", textContent: "Choose a brain", onclick: () => show("brain") })));
  if (bot.mood === "work") nodes.push(el("div", { className: "note", textContent: `${bot.name} is working…` }));
  box.replaceChildren(...nodes);
  box.querySelectorAll("[data-keep]").forEach((i) => { i.value = typed[i.dataset.keep] || ""; if (i.dataset.keep === focus) i.focus(); });
  box.scrollTop = box.scrollHeight;
}

function drawBrain() {
  const b = state.brain;
  $("presets").replaceChildren(...Object.entries(b.presets).map(([id, p]) => el("button", { type: "button", textContent: p.label, attrs: { "aria-pressed": String(id === provider) }, onclick: () => pick(id) })));
}
function pick(id) {
  const b = state.brain, p = b.presets[id], same = b.provider === id;
  provider = id;
  $("model").value = same ? b.model : p.model;
  $("model").placeholder = id === "local" ? "The name your model server uses" : "Model name";
  $("url").value = same ? b.url : p.url;
  $("urlrow").hidden = id !== "local";
  $("key").value = "";
  $("key").placeholder = same && b.has_key ? "Saved. Leave empty to keep it" : id === "local" ? "Only if your server needs one" : "";
  $("brainsays").textContent = "";
  drawBrain();
}
$("brainform").onsubmit = async (e) => {
  e.preventDefault();
  $("brainsays").textContent = "Saying hello to it…";
  try {
    await api("brain", "PUT", { provider, model: $("model").value, url: $("url").value, key: $("key").value });
    state = await api("state");
    pick(provider);
    $("brainsays").textContent = "It works. You can start chatting.";
  } catch (err) { $("brainsays").textContent = err.message; }
};

function drawRules() {
  $("rulelist").replaceChildren(...state.rules.map((r) => el("div", { className: "rule" },
    el("div", {}, el("b", { textContent: r.title }), el("p", { className: "soft", textContent: r.about })),
    el("div", { className: "levels", attrs: { role: "group", "aria-label": r.title } }, ...["allow", "knock", "block"].map((l) =>
      el("button", { textContent: l[0].toUpperCase() + l.slice(1), className: l === r.level ? l : "", disabled: l === "allow" && r.no_allow, attrs: { "aria-pressed": String(l === r.level) }, onclick: () => api("rules", "PUT", { [r.key]: l }).catch(said) }))))));
  $("grants").replaceChildren(...(state.grants.length ? [el("h2", { textContent: "Sites where bots press buttons without knocking" }), el("p", { className: "soft", textContent: "They still knock before anything that looks like buying, sending or deleting." }),
    el("div", { className: "card white" }, ...state.grants.map((g) => el("div", { className: "rule" }, el("b", { textContent: g }), el("button", { className: "plain", textContent: "Ask me again", onclick: () => api("grants/" + encodeURIComponent(g), "DELETE").catch(said) }))))] : []));
}

// Knocks reach you outside this tab too: two soft thuds and a notification.
let audio = null;
const alertsOn = () => localStorage.getItem("alerts") === "on";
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
$("alerts").onclick = async () => {
  if (alertsOn()) localStorage.setItem("alerts", "off");
  else {
    localStorage.setItem("alerts", "on");
    knockSound();
    if ("Notification" in window) await Notification.requestPermission();
  }
  drawAlerts();
};
const drawAlerts = () => ($("alerts").textContent = alertsOn() ? "Knock sound: on" : "Turn on knock sound");
function announce(first) {
  const fresh = state.knocks.filter((k) => !seen.has(k.id));
  fresh.forEach((k) => seen.add(k.id));
  if (first || !fresh.length || !alertsOn()) return;
  knockSound().catch(() => {});
  if (!document.hasFocus() && "Notification" in window && Notification.permission === "granted") {
    const name = state.bots.find((b) => b.id === fresh[0].bot)?.name || "KnockBot";
    const n = new Notification(`${name} is knocking`, { body: fresh[0].title, icon: "/icon.svg" });
    n.onclick = () => { window.focus(); current = fresh[0].bot; show("chat"); refresh(); };
  }
}

let busy = false, again = false;
async function refresh() {
  if (busy) { again = true; return; }
  busy = true;
  try {
    const first = !state;
    state = await api("state");
    current ||= state.bots[0]?.id;
    const bot = state.bots.find((b) => b.id === current);
    if (first) { provider = state.brain.provider || "claude"; pick(provider); drawAlerts(); show("chat"); }
    const messages = await api(`bots/${bot.id}/messages`);
    $("bots").replaceChildren(...state.bots.map((b) => el("button", { className: "bot", attrs: { "aria-current": b.id === current }, onclick: () => { current = b.id; refresh(); } }, face(b, 48),
      el("span", {}, el("b", {}, b.name, el("small", { className: b.mood, textContent: MOOD[b.mood] })), el("small", { textContent: b.role })))));
    $("who").textContent = bot.name;
    $("stop").hidden = bot.mood === "idle";
    $("text").disabled = bot.mood !== "idle";
    $("text").placeholder = { idle: `Ask ${bot.name} for anything`, work: `${bot.name} is working`, knock: "Answer the knock first" }[bot.mood];
    drawThread(bot, messages);
    const b = state.browser;
    $("watching").textContent = b.picture ? `${bot.name}'s browser` : "Browser";
    $("address").textContent = b.url.replace(/^https?:\/\//, "");
    $("picture").hidden = !b.picture; $("nopage").hidden = b.picture;
    if (b.picture) $("picture").src = "/api/browser.jpg?" + Date.now();
    drawRules();
    const waiting = state.knocks.length;
    document.title = waiting ? `(${waiting}) Knock knock · KnockBot` : "KnockBot";
    announce(first);
  } catch (e) { $("who").textContent = "KnockBot isn't answering"; }
  busy = false;
  if (again) { again = false; refresh(); }
}
$("say").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("text").value;
  if (!text.trim()) return;
  $("text").value = "";
  try { await api(`bots/${current}/messages`, "POST", { text }); } catch (err) { $("text").value = text; said(err); }
};
$("stop").onclick = () => api(`bots/${current}/stop`, "POST").catch(said);
$("clear").onclick = () => confirm("Start over? This deletes the chat and its knocks.") && api(`bots/${current}/clear`, "POST").catch(said);
document.querySelectorAll(".rail button").forEach((b) => (b.onclick = () => show(b.dataset.page)));
const events = new EventSource("/api/events");
events.onmessage = refresh;
