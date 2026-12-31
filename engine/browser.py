"""The headless browser: Playwright MCP, running in its own container."""
import asyncio
import base64
import logging
import re

import mcp

from .gate import private_address

log = logging.getLogger("knockbot.browser")
PAGE_URL = re.compile(r"^- Page URL: (.*)$", re.M)
PAGE_TITLE = re.compile(r"^- Page Title: (.*)$", re.M)
SNAPSHOT_LIMIT = 24_000
NODE = re.compile(r"^( *)- ([\w/-]+)((?: \"(?:[^\"\\]|\\.)*\")?)((?: \[[^\]]*\])*)(?::(?: (.*))?)?$")
QUOTED = re.compile(r"^( *)- '((?:[^']|'')*)'(:.*)?$")  # YAML quotes a line whose name has a colon in it
USABLE = {"link", "button", "textbox", "searchbox", "combobox", "listbox", "checkbox", "radio", "option", "tab", "menuitem", "switch", "slider", "spinbutton", "treeitem", "iframe"}
LONG_LINK = 160
FILLED, FILL_TRIES, FILL_WAIT = 40, 3, 1.5  # a page with fewer lines may still be loading: look again, this often, after this long


def _address(link):
    """A link worth reading: no scripts, no jumps within the page, no page-long tracking codes."""
    link = link.strip().strip('"')
    if link.startswith(("#", "javascript:")):
        return ""
    if len(link) > LONG_LINK:
        link = link.split("?")[0].split("/ref=")[0]
        if len(link) < 15 or len(link) > LONG_LINK:
            return ""
    return link


def readable(text, limit=SNAPSHOT_LIMIT):
    """The page as the model reads it. Shops nest their pages so deeply that the price came after the cut,
    so this drops empty wrappers, repeats and refs nothing can be done with. If it is still too long, the main
    part comes first. The gate keeps working from the full snapshot."""
    out, open_, main, last = [], [], None, ""  # open_: (indent in the page, indent as written)
    for line in text.split("\n"):
        quoted = QUOTED.match(line)
        node = NODE.match(f"{quoted[1]}- {quoted[2].replace(chr(39) * 2, chr(39))}{quoted[3] or ''}" if quoted else line)
        if not node:
            out.append(line)
            continue
        indent, role, name, marks, rest = len(node[1]), node[2], node[3].strip(), node[4], (node[5] or "").strip()
        while open_ and open_[-1][0] >= indent:
            open_.pop()
        depth = open_[-1][1] + 1 if open_ else 0
        if main and main[1] is None and indent <= main[2]:
            main[1] = len(out)
        if role == "main" and not main:
            main = [len(out), None, indent]
        usable = role in USABLE or "[cursor=pointer]" in marks
        if role == "/url":
            rest = _address(rest)
            if rest:
                out.append(" " * depth + "- /url: " + rest)
            continue
        if not usable and not name and not rest and role != "main":
            continue  # a wrapper: what's inside it moves up
        said = rest.strip('"') or name.strip('"')
        if role in ("text", "generic") and not usable and said == last:
            continue  # the same words again
        last = said
        kept = "".join(f" {m}" for m in re.findall(r"\[[^\]]*\]", marks) if (usable or not m.startswith("[ref=")) and m not in ("[cursor=pointer]", "[aria-hidden]"))
        out.append(" " * depth + f"- {role}{' ' + name if name else ''}{kept}{': ' + rest if rest else ''}")
        open_.append((indent, depth))
    if len("\n".join(out)) > limit and main:
        start, end = main[0], main[1] or len(out)
        top = next((i for i, line in enumerate(out) if NODE.match(line) and not line.startswith("- Page") and not line.startswith("- Console")), 0)
        if start > top:
            out = out[:top] + ["[The main part of the page:]"] + out[start:end] + ["[Around it:]"] + out[top:start] + out[end:]
    short = "\n".join(out)
    return short if len(short) <= limit else short[:limit] + "\n[The page goes on. Use browser_find to look for something.]"


class BrowserError(Exception):
    pass


class Browser:
    def __init__(self, url):
        self.server = url
        self.url = self.title = self.snapshot = ""
        self.frame = None  # the latest picture, as JPEG bytes
        self._jobs = None
        self._task = None
        self._lock = asyncio.Lock()

    async def _serve(self, jobs, ready):
        # The connection must be opened and closed by one task, so it lives here.
        try:
            async with mcp.Client(self.server, read_timeout_seconds=75) as client:
                ready.set_result(None)
                while (job := await jobs.get()) is not None:
                    name, args, done = job
                    try:
                        result = await client.call_tool(name, args)
                        if not done.done():
                            done.set_result(result)
                    except Exception as e:
                        if not done.done():
                            done.set_exception(e)
                        return
        except Exception as e:
            if not ready.done():
                ready.set_exception(e)

    async def _call(self, name, args):
        loop = asyncio.get_running_loop()
        try:
            if not self._task or self._task.done():
                self._jobs, ready = asyncio.Queue(), loop.create_future()
                self._task = asyncio.create_task(self._serve(self._jobs, ready))
                await asyncio.wait_for(ready, 20)
            done = loop.create_future()
            await self._jobs.put((name, args, done))
            return await asyncio.wait_for(done, 90)
        except Exception as e:
            if self._task:
                self._task.cancel()
                self._task = None
            log.warning("browser failed tool=%s error=%s", name, type(e).__name__)
            raise BrowserError("The browser isn't answering. Is its container running?") from e

    async def close(self):
        if self._task and not self._task.done():
            await self._jobs.put(None)
            await asyncio.wait([self._task], timeout=5)

    async def look(self):
        """Read the page and take a picture of it."""
        result = await self._call("browser_snapshot", {})
        text = "\n".join(c.text for c in result.content if c.type == "text")
        url, title = PAGE_URL.search(text), PAGE_TITLE.search(text)
        self.url = url[1].strip() if url else ""
        self.title = title[1].strip() if title else ""
        self.snapshot = text
        if self.url.startswith("chrome-error:"):
            self.frame = None  # don't show the last page as if it were this one
        if self.url.startswith("http") and await private_address(self.url):
            log.warning("closed a page that led to a private address")
            await self._call("browser_navigate", {"url": "about:blank"})
            self.url = self.title = self.snapshot = ""
            self.frame = None
            return "That page led to a private network address, so KnockBot closed it."
        if self.url.startswith("http"):
            shot = await self._call("browser_take_screenshot", {"type": "jpeg", "scale": "css"})
            image = next((c for c in shot.content if c.type == "image"), None)
            if image:
                self.frame = base64.b64decode(image.data)
        return readable(text)

    async def act(self, name, args):
        async with self._lock:
            if name in ("browser_snapshot",):
                return await self.look()
            result = await self._call(name, args)
            text = "\n".join(c.text for c in result.content if c.type == "text")
            if name == "browser_find":
                return readable(text)
            page = await self.look()
            for _ in range(FILL_TRIES):  # shops send an almost empty page first and fill it in
                if result.is_error or not self.url.startswith("http") or page.count("\n") > FILLED:
                    break
                before = page
                await asyncio.sleep(FILL_WAIT)
                page = await self.look()
                if page == before and "- " in page.partition("```yaml")[2]:
                    break  # a short page, and that's all of it
            return f"That didn't work: {text[:1500]}\n\n{page}" if result.is_error else page
