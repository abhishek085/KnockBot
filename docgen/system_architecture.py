"""Builds docs/system-architecture.html: what runs where, one job end to end, the data, settings and logs."""
import ast

import yaml

from .shell import DOCS, LEGEND, arrow, box, esc, page, routes, settings, source, svg, table, tables, text

OUT = DOCS / "system-architecture.html"
HOLDS = {"jobs": "Every job: its bot, name and latest line", "messages": "Each job's chat and tool results, as JSON", "knocks": "Every knock and its answer", "started": "Actions that began, so none runs twice",
         "allowed": "Sites bots may reach, always (no job) or for one job", "grants": "Sites where ordinary buttons don't knock", "checks": "Traces you gave a thumbs down, and other recorded jobs that changes are tested on", "ideas": "Changes and fault reports from Improve, and your answers", "versions": "Old versions: files for 30 days, bots' own texts and the shared guidance for good", "access": "Files and folders bots may only read, or not see", "facts": "What KnockBot knows about you: each fact links two things, and says who may use it and whose words it came from", "things": "What facts are about: projects, places, people, goals", "links": "Links you shared, when, and what you wrote with them", "activity": "What bots did, and which rule or yes allowed it",
         "given": "Kinds of personal details a site may have without a knock",
         "files": "Which bot and job saved each shared file", "usage": "Each call to the model: time taken and tokens", "settings": "House rules, My details, and the model with its key"}


def runtime(services):
    browser = services["browser"]
    port = browser["command"][browser["command"].index("--port") + 1]
    host, _, inside = services["engine"]["ports"][0].rpartition(":")
    return svg(1000, 520, "The UI in your browser calls the engine container on localhost. The engine calls the model server and the browser container. "
               "The browser container has no network of its own: every page comes through the engine's door, which checks the site list. The search container passes a bot's search on to public search engines; only the engine can ask it. The engine stores everything in Docker volumes; no folder of your computer is mounted.",
               box(20, 40, 210, 100, "Your browser", ["The UI: plain HTML and JS", f"http://{host}"], "out"),
               box(350, 40, 280, 100, "engine container", [f"FastAPI and uvicorn, port {inside}", f"{len(routes())} API routes and the UI", "The door: the browser's only way out"], "bot"),
               box(750, 40, 230, 100, "Model server", ["OpenAI-style or Claude API", "The address you set under Brain"], "out"),
               box(350, 250, 280, 100, "browser container", [f"Playwright MCP, port {port}", "Headless Chromium", "No network of its own"]),
               box(750, 250, 230, 100, "Public websites", ["Only the sites you allowed"], "out"),
               box(20, 250, 210, 120, "Docker volumes", ["data volume: database,", "knock pictures, logs", "home volume: bots, workflows", "files volume: shared files"]),
               box(350, 400, 280, 90, "search container", ["SearXNG: JSON answers only", "Asks public search engines"]),
               arrow("M345 130C300 200 300 400 346 440"), text(300, 396, "web search", anchor="end"), arrow("M630 445C720 445 800 420 840 354"),
               arrow("M230 90H346"), text(288, 80, "HTTP, events", anchor="middle"), arrow("M630 90H746"), text(688, 80, "HTTP", anchor="middle"),
               arrow("M430 140V246"), text(420, 198, "MCP: what to do", anchor="end"), arrow("M550 250V144"), text(560, 218, "every page it loads"), arrow("M600 140L746 262"), text(690, 198, "if the site is allowed"), arrow("M350 125L234 262"))


def sequence():
    lanes = ["UI", "Engine", "Model", "House rules", "Browser", "Database"]
    xs = [80 + i * 168 for i in range(6)]
    steps = [(0, 1, "a job"), (1, 5, "save the message"), (1, 2, "chat so far and the tools"), (2, 1, "a tool call"), (1, 3, "what kind of action?"),
             (3, 1, "knock"), (1, 5, "save the knock, then wait"), (1, 0, "knock knock"), (0, 1, "yes"), (1, 4, "is the page still the same?"),
             (1, 5, "mark the action as started"), (1, 4, "press the button"), (4, 1, "the new page"), (1, 2, "the result; repeat until done")]
    h = 80 + len(steps) * 38
    out = [text(x, 28, n, "t", "middle") + f'<path d="M{x} 40V{h - 10}" class="lane"/>' for x, n in zip(xs, lanes)]
    for i, (a, b, words) in enumerate(steps):
        y, way = 76 + i * 38, 1 if xs[b] > xs[a] else -1
        out.append(arrow(f"M{xs[a] + 4 * way} {y}H{xs[b] - 4 * way}") + text(min(xs[a], xs[b]) + 10, y - 7, f"{i + 1}. {words}"))
    return svg(1000, h, "One job with a knock, from your message to the button press, in " + str(len(steps)) + " steps.", *out)


def render():
    services = yaml.safe_load(source("docker-compose.yml"))["services"]
    first, rest = ast.get_docstring(ast.parse(source("engine/logs.py"))).split("\n\n", 1)
    return page("System architecture", "What runs where, the path of one job, and where things are stored.", [
        ("runtime", "What runs where", runtime(services) + LEGEND),
        ("job", "One job with a knock", sequence()),
        ("data", "Data model", "<p>One SQLite file, <code>knockbot.db</code>, in the data folder. Knock pictures are in <code>frames/</code> next to it.</p>"
         + table(["Table", "Holds", "Columns"], [("`" + n, HOLDS[n], "`" + c) for n, c in tables()])),
        ("network", "The locked network", "<p>Docker gives the browser container a network with no way out. The engine is on that network too, and runs a small proxy, the door. "
         "Chromium sends every request to it. The door opens only for sites on your list, looks the name up itself, refuses private addresses and hangs up when you remove a site. "
         "It passes https through unread, so it sees which site is asked for, not what is sent.</p>"
         "<p>Each job has its own browser session in that container, so jobs don't share pages or cookies. The door can't tell jobs apart: a site allowed for one job is open to every session while that job runs. "
         "The house rules still make other jobs knock before they go there.</p>"
         "<p>The search container is on a third network that only the engine shares. It has internet, because it asks public search engines, and no port of its own on your computer.</p>"),
        ("settings", "Settings", "<p>These are environment variables. The model and the house rules are set in the UI instead.</p>"
         + table(["Variable", "Default in the code", "Read in"], [("`" + k, "`" + d, "`" + f) for k, d, f in settings()])
         + "<p>The Dockerfile sets the data and shared folders to <code>/data</code> and <code>/shared</code>.</p>"),
        ("logs", "Logs", f"<p>{esc(first)}</p><pre>{esc(rest)}</pre>")])
