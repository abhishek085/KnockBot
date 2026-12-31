// Advanced settings: the texts every bot reads. Nobody has to change these, but nothing is hidden.
import { $, api, el, said, toast } from "./dom.js";
import { face } from "./faces.js";
import { ICONS, ask, button, dirty, editor, icon, picked } from "./pane.js";

const TOOL = { knock_to_tell: "Tell you something", knock_to_ask: "Ask you something", browser_navigate: "Open a page", browser_navigate_back: "Go back", browser_snapshot: "Read the page", browser_find: "Find on the page", browser_wait_for: "Wait", browser_click: "Click", browser_type: "Type", browser_fill_form: "Fill in a form", browser_select_option: "Choose an option", browser_press_key: "Press a key",
  load_page_parts: "Load missing parts", web_search: "Search the web", list_files: "List files", read_file: "Read a file", write_file: "Save a file", make_pdf: "Make a PDF", move_file: "Move a file", delete_file: "Delete a file", remember: "Remember", open_skill: "Open a skill", suggest_change: "Change itself", suggest_bot: "Suggest a bot", hand_off: "Hand work over" };
let what = "", bot = "", shown = "", data = null, state = null;
const nameOf = (n) => TOOL[n.slice(6, -3)] || n.slice(6, -3);

export async function showAdvanced(parts, now) {
  what = parts[0] === "tools" ? `tools/${parts[1]}` : parts[0] || "";
  bot = parts[0] === "reads" ? parts[1] || now.bots[0]?.id : "";
  shown = "";
  picked("advanced", Boolean(what));
  await refreshAdvanced(now);
}
export async function refreshAdvanced(now) {
  state = now;
  const asked = what + bot, view = what || "prompt.md";
  let reads = null;
  try { data = await api("harness"); if (view === "reads") reads = await api(`bots/${bot}/reads`); } catch (e) { return said(e); }
  if (asked !== what + bot) return;
  const link = (to, title, small, edited) => el("a", { className: "item", href: `#advanced/${to}`, attrs: { "aria-current": to.split("/").slice(0, to.startsWith("tools") ? 2 : 1).join("/") === view ? "true" : null } }, el("span", {}, el("b", { textContent: title }), el("small", { textContent: small })), edited ? el("em", { className: "tag", textContent: "Edited" }) : null);
  const scroll = $("advlist").scrollTop;
  $("advlist").replaceChildren(link("prompt.md", "Shared guidance", "Every bot reads this", data.prompt.edited), link("fixed", "Lines that never change", "Part of the safety rules"), link("reads", "All a bot reads", "Everything put together"),
    el("h3", { textContent: "What each tool says" }), ...data.tools.map((t) => link(t.name, nameOf(t.name), t.name.slice(6, -3), t.edited)));
  $("advlist").scrollTop = scroll;
  const key = JSON.stringify([view, bot, data, reads]);
  if (key === shown || (shown && (document.activeElement?.closest?.("#advpane textarea") || dirty("harness:" + view)))) return;
  shown = key;
  draw(view, reads);
}
const head = (title, small, ...more) => el("header", {}, el("a", { className: "btn ghost back", href: "#advanced", attrs: { "aria-label": "Back to Advanced" } }, icon(ICONS.back)), el("div", {}, el("h1", { textContent: title }), el("small", { textContent: small })), el("div", { className: "row" }, more));
function draw(view, reads) {
  const pane = $("advpane");
  if (view === "fixed") return pane.replaceChildren(head("Lines that never change", "Every bot reads these too"), el("p", { className: "soft" }, "They can't be edited, because they explain limits that KnockBot enforces in code. You set those limits under ", el("a", { href: "#rules", textContent: "Rules" }), "."), el("div", { className: "card" }, data.fixed.map((t) => el("div", { className: "rule" }, el("div", { textContent: t })))));
  if (view === "reads") return pane.replaceChildren(head("All a bot reads", "What the model gets at the start of a new job, word for word"),
    el("div", { className: "chips" }, state.bots.map((b) => el("a", { className: "chip", href: `#advanced/reads/${b.id}`, attrs: { "aria-pressed": String(b.id === bot) } }, face(b, 24), b.name))),
    el("div", { className: "plain", textContent: reads.system }), el("h2", { textContent: `Its ${reads.tools.length} tools` }), el("div", { className: "card" }, reads.tools.map((t) => el("div", { className: "rule" }, el("div", {}, el("b", { textContent: t.name }), el("p", { className: "soft", textContent: t.description }))))));
  const one = view === "prompt.md" ? data.prompt : data.tools.find((t) => t.name === view);
  if (!one) return void (location.hash = "advanced");
  let was = one.text;
  const save = (text) => api("harness/" + one.name, "PUT", { text, was }).then(() => { was = text.trim(); });
  const back = one.edited ? button("Back to the original", async () => {
    if (!await ask({ title: "Go back to the original?", about: "Your text stays in the history below.", yes: "Go back" })) return;
    try { await api("harness/" + one.name, "DELETE"); shown = ""; toast("The original is back"); await refreshAdvanced(state); } catch (e) { said(e); }
  }) : null;
  const prompt = one === data.prompt, words = one.text.split(/\s+/).length;
  pane.replaceChildren(prompt ? head("Shared guidance", `How things work here, for every bot. ${words} words`, back) : head(nameOf(one.name), one.name.slice(6, -3), back),
    el("p", { className: "soft", textContent: prompt ? "You never have to change this. Bots read it before every step, together with their own instructions, so short is good. For one bot, use its instructions instead." : "This tells every bot when and how to use the tool. What it may do is decided under Rules, whatever this says." }),
    editor({ key: "harness:" + view, text: one.text, label: prompt ? "Shared guidance" : nameOf(one.name), versions: one.versions, save }));
}
