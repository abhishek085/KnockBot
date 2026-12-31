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
from dataclasses import dataclass, field, replace
from urllib.parse import urljoin, urlsplit

from .sites import is_private

LEVELS = ["allow", "knock", "block"]  # least to most strict
RULES = {
    "read": ("allow", "Read websites", "Open pages, follow links, scroll and use a site's own search"),
    "new_site": ("knock", "Open a site that isn't on your list", "Bots can't reach it until you say yes, for one job or always"),
    "files": ("allow", "Use the shared folder", "Read files, save new ones, and update files from the same job"),
    "type": ("allow", "Fill in forms", "Type and choose options, without submitting"),
    "press": ("knock", "Press buttons", "Buttons, checkboxes and the Enter key"),
    "details": ("knock", "Give a website personal details", "Names, addresses, emails, phone numbers and your own list. Passwords and card numbers ask every time"),
    "skills": ("allow", "Improve its own skills", "Save new and better skills, which you can undo under Bots. After a job used the web, it asks you first"),
    "self": ("knock", "Change a bot", "A bot suggests a change to its own instructions or lasting memory, or a new bot"),
    "risky": ("knock", "Buy, send, submit, delete", "Also deleting, moving or replacing files from earlier jobs. Always asks you or stays blocked"),
}
DEFAULTS = {k: v[0] for k, v in RULES.items()}
NO_ALLOW = {"self": "Bots can't change themselves without asking you.", "risky": "Buying, sending and deleting can't be set to Allow.", "new_site": "New sites can't be set to Allow. Add the site to your list instead.",
            "details": "Personal details can't be set to Allow. When a bot asks, you can allow a kind of detail on that site."}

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
    opens: list = field(default_factory=list)  # sites it needs that aren't on your list
    gives: list = field(default_factory=list)  # personal details it would hand over
    diff: list = field(default_factory=list)   # lines a bot wants to add (+) or remove (-) in a file
    copy: str = ""          # the free name a file could be saved under instead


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


def destination(tool, args, page_url="", snapshot=""):
    """The host a step leads to, as far as we can tell before taking it."""
    if tool == "browser_navigate":
        url = str(args.get("url", ""))
    elif tool == "browser_click" and (el := element(snapshot, str(args.get("target", "")))) and el[2]:
        url = el[2]
    else:
        return ""
    try:
        parts = urlsplit(urljoin(page_url, url))
        return (parts.hostname or "") if parts.scheme in ("http", "https") else ""
    except ValueError:
        return ""


def classify(tool, args, page_url="", snapshot=""):
    site = site_of(page_url)
    where = f" on {site}" if site else ""
    if tool == "web_search":
        return Action("read", f"Search the web for “{str(args.get('query', ''))[:80]}”")
    if tool == "browser_navigate":
        return Action("read", f"Open {args.get('url', '')}")
    if tool == "load_page_parts":
        return Action("read", f"Load the missing parts of this page{where}")
    if tool in ("browser_navigate_back", "browser_snapshot", "browser_wait_for", "browser_find", "browser_hover"):
        return Action("read", "Read the page")
    if tool in ("list_files", "read_file"):
        return Action("files", "Read the shared folder")
    if tool == "move_file":
        return Action("risky", f"Move {args.get('path')} to {args.get('to')}")
    if tool == "delete_file":
        return Action("risky", f"Delete {args.get('path')}", "KnockBot keeps the last version for 30 days.")
    if tool in ("suggest_change", "suggest_bot"):
        return Action("self", "Change a bot")
    if tool in ("write_file", "make_pdf"):
        return Action("files", f"Save {args.get('path', 'a file')}")
    if tool in ("browser_fill_form", "browser_select_option"):
        fields = [f for f in args.get("fields", []) if isinstance(f, dict)] or [args]
        return Action("type", f"Fill in a form{where}", seen=repr((page_url, [element(snapshot, str(f.get("target", ""))) for f in fields])))

    if tool == "browser_press_key":
        key = str(args.get("key", ""))
        if key in QUIET_KEYS:
            return Action("read", f"Press {key}")
        if len(key) == 1 and key != " ":
            return Action("type", f"Type {key}{where}", seen=repr(page_url))
        return Action("press", f"Press the {key or 'unknown'} key{where}", "This can submit a form.", site, False, repr(page_url))

    el = element(snapshot, str(args.get("target", "")))
    seen = repr((page_url, el))
    if tool == "browser_type":
        if not args.get("submit"):
            return Action("type", f"Type{where}", seen=seen)
        name = el[1] if el else ""
        search = bool(el and (el[0] == "searchbox" or (re.search(r"\bsearch\b", name, re.I) and not RISKY.search(name))))
        text = str(args.get("text", ""))
        if search:
            return Action("read", f"Search for “{text[:80]}”{where}", seen=seen)  # personal details in it still knock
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
        if role == "button" and name.strip().lower() in ("search", "submit search"):
            return Action("read", f"Press {label}{where}", seen=seen)
        if RISKY.search(name):
            return Action("risky", f"Press {label}{where}", "", site, False, seen)
        return Action("press", f"Press {label}{where}", "", site, bool(name), seen)
    return Action("risky", f"Use {tool}")


def decide(action, rules, grants=()):
    rules = {**DEFAULTS, **rules}
    if action.gives:  # personal details always ask too
        return max(rules["details"], "knock", decide(replace(action, gives=[], grantable=False), rules), key=LEVELS.index)
    if action.opens:  # a new site always asks, whatever else the step does
        return max(rules["new_site"], "knock", decide(replace(action, opens=[], grantable=False), rules), key=LEVELS.index)
    level = rules[action.category]
    if action.category == "skills" and rules["self"] == "block":  # a bot that may not change at all
        return "block"
    if action.category == "press" and level == "knock" and action.grantable and action.site in grants:
        return "allow"
    if action.category == "risky":  # never quieter than a knock, and never looser than "press"
        return max(level, rules["press"], "knock", key=LEVELS.index)
    return level


def stricter(house, own):
    """The house rules, made stricter where a bot's own rules say so. Never looser."""
    house = {**DEFAULTS, **house}
    return {k: max(v, own[k] if own.get(k) in LEVELS else "allow", key=LEVELS.index) for k, v in house.items()}


def check_rules(new):
    for key, level in new.items():
        if key not in RULES or level not in LEVELS:
            raise ValueError("Unknown rule.")
        if key in NO_ALLOW and level == "allow":
            raise ValueError(NO_ALLOW[key])
    return new


async def private_address(url, look_up=True):
    """Why a bot may not open this address, or None. Keeps bots out of your home
    network and away from KnockBot's own controls. Without look_up, only the address
    itself is checked: looking up a name already tells its owner something."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return "That isn't a web address."
    if parts.scheme not in ("http", "https"):
        return "Bots can only open http and https addresses."
    no = "That address is on a private network, which bots can't open."
    if is_private(host):
        return no
    if not look_up:
        return None
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return None  # the browser will report that the site doesn't exist
    if any(not ipaddress.ip_address(f[4][0].split("%")[0]).is_global for f in found):
        return no
    return None
