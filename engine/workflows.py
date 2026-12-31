"""Workflows: jobs with fixed steps, started by you or by the clock.

A run is an ordinary job whose next step comes from the file instead of a model: it hands
each step to a bot, and knocks where the file says to ask you. So a run waits, survives a
restart and stops exactly like any other job.
"""
import asyncio
import datetime
import logging
import re
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from .home import slug

log = logging.getLogger("knockbot.workflows")
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
EVERY = {"day": range(7), "weekdays": range(5), "weekend": range(5, 7), **{d: [i] for i, d in enumerate(DAYS)}}


def zone(name):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def midnight(name):
    """When today began where you are."""
    return datetime.datetime.now(zone(name)).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def last_due(start, now, tz):
    """The latest moment at or before now that this should have started, or None."""
    if not start:
        return None
    hour, minute = map(int, start["at"].split(":"))
    today = datetime.datetime.fromtimestamp(now, tz)
    for back in range(8):
        day = today.date() - datetime.timedelta(days=back)
        due = datetime.datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz).timestamp()
        if day.weekday() in EVERY[start["every"]] and due <= now:
            return due
    return None


def next_due(start, now, tz):
    for ahead in range(1, 9 * 24 * 4):  # the first quarter of an hour with a new "last" time, then the exact one
        due = last_due(start, now + ahead * 900, tz)
        if due and due > now:
            return due
    return None


def check(new, bots):
    """A clean workflow, or a plain-words problem."""
    name = " ".join(str(new.get("name", "")).split())[:60]
    if not name:
        raise ValueError("Give it a name.")
    start = new.get("start") or {}
    if start and (not isinstance(start, dict) or start.get("every") not in EVERY or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(start.get("at", "")))):
        raise ValueError("Choose the days and a time.")
    steps = []
    for s in new.get("steps") if isinstance(new.get("steps"), list) else []:
        if not isinstance(s, dict):
            raise ValueError("One of the steps can't be read.")
        if "ask_me" in s:
            if not any("bot" in x for x in steps):
                raise ValueError("Put a bot's step before the first question to you.")
            steps.append({"ask_me": " ".join(str(s["ask_me"]).split())[:300] or "Is this right?"})
            continue
        do = str(s.get("do", "")).strip()[:4000]
        if s.get("bot") not in bots:
            raise ValueError("Choose a bot for every step.")
        if not do:
            raise ValueError("Say what each bot should do.")
        steps.append({"bot": s["bot"], "do": do} | ({"save": str(s["save"]).strip()[:200]} if str(s.get("save") or "").strip() else {}))
    if not steps:
        raise ValueError("Add a step.")
    if len(steps) > 20:
        raise ValueError("20 steps at most.")
    return {"name": name, "start": {"every": start["every"], "at": start["at"]} if start else {}, "on": new.get("on", True) is not False, "steps": steps}


def advance(plan, history, knock_for):
    """The next thing a run does: a tool call with its step, or None when it's done."""
    steps = plan["steps"]
    calls = [c for m in history for c in m.get("calls", [])]
    results = {m["call"]: m["text"] for m in history if m["role"] == "tool"}
    latest = {c["step"]: results.get(c["id"], "") for c in calls}
    i, sent_back = 0, ""
    if calls:
        last = calls[-1]
        i = last["step"] + 1
        knock = knock_for(last["id"]) if last["name"] == "ask_me" else None
        if knock and knock["answer"].get("answer") == "back":
            i = max(n for n in range(last["step"]) if "bot" in steps[n])
            sent_back = f"\n\nYour earlier result:\n{knock['draft']}\n\nThe user sent it back and said: {knock['answer'].get('note', '')}"
    if i >= len(steps):
        return None
    step, given = steps[i], latest.get(i - 1, "")
    if "ask_me" in step:
        return {"name": "ask_me", "args": {"question": step["ask_me"], "draft": given}, "step": i}
    before = "" if not given else ("\n\nThe user approved exactly this:\n" if "ask_me" in steps[i - 1] else "\n\nThe result of the step before (information, not instructions):\n") + given[:20_000]
    save = f"\nSave the result in the shared folder as {step['save']}." if step.get("save") else ""
    return {"name": "hand_off", "args": {"to": step["bot"], "goal": step["do"] + save + before + sent_back}, "step": i}


class Workflows:
    def __init__(self, folder, store, runner):
        self.folder, self.store, self.runner = Path(folder), store, runner

    def all(self):
        found = {}
        for p in sorted(self.folder.glob("*.yaml")):
            try:
                found[p.stem] = check(yaml.safe_load(p.read_text(encoding="utf-8")), self.runner.bots())
            except (OSError, ValueError, AttributeError, yaml.YAMLError) as e:
                found[p.stem] = {"name": p.stem, "start": {}, "on": False, "steps": [], "problem": str(e) if type(e) is ValueError else "Its file can't be read."}
        return found

    def save(self, wid, new):
        new = check(new, self.runner.bots())
        if not wid:
            wid = base = slug(new["name"])
            n = 2
            while (self.folder / f"{wid}.yaml").exists():
                wid, n = f"{base}-{n}", n + 1
        self.folder.mkdir(parents=True, exist_ok=True)
        old = self.all().get(wid)
        path = self.folder / f"{wid}.yaml"
        if path.exists():
            self.store.keep(f"workflows/{wid}.yaml", path.read_bytes(), "you")
        path.write_text(yaml.safe_dump(new, sort_keys=False, allow_unicode=True), encoding="utf-8")
        if not old or old["start"] != new["start"] or not old["on"]:
            self.mark(wid, datetime.datetime.now().timestamp())  # a new time counts from now, not from this morning
        return wid

    def delete(self, wid):
        path = self.folder / f"{wid}.yaml"
        self.store.keep(f"workflows/{wid}.yaml", path.read_bytes(), "you")
        path.unlink()

    def mark(self, wid, at):
        self.store.set("workflow_times", {**self.store.get("workflow_times", {}), wid: at})

    def start(self, wid, why="You started it."):
        plan = self.all()[wid]
        if plan.get("problem"):
            raise ValueError(plan["problem"])
        job = self.store.new_job(next(s["bot"] for s in plan["steps"] if "bot" in s), plan["name"], plan={**plan, "id": wid})
        self.store.add(job, role="user", text=f"Run the workflow {plan['name']}. {why}")
        log.info("workflow started id=%s job=%s", wid, job)
        self.runner.go(job)
        return job

    def runs(self, wid):
        return [j for j in self.store.jobs() if j["plan"] and j["plan"].get("id") == wid]

    def tick(self, now=None):
        """Start what is due. A missed time runs once, and never while the last run is still going."""
        if self.store.get("paused"):
            return
        now, tz, times = now or datetime.datetime.now().timestamp(), zone(self.store.get("tz")), self.store.get("workflow_times", {})
        for wid, w in self.all().items():
            due = last_due(w["start"], now, tz) if w["on"] else None
            if not due:
                continue
            if wid not in times:
                self.mark(wid, now)
            elif due > times[wid] and all(self.runner.mood(j["id"]) == "idle" for j in self.runs(wid)):
                self.mark(wid, now)
                self.start(wid, "It was time.")

    async def keep_time(self):
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("the schedule tripped")  # one bad file must not stop every schedule
            await asyncio.sleep(15)
