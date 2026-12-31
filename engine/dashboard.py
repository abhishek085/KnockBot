"""Adds up what the dashboard shows. It only reads: nothing here changes a job, a file or a rule."""
import asyncio
import statistics
import time
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from .agent import AT_ONCE
from .tools import about

DAY = 86400
TYPES = {"Text": "txt md rtf log", "Tables": "csv tsv xlsx xls ods", "Documents": "pdf docx doc odt pptx key pages", "Pictures": "png jpg jpeg gif webp svg heic",
         "Web pages": "html htm", "Data": "json yaml yml xml toml", "Code": "py js ts css sh sql"}
TYPE_OF = {end: name for name, ends in TYPES.items() for end in ends.split()}
ACTIVE = ("knock", "work", "queue", "stuck")


def _step(messages):
    """The latest thing a job did or is doing."""
    call = next((m["calls"][-1] for m in reversed(messages) if m.get("calls")), None)
    return {"tool": call["name"], "about": about(call)} if call else None


def _job(store, job, mood):
    messages = store.messages(job["id"])
    knock = next((k for j in store.family(job["id"]) if (k := store.waiting(j))), {})
    return {"id": job["id"], "bot": job["bot"], "title": job["title"], "mood": mood, "step": _step(messages),
            "since": next((m["at"] for m in reversed(messages) if m["role"] == "user"), job["at"]),
            "knock": knock.get("title")}


async def _reachable(url):
    parts = urlsplit(url)
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(parts.hostname, parts.port or 80), 1)
        writer.close()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


async def summary(store, runner, home, browser_url, data, started, today):
    """today is when the day began where you are: the container's own clock doesn't know your time zone."""
    bots, jobs, makers = runner.bots(), store.jobs(), store.makers()
    titles, moods = {j["id"]: j["title"] for j in jobs}, {j["id"]: runner.mood(j["id"]) for j in jobs}
    files = []
    for path, info in await asyncio.to_thread(runner.folder.files):
        by = makers.get(path, {})
        end = PurePosixPath(path).suffix[1:].lower()
        files.append({"path": path, "type": TYPE_OF.get(end, "Other"), "size": info.st_size, "at": info.st_mtime,
                      "bot": by.get("bot"), "job": by.get("job") if by.get("job") in titles else None, "title": titles.get(by.get("job"))})
    files.sort(key=lambda f: -f["at"])
    can = {b: home.skills(b) for b in bots}
    team = []
    for b in bots:
        own = [j for j in jobs if j["bot"] == b]
        now = [moods[j["id"]] for j in own]
        team.append({"id": b, "mood": next((m for m in ACTIVE if m in now), "idle"), "jobs": len(own), "skills": len(can[b]),
                     "files": sum(f["bot"] == b for f in files), "last": max((j["updated"] for j in own), default=None)})
    knocks = store.knocks()
    said = [(k["kind"], (k["answer"] or {}).get("answer")) for k in knocks if k["status"] == "closed"]
    calls = store.usage(today)
    good = [c for c in calls if c["ok"]]
    counted = [c for c in good if c["tokens_in"] is not None or c["tokens_out"] is not None]
    last = store.last_use()
    return {
        "at_once": AT_ONCE,
        "active": [_job(store, j, moods[j["id"]]) for m in ACTIVE for j in jobs if not j["parent"] and moods[j["id"]] == m],
        "bots": team,
        "skills": sum(len(s) for s in can.values()),
        "files": files[:200], "file_count": len(files), "file_bytes": sum(f["size"] for f in files),
        "made": sum(bool(f["bot"]) for f in files),
        "types": sorted(({"type": t, "count": sum(f["type"] == t for f in files), "size": sum(f["size"] for f in files if f["type"] == t)}
                         for t in {f["type"] for f in files}), key=lambda t: (-t["size"], t["type"])),
        "job_count": sum(not j["parent"] for j in jobs), "started": [j["at"] for j in jobs if not j["parent"] and j["at"] >= today - 14 * DAY],
        "knocks": {"open": sum(k["status"] == "open" and k["kind"] != "tell" for k in knocks), "yes": said.count(("approve", "yes")),
                   "no": said.count(("approve", "no")), "answered": sum(k != "tell" and a not in ("yes", "no", "stopped") or k == "review" and a == "yes" for k, a in said), "told": sum(k["kind"] == "tell" for k in knocks)},
        "model": {"calls": len(calls), "cost": sum(c["cost"] or 0 for c in calls), "failed": len(calls) - len(good), "ms": round(statistics.median(c["ms"] for c in good)) if good else None,
                  "tokens_in": sum(c["tokens_in"] or 0 for c in counted) if counted else None,
                  "tokens_out": sum(c["tokens_out"] or 0 for c in counted) if counted else None,
                  "last": last and {"at": last["at"], "ok": bool(last["ok"])}},
        "system": {"browser": await _reachable(browser_url), "search": bool(runner.search) and await runner.search.ready(), "open_browsers": len(runner.browsers), "up_since": started,
                   "stored": sum(p.stat().st_size for p in Path(data).rglob("*") if p.is_file()), "now": time.time()},
    }
