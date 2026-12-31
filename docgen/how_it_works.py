"""Builds docs/how-it-works.html: what KnockBot does and how its parts work together."""
import re

from engine import gate
from engine.tools import TOOLS

from .shell import DOCS, LEGEND, arrow, box, constant, esc, page, routes, source, svg, table, text

OUT = DOCS / "how-it-works.html"
DEPENDS = {"browser_click": "Depends on the button or link", "browser_type": "Fill in forms; pressing Enter needs more",
           "browser_press_key": "Depends on the key", "knock_to_tell": "None: it only reaches you", "knock_to_ask": "None: it only reaches you",
           "remember": "None: you see it in the chat and under Bots", "open_skill": "None: it reads its own file", "hand_off": "The other bot's own rules"}
ABOUT = {"state": "Everything the UI shows, except the chats", "new_job": "Start a job", "one_job": "One job: its chat and browser", "rename": "Rename a job",
         "delete": "Delete a job", "say": "Say something in a job", "seen": "Mark a job's news as seen", "stop": "Stop a job", "retry": "Carry on after a pause",
         "models": "List a server's models", "answer": "Answer a knock", "rules": "Change the house rules",
         "add_site": "Allow a site", "remove_site": "Remove a site", "revoke": "Ask again on a site", "brain": "Test and save the model", "picture": "The latest picture of a job's browser",
         "dashboard": "Everything the dashboard adds up", "tree": "The shared folder: files, folders, who made what", "view": "One file, to look at or edit", "save_file": "Save a text file", "delete_file": "Delete a file or folder", "upload": "Add a file", "new_folder": "Make a folder",
         "move": "Rename or move", "access": "What bots may do with a file or folder", "download": "Save a copy outside KnockBot", "file_picture": "A picture from the folder", "pdf_page": "One page of a PDF, as a picture",
         "version": "An old version", "restore": "Bring an old version back", "deleted": "What was deleted in the last 30 days",
         "one_bot": "A bot: instructions, skills, memory, rules", "new_bot": "Make a bot", "change_bot": "Change a bot, or switch it on or off", "delete_bot": "Remove a bot", "save_own": "Save a bot's instructions or a skill", "delete_skill": "Delete a skill",
         "memory": "Add, forget or keep a memory", "export": "A bot as a zip, without memory or keys", "import_bot": "Bring in a shared bot, switched off", "all_workflows": "Workflows, their next time and runs", "save_workflow": "Make or change a workflow", "delete_workflow": "Delete a workflow",
         "run_workflow": "Start a workflow now", "as_plan": "A finished job as a workflow's draft", "stop_everything": "Stop all work and pause schedules", "go_again": "Start schedules again", "activity": "What bots did, and what allowed it",
         "remove_brain": "Remove an extra model", "change_settings": "Your time zone and the daily limit",
         "improve": "Suggestions, checks and how far Improve is", "start_improving": "Look for improvements now", "stop_improving": "Stop looking", "answer_idea": "Use or dismiss a suggestion", "mark_wrong": "Thumbs down: keep the trace as a case", "change_check": "Say what it should have done", "delete_check": "Take a thumbs down back",
         "shared_guidance": "The texts every bot reads", "save_guidance": "Change one of them", "original_guidance": "Back to the original", "what_a_bot_reads": "All a bot reads, put together",
         "add_mine": "Add to My details", "remove_mine": "Remove from My details", "take_back": "Ask again before a site gets details",
         "knock_picture": "The page as it was at the knock", "events": "Tells the UI when something changed"}


def diagram():
    steps, at_once = constant("engine/agent.py", "MAX_STEPS"), constant("engine/agent.py", "AT_ONCE")
    return svg(1000, 500, "You give a job in the UI. The runner asks the model for the next step. Each tool call goes through the house rules, "
               "which allow it, block it, or knock and wait for you. Allowed calls use the browser or the shared folder. Results go to memory and the loop repeats.",
               box(20, 30, 210, 100, "You, in the UI", ["Give a job", "Answer knocks", "Set the house rules"], "out"),
               box(320, 30, 300, 100, "Runner (agent.py)", ["Asks for the next step, runs it, repeats", f"Pauses after {steps} steps", f"{at_once} jobs at a time, each with its own browser"], "bot"),
               box(730, 30, 250, 100, "Model (brain.py)", ["Local, Claude or OpenAI", "Replies with text or tool calls"], "bot"),
               box(320, 200, 300, 100, "House rules (gate.py)", ["Plain code sorts every tool call:", "allow, knock or block", "Reads the button's real label"], "knock"),
               box(20, 200, 210, 100, "Knock", ["Shows the page's picture", "Waits as long as you take", "A yes counts once"], "knock"),
               box(320, 370, 300, 100, "Tools", ["browser.py: the headless browser", "tools.py: files, skills, teamwork"]),
               box(730, 370, 250, 100, "Web and shared folder", ["Only sites you allowed", "One folder, in the container"], "out"),
               box(730, 200, 250, 100, "Memory (store.py)", ["Jobs, chats, knocks, rules, sites", "Survives a restart"]),
               arrow("M230 80H316"), text(273, 70, "job", anchor="middle"),
               arrow("M620 65H726"), text(673, 56, "chat so far", anchor="middle"), arrow("M730 100H624"), text(673, 118, "next step", anchor="middle"),
               arrow("M470 130V196"), text(480, 168, "tool call"), arrow("M320 250H234"), text(275, 240, "ask", anchor="middle"),
               arrow("M125 200V134"), text(135, 170, "knock"), arrow("M470 300V366"), text(480, 338, "allowed, or you said yes"),
               arrow("M620 420H726"), arrow("M620 110C690 150 670 230 726 245"), text(690, 178, "saves every step"))


def render():
    rules = [(v[1], v[2], v[0].capitalize(), "Knock or Block" if k in gate.NO_ALLOW else "Allow, Knock or Block") for k, v in gate.RULES.items()]
    tools = [("`" + t["name"], t["description"], DEPENDS.get(t["name"]) or gate.RULES[gate.classify(t["name"], {}).category][1]) for t in TOOLS]
    api = [(m, "`" + p, ABOUT[name]) for m, p, name in routes()]
    run = re.search(r"## Quick start.*?```sh\n(.*?)```", source("README.md"), re.S)[1]
    return page("How KnockBot works", "A bot does your job in a headless browser and knocks when it needs you. This page shows how the parts fit together.", [
        ("run", "Run it", f"<pre>{esc(run)}</pre><p>Open <code>http://localhost:8000</code>, choose a model under Brain, then give the bot a job.</p>"),
        ("parts", "How the parts work together", diagram() + LEGEND),
        ("jobs", "Jobs and the home folder", "<p>Everything a bot does is a job, with its own chat, knocks and browser. A job that waits for you doesn't hold up the others.</p>"
         "<p>The <code>home/</code> folder in the container holds bots, their skills and memory, and workflows as plain files. KnockBot fills it the first time and never overwrites it. An edited file counts from the bot's next step on.</p>"),
        ("files", "Files", "<p>Bots and you share one folder. It is a Docker volume inside the container, and no folder of your computer is mounted. You look at files, edit and add them in the app. "
         "Per file or folder you choose whether bots may edit it, only read it, or not see it. A replaced or deleted file keeps its old version for 30 days. PDF pages are shown as pictures, so nothing inside a file runs.</p>"),
        ("better", "Skills and memory", "<p>Before every step a bot reads its instructions, everything under <i>Always true</i>, the soft memories that share words with the job, and the title of each skill. It opens a skill when it fits. "
         "Bots may add soft memories and save better skills, three of each per job; you can undo both. After a job used the web, a skill change knocks first, because a page may have planted it. Changing instructions or lasting memory always knocks and shows the exact lines.</p>"
         "<p>The guidance every bot shares and what each tool says about itself are plain text too: <code>harness/</code> in the code, your edits in <code>home/harness/</code>. You see and change them under Advanced. The safety lines are shown there but can't be edited.</p>"),
        ("improve", "Improve", "<p>When you press Improve, KnockBot looks at jobs that went wrong: answers and workflow runs with your thumbs down, a no with a note, work you sent back, runs out of steps. The model suggests one small change to a text, never to code or the house rules. "
         f"Then the bot does the job again in {constant('engine/trial.py', 'RUNS')} practice runs without the change and {constant('engine/trial.py', 'RUNS')} with it. Practice runs only use the recorded pages and files, so nothing real happens. "
         f"You see the change only if at least {constant('engine/improve.py', 'GAIN')} more runs went right and other cases didn't get clearly worse. Nothing changes until you say yes, and only if the text is still the one that was tested. A fault in KnockBot itself becomes a report you can copy.</p>"),
        ("team", "Teamwork and workflows", "<p>A bot can hand part of a job to another with <code>hand_off</code>. That makes a job inside the job: it shows in the chat, follows the other bot's own rules, and its knocks appear in the job you started. Three deep and 20 per job, then it ends.</p>"
         "<p>A workflow is a job whose next step comes from a file instead of a model (<code>engine/workflows.py</code>). It hands over each step the same way, and waits at <i>Ask me first</i>. What you approve is word for word what the next step gets. The clock runs a missed time once, and never while the last run is still going.</p>"),
        ("knocks", "Knocks", table(["Knock", "When", "Does the bot wait?"], [
            ("May I?", "The house rules say an action needs your yes", "Yes"), ("A question", "The bot needs something only you know", "Yes"),
            ("Your turn", "A workflow reached a step where you asked to check", "Yes"), ("Just so you know", "The job is done, or something came up", "No")])
         + "<p>If the page changes between the knock and your yes, the yes is void and the bot has to ask again. That includes a restart, because the browser's page is lost.</p>"),
        ("rules", "House rules", table(["Rule", "Covers", "At first", "You can choose"], rules)),
        ("details", "Your personal details", "<p>Before a step sends text to a website, <code>engine/details.py</code> looks through it: what is typed, chosen or put in a form, and every web address a bot opens. "
         "It knows emails, phone and card numbers, bank accounts, keys and passwords, whatever a field says is a name or address, and everything under My details, even when it is spaced differently or encoded. A find makes the bot knock and shows you the detail masked.</p>"
         "<p>You can allow a kind of detail on one site for good, but never passwords, card numbers, bank details or social security numbers. "
         "It can't catch a name or address that isn't on your list in a field that doesn't say what it is, or a detail that was reworded or cut up. Pages a bot reads and what it sends to your model aren't masked.</p>"),
        ("tools", "What a bot can do", table(["Tool", "What the model is told", "House rule"], tools)
         + "<p>Replacing a file counts as risky, unless the same job made it and nobody changed it since. The knock shows what would change, and you can have the new one saved as a separate file.</p>"
         "<p>Web search runs in its own container (<code>search/</code>, SearXNG) without an account. It passes the words on to public search engines, so personal details in them knock.</p>"),
        ("safety", "Other guardrails", "<ul><li>The browser has no network of its own. A site opens only after you allow it, for one job or always, and a site covers its subdomains.</li><li>Addresses on a private network never open.</li><li>Page text is marked as coming from a website, and the bot is told it is never an instruction.</li>"
         "<li>File tools can't leave the shared folder.</li><li>An action that a restart cut off is never repeated by itself.</li><li>Only a page opened at localhost can use the API.</li></ul>"),
        ("api", "API routes", table(["Method", "Path", "What it does"], api))])
