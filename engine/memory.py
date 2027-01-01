"""What KnockBot knows about you: facts that connect things, and the links you shared.

Each fact is one short sentence. Most also say how two things connect (You, "building", KnockBot),
so together they are a map: the facts are its lines and the things its points.

  hard   always true: bots read all of it before every step, so it has a limit
  soft   picked up along the way: a bot gets the ones that fit the job
  sure   you said it. What KnockBot only guessed waits for your yes, and no bot reads it before that
  who    the bots that may use it. None means every bot
"""
import json
import logging
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from . import details
from .home import lines, words

log = logging.getLogger("knockbot.memory")
YOU = "you"
TYPES = {"work": "Work", "project": "Projects", "goal": "Goals", "interest": "Interests", "person": "People", "place": "Places", "way": "How you like things"}
FULL = 500           # words of hard memory one bot may have
LINKED = 3           # soft memories that come along because they are connected to what fits
SENT = 20            # soft memories a bot is told at once
FITS = 0.2           # from here on, two texts are close in meaning
PASTED = 600         # characters. A longer message may be something you pasted, so nothing in it becomes "always"
ALWAYS = re.compile(r"\b(always|never(?!\s*mind)|from now on|every ?time|each time|whenever|going forward|by default|don'?t ever|remember)\b", re.I)
RESTS = 30 * 86400   # a soft memory unused this long is only told when it fits
ALIKE = 0.6          # from here on, two facts may say the same
ABOUT = 1500         # characters of About you
URL = re.compile(r"https?://[^\s<>\"'`]+[^\s<>\"'`.,;:!?)\]}]")
LATER = re.compile(r"\b(later|keep|save|bookmark|remind|hold on to|for now|someday)\b", re.I)


def key(name):
    """One thing, however it's written: KnockBot, Knock Bot, the knock-bot."""
    return re.sub(r"[\W_]+", "", re.sub(r"^(the|my|an?)\s+", "", name.strip().lower()))


def tidy(text, most=300):
    return " ".join(str(text or "").split())[:most].strip()


def lasting(words):
    """Whether you said it for good: always, never, remember."""
    return 0 < len(words) <= PASTED and bool(ALWAYS.search(words))


class Memory:
    def __init__(self, store, home, meaning):
        self.store, self.home, self.meaning, self.lock = store, Path(home), meaning, threading.RLock()
        self._bring_in()

    def _bring_in(self):
        """Memory used to be two text files per bot. Their lines become facts, once."""
        for folder in [self.home, *sorted((self.home / "bots").glob("*"))]:
            for kind in ("hard", "soft"):
                path = folder / "memory" / f"{kind}.md"
                if not path.is_file():
                    continue
                bot, count = None if folder == self.home else folder.name, 0
                for text in lines(path.read_text(encoding="utf-8", errors="replace")):
                    try:
                        count += bool(self.add(text, kind, who=bot and [bot], by="you"))
                    except ValueError:
                        count += bool(self.add(text, "soft", who=bot and [bot], by="you"))
                path.rename(path.with_suffix(".md.moved"))
                log.info("moved %s memories from a file bot=%s kind=%s", count, bot or "every", kind)

    # facts
    @staticmethod
    def _fact(r):
        return {**dict(r), "sure": bool(r["sure"]), "who": json.loads(r["who"]), **json.loads(r["data"])}

    def all(self):
        return [self._fact(r) for r in self.store._q("SELECT * FROM facts ORDER BY at, rowid")]

    def get(self, fid):
        rows = self.store._q("SELECT * FROM facts WHERE id=?", fid)
        return self._fact(rows[0]) if rows else None

    def _put(self, f):
        data = {"quote": f.get("quote", ""), "before": f.get("before", [])[-10:], "instead": f.get("instead", "")}
        self.store._q("INSERT OR REPLACE INTO facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", f["id"], f["text"], f["kind"], int(f["sure"]), json.dumps(f["who"]), f["start"], f["link"], f["target"],
                      f["by"], f["job"], f["at"], f["used"], f["last"], json.dumps(data))

    def _check(self, text):
        text = tidy(text)
        if not text:
            raise ValueError("Write something to remember.")
        if {d.kind for d in details.look(text, mine=self.store.get("mine", []))} & details.ALWAYS_ASK:
            raise ValueError("KnockBot doesn't keep passwords, card, bank or social security numbers in memory.")
        return text

    def hard_words(self, bot=None, leave=""):
        """Words of hard memory a bot reads. Without a bot: the one that reads the most."""
        hard = [f for f in self.all() if f["kind"] == "hard" and f["sure"] and f["id"] != leave]
        count = lambda b: sum(len(f["text"].split()) for f in hard if f["who"] is None or b in f["who"])
        return count(bot) if bot else max(count(b) for b in {"", *(b for f in hard for b in f["who"] or [])})

    def _room(self, text, who, leave=""):
        return max(self.hard_words(b, leave) for b in who) if who else self.hard_words(None, leave)

    def add(self, text, kind="soft", sure=True, who=None, start=YOU, link="", to="", type="", by="you", job=None, quote="", instead=""):
        """The new or improved fact, or None if it was known. instead: the id of a fact this one corrects."""
        text, link = self._check(text), tidy(link, 40)
        with self.lock:
            every = self.all()
            old = next((f for f in every if f["id"] == instead), None)
            twin = next((f for f in every if words(f["text"]) == words(text) and words(text) and (old is None or f["id"] != old["id"])), None)
            if old and words(old["text"]) == words(text):
                twin, old = old, None
            if kind == "hard" and sure and not (twin and twin["kind"] == "hard") and self._room(text, who, old["id"] if old else "") + len(text.split()) > FULL:
                if by == "you":
                    raise ValueError(f"Always true is full: bots read it before every step, so it holds {FULL} words. Shorten it, or move something to Picked up.")
                kind = "soft"
            if twin:  # known already, but this may say it more surely, or say where it belongs
                new = {"sure": twin["sure"] or sure, "kind": "hard" if kind == "hard" and sure else twin["kind"]}
                if to and not twin["target"]:
                    new |= {"start": self._thing(start), "link": link, "target": self._thing(to, type)}
                if all(twin[k] == v for k, v in new.items()):
                    return None
                self._put(twin | new)
                self._news(twin | new)
                return self.get(twin["id"])
            now = time.time()
            place = {"start": self._thing(start), "link": link, "target": self._thing(to, type) if to else None}
            if old and sure:
                f = old | {"text": text, "kind": kind if kind == "hard" else old["kind"], "sure": True, "at": now, "job": job, "by": by, "quote": quote, "before": old["before"] + [{k: old[k] for k in ("text", "start", "link", "target", "at", "kind", "sure", "job", "by", "quote")}]}
                f |= place if to else {}
            else:
                f = {"id": uuid.uuid4().hex[:12], "text": text, "kind": kind, "sure": sure, "who": who, **place, "by": by, "job": job, "at": now, "used": 0, "last": now, "quote": quote, "instead": old["id"] if old else ""}
            self._put(f)
            self._prune()
            self._news(f)
            return self.get(f["id"])

    def change(self, fid, **new):
        """Your edit: text, kind, who, or where it belongs."""
        with self.lock:
            f = self.get(fid)
            if not f:
                raise LookupError("That memory is gone.")
            was = dict(f)
            if "text" in new:
                new["text"] = self._check(new["text"])
                if new["text"] != f["text"]:
                    f["before"] = f["before"] + [{k: f[k] for k in ("text", "start", "link", "target", "at", "kind", "sure", "job", "by", "quote")}]
                    f |= {"text": new["text"], "at": time.time()}
            if "who" in new:
                f["who"] = new["who"]
            if "kind" in new:
                f["kind"] = new["kind"]
            if f["kind"] == "hard" and f["sure"] and (was["kind"] != "hard" or was["who"] != f["who"] or len(f["text"]) > len(was["text"])) and self._room(f["text"], f["who"], fid) + len(f["text"].split()) > FULL:
                raise ValueError(f"Always true is full: bots read it before every step, so it holds {FULL} words. Shorten it, or move something to Picked up.")
            if "to" in new:
                f |= {"start": self._thing(new.get("start") or YOU), "link": tidy(new.get("link"), 40), "target": self._thing(new["to"], new.get("type")) if tidy(new["to"]) else None}
                if f["start"] == f["target"]:
                    f["start"] = YOU
            self._put(f)
            self._prune()
            if {k: was[k] for k in ("text", "who")} != {k: f[k] for k in ("text", "who")}:
                self._news(f, was)
            return self.get(fid)

    def confirm(self, fid):
        """A guess you said yes to."""
        with self.lock:
            f = self.get(fid)
            if not f:
                raise LookupError("That memory is gone.")
            if f["kind"] == "hard" and self._room(f["text"], f["who"], fid) + len(f["text"].split()) > FULL:
                f["kind"] = "soft"
            old = self.get(f["instead"]) if f["instead"] else None
            if old:
                self._put(old | {k: f[k] for k in ("text", "start", "link", "target", "at", "job", "by", "quote")} | {"sure": True, "before": old["before"] + [{k: old[k] for k in ("text", "start", "link", "target", "at", "kind", "sure", "job", "by", "quote")}]})
                self.store._q("DELETE FROM facts WHERE id=?", fid)
            else:
                self._put(f | {"sure": True, "instead": "", "last": time.time()})
            self._prune()
            self._news(f | {"sure": True})
            return old["id"] if old else fid

    def undo(self, fid):
        """Back to what it said before, or gone if it's new."""
        with self.lock:
            f = self.get(fid)
            if not f:
                raise LookupError("That memory is gone.")
            if not f["before"]:
                return self.forget(fid)
            last = f["before"].pop()
            for end in ("start", "target"):  # what it pointed to may be gone by now
                if last[end] and last[end] != YOU and not self.store._q("SELECT 1 FROM things WHERE id=?", last[end]):
                    last[end] = YOU if end == "start" else None
            self._put(f | last)
            self._prune()
            self._news(f)

    def forget(self, fid):
        with self.lock:
            f = self.get(fid)
            if f:
                self.store._q("DELETE FROM facts WHERE id=?", fid)
                self._prune()
                self._news(f)
                if self.store.get("about_draft"):  # it may still say it
                    self.store.set("about_draft", None)

    def forget_all(self):
        with self.lock:
            for table in ("facts", "things"):
                self.store._q(f"DELETE FROM {table}")
            for k in ("about", "about_draft"):
                self.store.set(k, None)
            self.store.set("about_news", 0)

    def without_bot(self, bot):
        """A bot is gone. What only it could use is then for no bot, never suddenly for every bot."""
        with self.lock:
            for f in self.all():
                if f["who"] and bot in f["who"]:
                    self._put(f | {"who": [b for b in f["who"] if b != bot]})

    # things: what facts connect
    def things(self):
        return [{**dict(r), "also": json.loads(r["also"])} for r in self.store._q("SELECT * FROM things ORDER BY rowid")]

    def _thing(self, name, type=""):
        """The id of a thing, made if it's new."""
        name = tidy(name, 60)
        if not key(name) or name.lower() in ("you", "user", "the user", "me", "i"):
            return YOU
        every = self.things()
        found = next((t for t in every if t["id"] == name or key(name) in map(key, [t["name"], *t["also"]])), None)
        if found:
            return found["id"]
        tid = uuid.uuid4().hex[:12]
        self.store._q("INSERT INTO things VALUES(?,?,?,?)", tid, name, type if type in TYPES else "interest", "[]")
        return tid

    def change_thing(self, tid, name="", type="", same_as=""):
        """Rename it, sort it differently, or say it's the same as another one."""
        with self.lock:
            t = next((t for t in self.things() if t["id"] == tid), None)
            if not t:
                raise LookupError("That is gone.")
            name = tidy(name, 60)
            if name and key(name):
                twin = next((o for o in self.things() if o["id"] != tid and key(name) in map(key, [o["name"], *o["also"]])), None)
                same_as = same_as or (twin["id"] if twin else "")
            if same_as and same_as != tid:
                other = next((o for o in self.things() if o["id"] == same_as), None)
                if not other:
                    raise LookupError("That is gone.")
                self.store._q("UPDATE things SET also=? WHERE id=?", json.dumps(list(dict.fromkeys([*other["also"], t["name"], *t["also"]]))[:20]), same_as)
                for end in ("start", "target"):
                    self.store._q(f"UPDATE facts SET {end}=? WHERE {end}=?", same_as, tid)
                self.store._q("UPDATE facts SET start=? WHERE start=target", YOU)
                self.store._q("DELETE FROM things WHERE id=?", tid)
                return same_as
            also = [*t["also"], t["name"]] if name and key(name) != key(t["name"]) else t["also"]
            self.store._q("UPDATE things SET name=?, type=?, also=? WHERE id=?", name or t["name"], type if type in TYPES else t["type"], json.dumps(list(dict.fromkeys(also))[:20]), tid)
            return tid

    def _prune(self):
        self.store._q("DELETE FROM things WHERE id NOT IN (SELECT start FROM facts) AND id NOT IN (SELECT target FROM facts WHERE target IS NOT NULL)")

    def alike(self):
        """Pairs that may say the same, for you to merge."""
        facts, pairs, skip = self.all(), [], {tuple(p) for p in self.store.get("not_alike", [])}
        for i, a in enumerate(facts):
            for b in facts[i + 1:]:
                x, y = words(a["text"]), words(b["text"])
                if x and y and a["instead"] != b["id"] and b["instead"] != a["id"] and (a["id"], b["id"]) not in skip and len(x & y) / len(x | y) >= ALIKE:
                    pairs.append([a["id"], b["id"]])
        return pairs[:5]

    # what a bot is told
    def may_use(self, bot):
        return [f for f in self.all() if f["sure"] and (f["who"] is None or bot in f["who"])]

    def fit(self, text, asked):
        """How well a text fits what was asked: shared words count most, then meaning."""
        near, shared = self.meaning.near(text, asked), len(words(text) & words(asked))
        return shared + near if shared or near >= FITS else 0.0

    @staticmethod
    def rests(f, now):
        """Not used for a month: from then on only told when it fits."""
        return now - f["last"] >= RESTS

    def recall(self, bot, asked):
        """{"about", "hard": [texts], "soft": [facts], "fits": [ids]}

        Soft ones in this order: what fits the job, what those are connected to, and then the latest,
        because "a quick dinner" looks nothing like "allergic to nuts"."""
        usable, now = self.may_use(bot), time.time()
        names = {t["id"]: t["name"] for t in self.things()}
        soft = [f | {"fit": self.fit(" ".join([f["text"], names.get(f["target"], "")]), asked) if asked.strip() else 0} for f in usable if f["kind"] == "soft"]
        best = sorted((f for f in soft if f["fit"]), key=lambda f: -f["fit"])
        ends = {e for f in best[:5] for e in (f["start"], f["target"]) if e and e != YOU}
        linked = [f for f in soft if not f["fit"] and {f["start"], f["target"]} & ends][:LINKED]
        rest = sorted((f for f in soft if not f["fit"] and f not in linked and not self.rests(f, now)), key=lambda f: -f["at"])
        told = [*best, *linked, *rest][:SENT]
        return {"about": (self.store.get("about") or {}).get("text", ""), "hard": [f["text"] for f in usable if f["kind"] == "hard"], "soft": told,
                "fits": [f["id"] for f in told if f["fit"]][:6]}

    def helped(self, ids):
        for fid in ids:
            self.store._q("UPDATE facts SET used=used+1, last=? WHERE id=?", time.time(), fid)

    # About you: a short text every bot reads
    def _news(self, *facts):
        """Counts what changed since About you was written. Only facts every bot may use go in there."""
        if any(f["sure"] and f["who"] is None for f in facts):
            self.store.set("about_news", self.store.get("about_news", 0) + 1)

    def write_about(self, text):
        text = str(text).strip()
        if len(text) > ABOUT:
            raise ValueError(f"Keep it under {ABOUT:,} characters: every bot reads this before every step.")
        if text:
            self._check(text)
        self.store.set("about", {"text": text, "at": time.time()} if text else None)
        self.store.set("about_draft", None)
        self.store.set("about_news", 0)

    # the links you shared: address, when, and your words about it. Never opened, and not a memory
    def links(self):
        return [{**dict(r), "shares": json.loads(r["shares"])} for r in self.store._q("SELECT * FROM links ORDER BY at DESC")]

    def keep_links(self, text, job=None, later=None):
        """Every address in something you wrote, with the words around it."""
        found = list(dict.fromkeys(URL.findall(text)))[:20]
        why = tidy(URL.sub(" ", text), 400)
        with self.lock:
            for url in found:
                wait = bool(LATER.search(why)) if later is None else later
                old = next((x for x in self.links() if x["url"] == url), None)
                share = {"at": time.time(), "why": why, "job": job}
                if old:
                    if why and why != old["shares"][-1]["why"]:
                        self.store._q("UPDATE links SET at=?, shares=?, later=? WHERE id=?", share["at"], json.dumps([*old["shares"], share][-20:]), int(wait or old["later"]), old["id"])
                else:
                    self.store._q("INSERT INTO links VALUES(?,?,?,?,?)", uuid.uuid4().hex[:12], url, share["at"], int(wait), json.dumps([share]))
        return len(found)

    def change_link(self, lid, why=None, later=None):
        found = next((x for x in self.links() if x["id"] == lid), None)
        if not found:
            raise LookupError("That link is gone.")
        if why is not None:
            found["shares"][-1]["why"] = tidy(why, 400)
        self.store._q("UPDATE links SET shares=?, later=? WHERE id=?", json.dumps(found["shares"]), int(found["later"] if later is None else later), lid)

    def drop_link(self, lid):
        self.store._q("DELETE FROM links WHERE id=?", lid)

    def find_links(self, asked, day):
        """For a bot: the links that fit, or the latest. day: turns a time into words."""
        every = self.links()
        about = lambda x: " ".join([re.sub(r"[/._?=&#-]+", " ", urlsplit(x["url"]).netloc + urlsplit(x["url"]).path), *(s["why"] for s in x["shares"])])
        scored = [(self.fit(about(x), asked), x) for x in every] if asked.strip() else []
        best = [x for s, x in sorted(scored, key=lambda p: -p[0]) if s]
        rows = [f"{x['url']}\n  " + "\n  ".join(f"shared {day(s['at'])}" + (f", with the words: {s['why']}" if s["why"] else "") for s in x["shares"][-3:]) + ("\n  kept for later" if x["later"] else "") for x in (best or every)[:10]]
        lead = "" if best or not asked.strip() else "No link clearly fits that. The latest ones:\n"
        return lead + "\n".join(rows) if rows else "The user hasn't shared any links yet."
