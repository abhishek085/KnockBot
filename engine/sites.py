"""The site list, and the one door to the internet.

The browser's container has no network of its own. Everything it loads comes through
the Door, which only opens for sites you allowed and never for private addresses.
"""
import asyncio
import ipaddress
import logging
import re
import socket
from urllib.parse import urlsplit

log = logging.getLogger("knockbot.sites")
PRIVATE_ENDINGS = (".local", ".localhost", ".internal", ".lan", ".home.arpa")
NAME = re.compile(r"(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z0-9-]{2,63}")
MAX_STOPPED = 30
BROWSERS_OWN = {"content-autofill.googleapis.com"}  # Chromium asking Google about form fields, not the page


def plain_host(host):
    return (host or "").strip().strip("[]").rstrip(".").lower()


def is_private(host):
    """True if the name alone shows it isn't a public website. Looks nothing up."""
    host = plain_host(host)
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return "." not in host or host.endswith(PRIVATE_ENDINGS)


def clean_site(text):
    """The site to put on the list for an address: shop.example for https://www.shop.example/fans"""
    text = str(text).strip()
    try:
        host = plain_host(urlsplit(text if "://" in text else f"//{text}").hostname)
        if not host.isascii():
            host = host.encode("idna").decode()
    except ValueError:
        host = ""
    if host.startswith("www.") and host.count(".") > 1:
        host = host[4:]
    if is_private(host):
        raise ValueError("That isn't a public website.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not NAME.fullmatch(host):
            raise ValueError("That isn't a website's address.") from None
    return host


class Sites:
    """The sites bots may reach. A site covers its subdomains, not its neighbours."""

    def __init__(self, store):
        self.store = store
        self.door = None
        self._load()

    def _load(self):
        rows = self.store.allowed()
        self.always = {site for site, job in rows if not job}
        self.once = {(site, job) for site, job in rows if job}

    def for_job(self, job):
        return self.always | {site for site, j in self.once if j == job}

    def allows(self, host, job=None):
        """May this job reach the host? Without a job: may any job? The door can't tell jobs apart."""
        host = plain_host(host)
        if is_private(host):
            return False
        known = self.for_job(job) if job else self.always | {site for site, _ in self.once}
        if host in known:
            return True
        parts = host.split(".")
        if parts[-1].isdigit() or ":" in host:
            return False  # a numeric address has no subdomains
        return any(".".join(parts[i:]) in known for i in range(1, len(parts) - 1))

    def add(self, site, job=""):
        self.store.allow(site, job)
        self._load()

    def remove(self, site):
        self.store.disallow(site)
        self._changed()

    def end_job(self, job):
        """Forget the sites that were allowed for this job only."""
        self.store.end_allowed(job)
        self._changed()

    def _changed(self):
        self._load()
        if self.door:
            self.door.recheck()


class Door:
    """A small web proxy. It can't read https traffic; it only decides where it may go."""

    def __init__(self, sites):
        self.sites = sites
        self.stopped = {}  # hosts it refused, oldest first. Belongs to the job that used the browser last
        self.open = set()  # (host, our side, their side)
        self.server = None
        sites.door = self

    async def start(self, port):
        self.server = await asyncio.start_server(self._serve, "0.0.0.0", port, limit=65_536)
        return self.server.sockets[0].getsockname()[1]

    async def close(self):
        if self.server:
            self.server.close()
        for _, a, b in list(self.open):
            a.close()
            b.close()

    def recheck(self):
        """Hang up on sites that are no longer allowed."""
        for host, a, b in list(self.open):
            if not self.sites.allows(host):
                a.close()
                b.close()

    def _refuses(self, host, port):
        if is_private(host):
            return "a private address"
        if not self.sites.allows(host):
            if host not in self.stopped and host not in BROWSERS_OWN:
                log.info("stopped host=%r: not on the site list", host[:253])
                if len(self.stopped) >= MAX_STOPPED:
                    self.stopped.pop(next(iter(self.stopped)))
                self.stopped[host] = True
            return "not on the site list"
        return None if port in (80, 443) else "an unusual port"

    @staticmethod
    async def lookup(host, port):
        """Public addresses only. We connect to what we checked, so the name can't change in between."""
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = [f[4][0].split("%")[0] for f in found]
        if any(not ipaddress.ip_address(a).is_global for a in addresses):
            log.warning("refused host=%r: it leads to a private address", host[:253])
            return []
        return addresses

    async def _connect(self, host, port):
        for address in await self.lookup(host, port):
            try:
                return await asyncio.wait_for(asyncio.open_connection(address, port), 10)
            except (OSError, asyncio.TimeoutError):
                continue
        return None

    async def _serve(self, reader, writer):
        entry = None
        try:
            head = (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 20)).decode("latin-1")
            first, *headers = head[:-4].split("\r\n")
            method, target, _ = first.split(" ")
            tunnel = method == "CONNECT"
            parts = urlsplit(f"//{target}" if tunnel else target)
            if not parts.hostname or (not tunnel and parts.scheme != "http"):
                return await self._say(writer, "400 Bad Request", "This is KnockBot's door.")
            host, port = plain_host(parts.hostname), parts.port or (443 if tunnel else 80)
            why = self._refuses(host, port)
            if why:
                return await self._say(writer, "403 Forbidden", f"KnockBot stopped this: {why}.")
            there = await self._connect(host, port)
            if not there or not self.sites.allows(host):
                if there:
                    there[1].close()
                return await self._say(writer, "502 Bad Gateway", "KnockBot couldn't reach that site.")
            entry = (host, writer, there[1])
            self.open.add(entry)
            if tunnel:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                await writer.drain()
            else:  # one request per connection, so the next one is checked too
                keep = [h for h in headers if h.split(":")[0].strip().lower()
                        not in ("connection", "proxy-connection", "keep-alive", "proxy-authorization")]
                path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                there[1].write("\r\n".join([f"{method} {path} HTTP/1.1", *keep, "Connection: close", "", ""]).encode("latin-1"))
            pumps = [asyncio.create_task(self._pump(reader, there[1])), asyncio.create_task(self._pump(there[0], writer))]
            try:
                await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for p in pumps:
                    p.cancel()
                await asyncio.gather(*pumps, return_exceptions=True)
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
            pass  # a broken or half-finished request: hang up
        finally:
            if entry:
                self.open.discard(entry)
                entry[2].close()
            writer.close()

    @staticmethod
    async def _pump(source, sink):
        try:
            while data := await source.read(65_536):
                sink.write(data)
                await sink.drain()
        except OSError:
            pass

    @staticmethod
    async def _say(writer, status, words):
        body = words.encode()
        writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
        await writer.drain()
