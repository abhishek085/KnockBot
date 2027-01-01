"""Builds docs/code-map.html: what each file does and where to change what."""
import ast
import re

from .shell import DOCS, LEGEND, ROOT, arrow, box, page, source, svg, table

OUT = DOCS / "code-map.html"
WHERE = [
    ("What needs a knock, and which words are risky", "engine/gate.py"), ("What every bot reads", "harness/prompt.md"), ("What each tool tells the model", "harness/tools.md"), ("The safety lines, and how it all becomes one text", "engine/harness.py"), ("The step limit", "engine/agent.py"),
    ("How Improve finds and tests changes", "engine/improve.py"), ("What happens in a practice run", "engine/trial.py"), ("Which search engines are asked", "search/settings.yml"), ("What bots see of a search", "engine/search.py"), ("Routes for Improve and Advanced", "engine/app_improve.py"),
    ("What a new home folder starts with (your own bots are under Bots)", "bots"),
    ("Add or change a tool (then sort it in gate.py)", "engine/tools.py"), ("Model providers and how replies are read", "engine/brain.py"),
    ("How pages are read and pictured", "engine/browser.py"), ("What counts as a personal detail", "engine/details.py"), ("What the dashboard adds up", "engine/dashboard.py"), ("How the dashboard looks", "web/dashboard.js"), ("How PDFs are made and read", "engine/papers.py"), ("Bots and skills as files", "engine/home.py"), ("How workflows run and when", "engine/workflows.py"), ("Routes for files", "engine/app_files.py"), ("Routes for bots and workflows", "engine/app_bots.py"), ("The tables", "engine/store.py"), ("What is remembered about you, and links", "engine/memory.py"), ("How it learns from jobs, and drafts About you", "engine/learn.py"), ("How texts are compared by meaning", "engine/meaning.py"), ("Routes for memory and links", "engine/app_memory.py"), ("An API route, or who may call it", "engine/app.py"),
    ("Which sites open, and the door to the internet", "engine/sites.py"), ("What is logged", "engine/logs.py"), ("What the UI does", "web/app.js"), ("How the UI looks", "web/style.css"), ("The bots' faces", "web/faces.js"),
    ("Ports, containers and folders", "docker-compose.yml"), ("These pages", "docgen/shell.py")]
WEB = {"advanced.js": "The Advanced screen: what bots read", "improve.js": "The Improve screen", "app.js": "Draws the UI and calls the API", "bots.js": "The Bots screen", "files.js": "The Files screen", "map.js": "Draws the map of what is known about you", "memory.js": "The Memory screen: list, map, About you and links", "pane.js": "Dialogs, the editor and safe previews", "workflows.js": "The Workflows screen", "dashboard.js": "Draws the dashboard", "dom.js": "Small helpers every screen uses", "faces.js": "Draws the bots; their eyes show what they're doing", "icon-512.png": "The icon, for the Dock", "icon.svg": "The KnockBot icon", "index.html": "The page and its screens", "manifest.json": "Lets you add KnockBot to the Dock", "style.css": "Colours, type and layout"}


def layers():
    return svg(1000, 440, "The code in layers: the UI calls app.py, which starts agent.py. The agent uses brain, gate, browser and tools. store.py keeps the data.",
               box(20, 20, 960, 66, "web/", [", ".join(sorted(WEB))]), arrow("M500 86V112"),
               box(20, 116, 960, 66, "engine/app.py", ["Web server: the API, the live updates, and the check that only you can use it"]), arrow("M500 182V208"),
               box(20, 212, 960, 66, "engine/agent.py", ["The loop: think, check, act or knock"], "bot"),
               *[arrow(f"M{x} 278V304") for x in (130, 377, 623, 870)],
               box(20, 308, 220, 44, "engine/brain.py", (), "bot"), box(267, 308, 220, 44, "engine/gate.py", (), "knock"),
               box(513, 308, 220, 44, "engine/browser.py"), box(760, 308, 220, 44, "engine/tools.py"),
               box(20, 372, 960, 52, "harness, home, workflows, improve, trial, search, details, papers, dashboard, store, sites, logs: used by the layers above"))


def modules(folder):
    rows = []
    for p in sorted((ROOT / folder).glob("*.py")):
        code = p.read_text(encoding="utf-8")
        doc = ast.get_docstring(ast.parse(code))
        if doc:
            rows.append((f"`{folder}/{p.name}", re.split(r"(?<=\.)\s", doc.replace("\n", " "))[0], "Yes" if "log = logging.getLogger" in code else ""))
    return rows


def render():
    for _, path in WHERE:
        if not (ROOT / path).exists():
            raise FileNotFoundError(f"{path} is gone: update WHERE in docgen/code_map.py")
    files = sorted(p.name for p in (ROOT / "web").iterdir() if p.is_file() and not p.name.startswith("."))
    if files != sorted(WEB):
        raise LookupError("web/ changed: update WEB in docgen/code_map.py")
    commands = re.findall(r"^([a-z]+):.*?## (.+)$", source("Makefile"), re.M)
    return page("Code map", "What each file does, and where to go to change something.", [
        ("layers", "The code in layers", layers() + LEGEND),
        ("where", "Where to change what", table(["To change", "Go to"], [(a, "`" + b) for a, b in WHERE])),
        ("python", "Python files", table(["File", "What it does", "Logs"], modules("engine") + modules("docgen"))),
        ("web", "UI files", table(["File", "What it does"], [(f"`web/{n}", WEB[n]) for n in files])),
        ("commands", "Commands", table(["Command", "What it does"], [("`make " + a, b) for a, b in commands])),
        ("logs", "Read the logs", "<pre>docker compose logs -f engine\ndocker compose exec engine tail -f /data/logs/knockbot.log\n"
         "docker compose exec engine grep -E 'WARNING|ERROR' /data/logs/knockbot.log</pre><p>Each tool line has a call id, so you can grep for one action.</p>")])
