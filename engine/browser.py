"""The headless browser: Playwright MCP, running in its own container."""
import asyncio
import base64
import re

import mcp

from .gate import private_address

PAGE_URL = re.compile(r"^- Page URL: (.*)$", re.M)
PAGE_TITLE = re.compile(r"^- Page Title: (.*)$", re.M)
SNAPSHOT_LIMIT = 24_000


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
        if self.url.startswith("http") and await private_address(self.url):
            await self._call("browser_navigate", {"url": "about:blank"})
            self.url = self.title = self.snapshot = ""
            self.frame = None
            return "That page led to a private network address, so KnockBot closed it."
        if self.url.startswith("http"):
            shot = await self._call("browser_take_screenshot", {"type": "jpeg", "scale": "css"})
            image = next((c for c in shot.content if c.type == "image"), None)
            if image:
                self.frame = base64.b64decode(image.data)
        return text if len(text) <= SNAPSHOT_LIMIT else text[:SNAPSHOT_LIMIT] + "\n[The page goes on. Use browser_find to look for something.]"

    async def act(self, name, args):
        async with self._lock:
            if name in ("browser_snapshot",):
                return await self.look()
            result = await self._call(name, args)
            text = "\n".join(c.text for c in result.content if c.type == "text")
            if name == "browser_find":
                return text[:SNAPSHOT_LIMIT]
            page = await self.look()
            return f"That didn't work: {text[:1500]}\n\n{page}" if result.is_error else page
