"""API routes for the memory: facts, the things they connect, About you, and the links you shared."""
import json
import logging
import time

from fastapi import HTTPException
from fastapi.responses import Response

from .agent import Paused
from .brain import BrainError
from .memory import ABOUT, FULL, TYPES, YOU, tidy

log = logging.getLogger("knockbot.memory")


def add_routes(app, store, runner, folder, memory, learner, changed):
    def told(work):
        try:
            return work()
        except ValueError as e:
            raise HTTPException(400, str(e))
        except LookupError as e:
            raise HTTPException(404, str(e.args[0]))

    def wanted(body):
        """The parts of a memory you may set."""
        new = {}
        if "text" in body:
            new["text"] = str(body["text"])
        if "kind" in body:
            if body["kind"] not in ("hard", "soft"):
                raise HTTPException(400, "Choose Always true or Picked up.")
            new["kind"] = body["kind"]
        if "who" in body:
            who = body["who"]
            if who is not None and (not isinstance(who, list) or any(b not in runner.bots() for b in who)):
                raise HTTPException(400, "Choose which bots may use it.")
            new["who"] = who
        if "to" in body:
            if tidy(body["to"]) and body.get("type") not in TYPES:
                raise HTTPException(400, "Say what kind of thing it is.")
            new |= {k: str(body.get(k) or "") for k in ("to", "type", "link", "start")}
        return new

    @app.get("/api/memory")
    def all_memory():
        now, titles = time.time(), {j["id"]: j["title"] for j in store.jobs()}
        facts = [{k: f[k] for k in ("id", "text", "kind", "sure", "who", "start", "link", "target", "by", "at", "used", "last", "quote", "instead")}
                 | {"before": [b["text"] for b in f["before"]], "job": f["job"] if f["job"] in titles else None, "title": titles.get(f["job"]), "rests": f["kind"] == "soft" and memory.rests(f, now)} for f in memory.all()]
        return {"facts": facts, "things": memory.things(), "types": TYPES, "alike": memory.alike(), "full": FULL, "words": {b: memory.hard_words(b) for b in runner.bots()},
                "about": store.get("about"), "draft": store.get("about_draft"), "news": store.get("about_news", 0), "about_most": ABOUT,
                "learn": learner.on(), "ready": bool(store.get("brain")), "busy": learner.words if learner.task else "", "last": learner.last,
                "unread": sum(1 for j in store.jobs() if not j["parent"] and not j["plan"] and store.get("learned", {}).get(j["id"]) is None), "meaning": bool(memory.meaning.table)}

    @app.post("/api/memory")
    def add_fact(body: dict):
        new = {"text": "", "kind": "soft", "who": None, **wanted(body)}
        new["start"] = new.get("start") or YOU
        fact = told(lambda: memory.add(**new))
        if not fact:
            raise HTTPException(400, "KnockBot already knows that.")
        changed()
        return {"ok": True, "id": fact["id"]}

    @app.post("/api/memory/start")
    def short_start(body: dict):
        """The first few facts, from a form. Each line or comma is one."""
        asks = {"name": ("way", "Name: {}", "is called"), "place": ("place", "Lives in {}", "lives in"), "work": ("work", "Works as: {}", "works as"),
                "goal": ("goal", "Goal: {}", "wants"), "project": ("project", "Working on {}", "works on"), "interest": ("interest", "Interested in {}", "likes"), "way": ("way", "{}", "prefers")}
        count = 0
        for k, (kind, text, link) in asks.items():
            value = str(body.get(k) or "")[:1000]
            for item in [value] if k in ("name", "place") else value.replace(";", "\n").replace(",", "\n").split("\n"):
                if tidy(item):
                    count += bool(told(lambda: memory.add(text.format(tidy(item, 200)), "hard" if k == "name" else "soft", link=link, to=tidy(item, 60), type="person" if k == "name" else kind)))
        changed()
        return {"ok": True, "saved": count}

    @app.post("/api/memory/learn")
    async def learn(body: dict):
        """From your earlier jobs, or from one file. What it finds waits for your yes."""
        if not store.get("brain"):
            raise HTTPException(400, "Choose a brain first, under Brain.")
        file = body.get("file")
        if file is not None:
            try:
                if not folder.path(str(file)).is_file():
                    raise ValueError
            except (ValueError, OSError):
                raise HTTPException(404, "That file is gone.")
        learner.start(file and str(file))
        changed()
        return {"ok": True}

    @app.delete("/api/memory/learn")
    async def stop_learning():
        await learner.stop()
        return {"ok": True}

    @app.post("/api/memory/about")
    async def draft():
        try:
            await learner.draft()
        except (BrainError, Paused) as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.put("/api/memory/about")
    def write_about(body: dict):
        told(lambda: memory.write_about(body.get("text", "")))
        log.info("about you saved")
        changed()
        return {"ok": True}

    @app.delete("/api/memory/about")
    def no_draft():
        store.set("about_draft", None)
        changed()
        return {"ok": True}

    @app.get("/api/memory/export")
    def export_memory():
        data = {"about": (store.get("about") or {}).get("text", ""), "facts": memory.all(), "things": memory.things(), "links": memory.links()}
        return Response(json.dumps(data, indent=2, ensure_ascii=False), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="knockbot-memory.json"'})

    @app.delete("/api/memory")
    async def forget_everything():
        await learner.stop()
        memory.forget_all()
        log.info("forgot everything")
        changed()
        return {"ok": True}

    @app.post("/api/memory/not-alike")
    def not_alike(body: dict):
        store.set("not_alike", [*store.get("not_alike", []), [str(x) for x in body.get("ids", [])][:2]][-200:])
        changed()
        return {"ok": True}

    @app.patch("/api/memory/{fid}")
    def change_fact(fid: str, body: dict):
        told(lambda: memory.change(fid, **wanted(body)))
        changed()
        return {"ok": True}

    @app.post("/api/memory/{fid}/{act}")
    def act_on(fid: str, act: str):
        """yes (a guess is right) or undo (back to what it was)"""
        if act not in ("yes", "undo"):
            raise HTTPException(404, "There is no such thing to do.")
        told(lambda: memory.confirm(fid) if act == "yes" else memory.undo(fid))
        changed()
        return {"ok": True}

    @app.delete("/api/memory/{fid}")
    def forget(fid: str):
        memory.forget(fid)
        changed()
        return {"ok": True}

    @app.patch("/api/things/{tid}")
    def change_thing(tid: str, body: dict):
        new = told(lambda: memory.change_thing(tid, **{k: str(body.get(k) or "") for k in ("name", "type", "same_as")}))
        changed()
        return {"ok": True, "id": new}

    # links
    @app.get("/api/links")
    def links():
        titles = {j["id"] for j in store.jobs()}
        return {"links": [x | {"later": bool(x["later"]), "shares": [s | {"job": s["job"] if s["job"] in titles else None} for s in x["shares"]]} for x in memory.links()]}

    @app.post("/api/links")
    def add_link(body: dict):
        url = str(body.get("url", "")).strip()
        url = url if "://" in url else f"https://{url}"
        if " " in url or "." not in url or not memory.keep_links(f"{url} {body.get('why', '')}", later=True):
            raise HTTPException(400, "Paste a web address, such as example.com/page.")
        changed()
        return {"ok": True}

    @app.patch("/api/links/{lid}")
    def change_link(lid: str, body: dict):
        told(lambda: memory.change_link(lid, body.get("why"), body.get("later")))
        changed()
        return {"ok": True}

    @app.delete("/api/links/{lid}")
    def drop_link(lid: str):
        memory.drop_link(lid)
        changed()
        return {"ok": True}
