"""The home folder: bots, their skills and memory, and workflows, all as plain files.

home/bots/<bot>/bot.yaml, instructions.md, skills/*.md, memory/hard.md and soft.md
home/memory/hard.md and soft.md (for every bot), home/workflows/*.yaml,
home/harness/* (your edits of the shared guidance, see harness.py)
"""
import io
import logging
import re
import shutil
import time
import zipfile
from pathlib import Path

import yaml

log = logging.getLogger("knockbot.home")
SHAPES = ("arch", "square", "gable", "twin")
CAN = ("browser", "files")
OWN_FILE = re.compile(r"instructions\.md|skills/[a-z0-9][a-z0-9-]{0,59}\.md|memory/(hard|soft)\.md")
FADES = 30 * 86400
RECALLED = 20  # soft memories a bot is told at once
COMMON = set("a an and are at be can do for from get have i in is it me my of on or please some that the this to want what with you your".split())


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "bot"


def words(text):
    return {re.sub(r"(ies|s)$", "", w) for w in re.findall(r"[^\W_]{2,}", text.lower())} - COMMON


def lines(text):
    """A memory file is a list: one memory per line."""
    return [m[1].strip() for m in re.finditer(r"^\s*[-*]\s+(.+)$", text, re.M)]


def as_skill(name, text, on=True):
    title, when = re.search(r"^#\s+(.+)$", text, re.M), re.search(r"^use when:?\s*(.+)$", text, re.M | re.I)
    return {"name": name, "title": title[1].strip() if title else name, "when": when[1].strip() if when else "", "on": on, "text": text}


def put(path, text):
    part = path.with_name(path.name + ".part")  # a crash halfway must not leave half a file
    part.write_text(text, encoding="utf-8")
    part.replace(path)


class Home:
    def __init__(self, root, store, shipped=None):
        self.root, self.store = Path(root), store
        if not (self.root / "bots").is_dir():  # the first time only; after that, home is yours
            shutil.copytree(shipped, self.root / "bots")
            log.info("made the home folder")

    # bots
    def bots(self):
        """Every bot. Read again each time, so an edited file counts from the next step on."""
        found = {}
        for d in sorted((self.root / "bots").iterdir()):
            try:
                if (d / "bot.yaml").is_file():
                    info = yaml.safe_load((d / "bot.yaml").read_text(encoding="utf-8")) or {}
                    can, rules, off = info.get("can"), info.get("rules"), info.get("skills_off")
                    found[d.name] = {
                        "id": d.name, "name": str(info.get("name", d.name)), "role": str(info.get("role", "")), "color": str(info.get("color", "#6a5cff")),
                        "shape": str(info.get("shape", "arch")), "on": info.get("on", True) is not False, "brain": str(info.get("brain", "main")),
                        "can": [c for c in CAN if c in can] if isinstance(can, list) else list(CAN), "rules": dict(rules) if isinstance(rules, dict) else {},
                        "skills_off": list(off) if isinstance(off, list) else [], "instructions": self.read(d.name, "instructions.md")}
            except (OSError, ValueError, AttributeError, yaml.YAMLError) as e:
                log.warning("skipped bot=%s: its files can't be read (%s)", d.name, type(e).__name__)
        return found

    def save_bot(self, bot, **new):
        """Make a bot (bot is empty) or change one. Returns its id."""
        if not bot:
            bot = base = slug(new["name"])
            n = 2
            while (self.root / "bots" / bot).exists():
                bot, n = f"{base}-{n}", n + 1
        now = self.bots().get(bot, {})
        keep = {k: new.get(k, now.get(k)) for k in ("name", "role", "color", "shape", "on", "brain", "can", "rules", "skills_off")}
        folder = self.root / "bots" / bot
        folder.mkdir(parents=True, exist_ok=True)
        put(folder / "bot.yaml", yaml.safe_dump({k: v for k, v in keep.items() if v not in (None, {}, [])} | ({"can": keep["can"]} if keep["can"] == [] else {}),
                                                      sort_keys=False, allow_unicode=True))
        return bot

    def remove_bot(self, bot):
        """Out of the way, not gone: home/removed keeps its files."""
        (self.root / "removed").mkdir(exist_ok=True)
        (self.root / "bots" / bot).rename(self.root / "removed" / f"{bot}-{int(time.time())}")

    # a bot's own files. An empty bot means the memory every bot shares
    def _path(self, bot, name):
        if not OWN_FILE.fullmatch(name) or (bot and not re.fullmatch(r"[\w-]+", bot)) or (not bot and not name.startswith("memory/")):
            raise ValueError("That isn't one of a bot's files.")
        return self.root / "bots" / bot / name if bot else self.root / name

    def read(self, bot, name):
        path = self._path(bot, name)
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def write(self, bot, name, text, by="you"):
        path = self._path(bot, name)
        old = self.read(bot, name)
        if old and old != text:
            self.store.keep(self.key(bot, name), old.encode(), by)
        path.parent.mkdir(parents=True, exist_ok=True)
        put(path, text)

    def delete(self, bot, name, by="you"):
        path = self._path(bot, name)
        if path.is_file():
            self.store.keep(self.key(bot, name), path.read_bytes(), by)
            path.unlink()

    @staticmethod
    def key(bot, name):
        return f"bots/{bot}/{name}" if bot else f"everyone/{name}"

    # skills
    def skills(self, bot):
        off, found = self.bots().get(bot, {}).get("skills_off", []), []
        for p in sorted((self.root / "bots" / bot / "skills").glob("*.md")):
            found.append(as_skill(p.stem, p.read_text(encoding="utf-8", errors="replace"), p.stem not in off))
        return found

    # memory
    def memories(self, bot):
        """Everything a bot remembers: [{"text", "kind", "bot" (empty: every bot), "faded", "used", "at"}]"""
        found, uses, now = [], self.store.recalled(), time.time()
        for owner in dict.fromkeys(("", bot)):
            for kind in ("hard", "soft"):
                for text in lines(self.read(owner, f"memory/{kind}.md")):
                    count, at = uses.get((owner, text), (0, None))
                    if kind == "soft" and at is None:
                        self.store.recall(owner, text, count=0)  # written by hand: it starts to age today
                        at = now
                    found.append({"text": text, "kind": kind, "bot": owner, "used": count, "at": at, "faded": kind == "soft" and now - at > FADES})
        return found

    def recall(self, bot, request):
        """What a bot is told before a step: all hard memory, and soft ones, best fit first, then the latest.
        Fit only sets the order: "a quick dinner" shares no word with "allergic to nuts"."""
        every, asked = self.memories(bot), words(request)
        soft = sorted((m for m in every if m["kind"] == "soft" and not m["faded"]), key=lambda m: (-len(words(m["text"]) & asked), -m["at"]))
        return [m["text"] for m in every if m["kind"] == "hard"], soft[:RECALLED]

    def remember(self, bot, text, kind="soft", by="you"):
        """False if it already knew."""
        text = " ".join(text.split())
        if any(words(m["text"]) == words(text) for m in self.memories(bot) if m["kind"] == kind or m["kind"] == "hard"):
            return False
        name = f"memory/{kind}.md"
        old = self.read(bot, name)
        self.write(bot, name, (old.rstrip() + "\n" if old.strip() else "") + f"- {text}\n", by)
        self.store.recall(bot, text, count=0)
        return True

    def forget(self, bot, text, kind):
        name = f"memory/{kind}.md"
        self.write(bot, name, "".join(row for row in self.read(bot, name).splitlines(True) if lines(row) != [text]))

    # sharing a bot: never its memory, chats, files or model
    def pack(self, bot):
        info, out = self.bots()[bot], io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("bot.yaml", yaml.safe_dump({k: info[k] for k in ("name", "role", "color", "shape", "can")}, sort_keys=False, allow_unicode=True))
            z.writestr("instructions.md", info["instructions"])
            for s in self.skills(bot):
                z.writestr(f"skills/{s['name']}.md", s["text"])
        return out.getvalue()

    def unpack(self, data, rules):
        """Someone else's bot. It arrives switched off and asks before everything, until you've read it."""
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            names = [i.filename for i in z.infolist() if i.file_size <= 200_000 and (i.filename in ("bot.yaml", "instructions.md") or i.filename.startswith("skills/") and OWN_FILE.fullmatch(i.filename))][:60]
            texts = {n: z.read(n).decode() for n in names}
            info = yaml.safe_load(texts.pop("bot.yaml"))
            new = check_bot({k: info[k] for k in ("name", "role", "color", "shape", "can") if k in info})
        except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, yaml.YAMLError, TypeError, RuntimeError) as e:
            raise ValueError("That isn't a bot KnockBot can read.") from e
        bot = self.save_bot("", **new, on=False, rules=rules)
        for name, text in texts.items():
            self.write(bot, name, text)
        return bot


def check_bot(new):
    """The parts of a bot you may set, or a plain-words problem."""
    out = {}
    for key, most in (("name", 30), ("role", 80)):
        if key in new:
            out[key] = " ".join(str(new[key]).split())[:most]
    if "name" in new and not out["name"]:
        raise ValueError("Give it a name.")
    if "color" in new:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(new["color"])):
            raise ValueError("Choose a color.")
        out["color"] = new["color"]
    if "shape" in new:
        out["shape"] = new["shape"] if new["shape"] in SHAPES else SHAPES[0]
    if "on" in new:
        out["on"] = new["on"] is True
    if "can" in new:
        out["can"] = [c for c in CAN if isinstance(new["can"], list) and c in new["can"]]
    if "skills_off" in new:
        out["skills_off"] = [str(s)[:60] for s in new["skills_off"]][:100] if isinstance(new["skills_off"], list) else []
    return out
