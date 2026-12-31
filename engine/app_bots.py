"""API routes for bots, their files and memory, workflows and the activity list."""
import logging
import time

from fastapi import HTTPException, Request
from fastapi.responses import Response

from . import gate
from .home import check_bot
from .workflows import next_due, zone

log = logging.getLogger("knockbot.bots")


def add_routes(app, store, runner, home, workflows, improver, changed):
    def need(bot):
        info = home.bots().get(bot)
        if not info:
            raise HTTPException(404, "That bot is gone.")
        return info

    def told(work):
        try:
            return work()
        except ValueError as e:
            raise HTTPException(400, str(e))

    def wanted(body):
        new = told(lambda: check_bot(body))
        if "rules" in body:
            if not isinstance(body["rules"], dict) or any(k not in gate.RULES or v not in gate.LEVELS for k, v in body["rules"].items()):
                raise HTTPException(400, "Unknown rule.")
            new["rules"] = {k: v for k, v in body["rules"].items() if v != "allow"}
        if "brain" in body:
            if body["brain"] != "main" and body["brain"] not in store.get("brains", {}):
                raise HTTPException(400, "Choose a brain.")
            new["brain"] = body["brain"]
        return new

    @app.get("/api/bots/{bot}")
    def one_bot(bot: str):
        info = need(bot)
        house = {**gate.DEFAULTS, **store.get("rules", {})}
        kept = lambda name: store.versions(home.key(bot, name))
        return {**info, "own_rules": info["rules"], "rules": [{"key": k, "title": v[1], "house": house[k], "level": gate.stricter(house, info["rules"])[k]} for k, v in gate.RULES.items()],
                "skills": [s | {"versions": kept(f"skills/{s['name']}.md")} for s in home.skills(bot)], "memories": home.memories(bot), "versions": kept("instructions.md"),
                "reads": sum(len(t.split()) for t in [info["instructions"], *(m["text"] for m in home.memories(bot) if m["kind"] == "hard")]),
                "jobs": sum(j["bot"] == bot for j in store.jobs())}

    @app.post("/api/bots")
    def new_bot(body: dict):
        new = wanted({"name": "", "role": "", "color": "#0f9f9a", "shape": "square", **body})
        bot = home.save_bot("", **new)
        home.write(bot, "instructions.md", str(body.get("instructions", "")).strip()[:20_000] + "\n")
        log.info("bot made bot=%s", bot)
        changed()
        return {"ok": True, "id": bot}

    @app.patch("/api/bots/{bot}")
    def change_bot(bot: str, body: dict):
        need(bot)
        new = wanted(body)
        home.save_bot(bot, **new)
        log.info("bot changed bot=%s what=%s", bot, ",".join(new))
        changed()
        return {"ok": True}

    @app.delete("/api/bots/{bot}")
    async def delete_bot(bot: str):
        need(bot)
        if len(home.bots()) == 1:
            raise HTTPException(400, "This is your only bot. Make another one first.")
        for j in store.jobs():
            if j["bot"] == bot and runner.mood(j["id"]) != "idle":
                await runner.stop(j["id"])
        home.remove_bot(bot)
        log.info("bot removed bot=%s", bot)
        changed()
        return {"ok": True}

    @app.put("/api/bots/{bot}/file")
    def save_own(bot: str, body: dict):
        need(bot)
        name, text = str(body.get("name", "")), str(body.get("text", ""))
        now = told(lambda: home.read(bot, name))
        if "was" in body and body["was"] != now:
            raise HTTPException(409, "This changed while you were editing. Copy your text, open it again, and add your changes.")
        if len(text) > 50_000:
            raise HTTPException(400, "That's too long.")
        told(lambda: home.write(bot, name, text.rstrip() + "\n"))
        log.info("bot file saved bot=%s", bot)
        changed()
        return {"ok": True}

    @app.delete("/api/bots/{bot}/skills/{name}")
    def delete_skill(bot: str, name: str):
        need(bot)
        told(lambda: home.delete(bot, f"skills/{name}.md"))
        changed()
        return {"ok": True}

    @app.post("/api/bots/{bot}/memory")
    def memory(bot: str, body: dict):
        """act: add, forget, harden (soft becomes hard) or refresh (a faded one counts again)"""
        need(bot)
        text, kind, act = " ".join(str(body.get("text", "")).split())[:500], body.get("kind"), body.get("act")
        owner = "" if body.get("everyone") else bot
        if not text or kind not in ("hard", "soft") or act not in ("add", "forget", "harden", "refresh"):
            raise HTTPException(400, "Write something to remember.")
        if act == "add" and not home.remember(owner, text, kind):
            raise HTTPException(400, "It already knows that.")
        if act == "refresh":
            store.recall(owner, text, 0)
        if act in ("forget", "harden"):
            home.forget(owner, text, kind)
        if act == "harden":
            home.remember(owner, text, "hard")
        changed()
        return {"ok": True}

    @app.get("/api/bots/{bot}/export")
    def export(bot: str):
        need(bot)
        return Response(home.pack(bot), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{bot}.zip"'})

    @app.post("/api/import")
    async def import_bot(request: Request):
        data = b""
        async for piece in request.stream():
            data += piece
            if len(data) > 2_000_000:
                raise HTTPException(413, "That's too big to be a bot.")
        bot = told(lambda: home.unpack(data, {k: "knock" for k in gate.RULES}))
        log.info("bot brought in bot=%s", bot)
        changed()
        return {"ok": True, "id": bot}

    # workflows
    @app.get("/api/workflows")
    def all_workflows():
        now, tz, out = time.time(), zone(store.get("tz")), []
        for wid, w in workflows.all().items():
            runs = workflows.runs(wid)
            out.append({**w, "id": wid, "next": next_due(w["start"], now, tz) if w["on"] and w["start"] and not store.get("paused") else None,
                        "runs": [{"id": j["id"], "at": j["at"], "mood": runner.mood(j["id"]), "stopped": store.last(j["id"]).get("role") == "notice"} for j in runs[:20]]})
        return {"workflows": out, "paused": bool(store.get("paused"))}

    @app.put("/api/workflows/{wid}")
    def save_workflow(wid: str, body: dict):
        if wid != "new" and wid not in workflows.all():
            raise HTTPException(404, "That workflow is gone.")
        wid = told(lambda: workflows.save("" if wid == "new" else wid, body))
        log.info("workflow saved id=%s", wid)
        changed()
        return {"ok": True, "id": wid}

    @app.delete("/api/workflows/{wid}")
    def delete_workflow(wid: str):
        if wid not in workflows.all():
            raise HTTPException(404, "That workflow is gone.")
        workflows.delete(wid)
        changed()
        return {"ok": True}

    @app.post("/api/workflows/{wid}/run")
    async def run_workflow(wid: str):
        if wid not in workflows.all():
            raise HTTPException(404, "That workflow is gone.")
        return {"ok": True, "id": told(lambda: workflows.start(wid))}

    @app.get("/api/jobs/{job}/plan")
    def as_plan(job: str):
        """A finished job as the draft of a workflow."""
        info = store.job(job)
        if not info:
            raise HTTPException(404, "That job is gone.")
        if info["plan"]:
            return info["plan"]
        asked = next((m["text"] for m in store.messages(job) if m["role"] == "user"), "")
        steps = [{"bot": c["bot"], "do": next((m["text"] for m in store.messages(c["id"]) if m["role"] == "user"), "")} for c in store.children(job)]
        return {"name": info["title"], "start": {}, "on": True, "steps": steps or [{"bot": info["bot"], "do": asked}]}

    # everything at once
    @app.post("/api/stop")
    async def stop_everything():
        store.set("paused", True)
        await improver.stop()
        stopped = await runner.stop_all()
        log.info("stopped everything jobs=%s", stopped)
        changed()
        return {"ok": True, "stopped": stopped}

    @app.delete("/api/stop")
    def go_again():
        """Schedules count again from now: what was missed during the pause doesn't run."""
        store.set("workflow_times", {k: time.time() for k in store.get("workflow_times", {})})
        store.set("paused", False)
        changed()
        return {"ok": True}

    @app.get("/api/activity")
    def activity(before: int | None = None):
        titles = {j["id"]: j["title"] for j in store.jobs()}
        return {"activity": [a | {"job": store.root(a["job"]) if a["job"] in titles else None, "in": titles.get(a["job"])} for a in store.activity(before)]}
