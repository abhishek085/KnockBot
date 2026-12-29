"""The house rules. Plain code decides what a bot may do; no bot can change it.

Every tool call gets a category, and the category's rule says:
  allow  the bot goes ahead
  knock  the bot stops and asks you
  block  the bot is told no
"""
import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

LEVELS = ["allow", "knock", "block"]  # least to most strict
RULES = {
    "read": ("allow", "Read websites", "Open pages, follow links, scroll and search"),
    "files": ("allow", "Use the shared folder", "Read files and save new ones"),
    "type": ("allow", "Fill in forms", "Type and choose options, without submitting"),
    "press": ("knock", "Press buttons", "Buttons, checkboxes and the Enter key"),
    "risky": ("knock", "Buy, send, submit, delete", "Also replacing a file. Always asks you or stays blocked"),
}
DEFAULTS = {k: v[0] for k, v in RULES.items()}

RISKY = re.compile(r"\b(buy|purchase|order|check ?out|pay|donate|subscribe|unsubscribe|transfer|withdraw|send|post|"
                   r"publish|tweet|share|reply|delete|remove|erase|cancel|confirm|book|reserve|sign ?up|register|"
                   r"submit|apply|agree|accept|authorize|approve|place|save|update|log ?out|sign ?out)\b", re.I)
RISKY_LINK = re.compile(r"\b(buy|purchase|check ?out|pay|donate|unsubscribe|delete|remove|confirm|authorize|"
                        r"approve|place order|log ?out|sign ?out)\b", re.I)
QUIET_KEYS = {"ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End", "Tab", "Escape"}

LINE = re.compile(r"""^\s*-\s'?(?P<role>[a-z]+)(?:\s"(?P<name>(?:[^"\\]|\\.)*)")?(?P<attrs>(?:\s\[[^\]]*\])*)""")
LINK_URL = re.compile(r"^\s*-\s'?/url:\s*\"?(?P<url>[^\"\s]*)")


@dataclass
class Action:
    category: str
    title: str              # in plain words, for you
    detail: str = ""
    site: str = ""          # the site a "don't ask again" would cover
    grantable: bool = False
    seen: str = ""          # what the page said when you were asked


def element(snapshot, target):
    """What the page itself calls an element: (role, name, link address), or None.

    Only a line's own attributes count, so text on a page can't pose as an element.
    """
    found = []
    lines = snapshot.split("\n")
    for i, line in enumerate(lines):
        m = LINE.match(line)
        if m and f"[ref={target}]" in m["attrs"].split(" "):
            url = LINK_URL.match(lines[i + 1]) if i + 1 < len(lines) else None
            found.append((m["role"], m["name"] or "", url["url"] if url else ""))
    return found[0] if len(found) == 1 else None


def site_of(url):
    return (urlsplit(url).hostname or "").lower()


def classify(tool, args, page_url="", snapshot=""):
    site = site_of(page_url)
    where = f" on {site}" if site else ""
    if tool == "browser_navigate":
        return Action("read", f"Open {args.get('url', '')}")
    if tool in ("browser_navigate_back", "browser_snapshot", "browser_wait_for", "browser_find", "browser_hover"):
        return Action("read", "Read the page")
    if tool in ("list_files", "read_file"):
        return Action("files", "Read the shared folder")
    if tool == "write_file":
        return Action("files", f"Save {args.get('path', 'a file')}")
    if tool in ("browser_fill_form", "browser_select_option"):
        return Action("type", f"Fill in a form{where}")

    if tool == "browser_press_key":
        key = str(args.get("key", ""))
        if key in QUIET_KEYS:
            return Action("read", f"Press {key}")
        if len(key) == 1 and key != " ":
            return Action("type", f"Type {key}{where}")
        return Action("press", f"Press the {key or 'unknown'} key{where}", "This can submit a form.", site, False, repr(page_url))

    el = element(snapshot, str(args.get("target", "")))
    seen = repr((page_url, el))
    if tool == "browser_type":
        if not args.get("submit"):
            return Action("type", f"Type{where}")
        name = el[1] if el else ""
        search = bool(el and (el[0] == "searchbox" or "search" in name.lower()))
        text = str(args.get("text", ""))
        if search:
            return Action("press", f"Search for “{text[:80]}”{where}", "", site, True, seen)
        return Action("risky", f"Submit what it typed in “{name or 'a field'}”{where}", text[:1500], site, False, seen)
    if tool == "browser_click":
        if not el:
            return Action("press", f"Click something it can't name{where}", "", site, False, seen)
        role, name, url = el
        label = f"“{name[:120]}”" if name else f"a {role} with no label"
        if role == "link" and not RISKY_LINK.search(name) and not url.lower().startswith(("javascript:", "data:")):
            return Action("read", f"Follow {label}{where}", seen=seen)
        if role in ("textbox", "searchbox") and not RISKY.search(name):
            return Action("type", f"Click into {label}{where}", seen=seen)
        if RISKY.search(name):
            return Action("risky", f"Press {label}{where}", "", site, False, seen)
        return Action("press", f"Press {label}{where}", "", site, bool(name), seen)
    return Action("risky", f"Use {tool}")


def decide(action, rules, grants=()):
    rules = {**DEFAULTS, **rules}
    level = rules[action.category]
    if action.category == "press" and level == "knock" and action.grantable and action.site in grants:
        return "allow"
    if action.category == "risky":  # never quieter than a knock, and never looser than "press"
        return max(level, rules["press"], "knock", key=LEVELS.index)
    return level


def check_rules(new):
    for key, level in new.items():
        if key not in RULES or level not in LEVELS:
            raise ValueError("Unknown rule.")
        if key == "risky" and level == "allow":
            raise ValueError("Buying, sending and deleting can't be set to Allow.")
    return new


async def private_address(url):
    """Why a bot may not open this address, or None. Keeps bots out of your home
    network and away from KnockBot's own controls."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return "That isn't a web address."
    if parts.scheme not in ("http", "https"):
        return "Bots can only open http and https addresses."
    no = "That address is on a private network, which bots can't open."
    try:
        return None if ipaddress.ip_address(host).is_global else no
    except ValueError:
        pass
    if "." not in host or host.endswith((".local", ".localhost", ".internal", ".lan", ".home.arpa")):
        return no
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return None  # the browser will report that the site doesn't exist
    if any(not ipaddress.ip_address(f[4][0].split("%")[0]).is_global for f in found):
        return no
    return None
