"""API routes for Improve, its checks, and the shared guidance under Advanced."""
import logging

from fastapi import HTTPException

from .harness import FIXED, MOST, SHIPPED

log = logging.getLogger("knockbot.improve")


def add_routes(app, store, runner, home, improver, changed):
    harness = runner.harness

    def told(work):
        try:
            return work()
        except ValueError as e:
            raise HTTPException(400, str(e))

    def want(body):
        text = " ".join(str(body.get("want", "")).split())[:600]
        if not text:
            raise HTTPException(400, "Say what it should have done.")
        return text

    @app.get("/api/improve")
    def improve():
        brain, tried = store.get("brain") or {}, {i["check"] for i in store.ideas()}
        return {"running": improver.running, "words": improver.words, "last": store.get("improve_last"), "ready": bool(brain.get("model")),
                "ideas": [{k: i[k] for k in ("id", "job", "bot", "at", "status")} | {k: v for k, v in i["data"].items() if k not in ("case", "text", "was")} for i in store.ideas()],
                "checks": [{k: c[k] for k in ("id", "job", "bot", "at", "by", "title", "want")} | {"tried": c["by"] != "you" or c["id"] in tried} for c in store.checks()]}

    @app.post("/api/improve")
    async def start_improving():
        if not (store.get("brain") or {}).get("model"):
            raise HTTPException(400, "Choose a brain first, under Brain.")
        improver.start()
        return {"ok": True}

    @app.delete("/api/improve")
    async def stop_improving():
        await improver.stop()
        return {"ok": True}

    @app.post("/api/ideas/{idea}")
    def answer_idea(idea: str, body: dict):
        """act: apply or dismiss"""
        found = next((i for i in store.ideas() if i["id"] == idea), None)
        if not found:
            raise HTTPException(404, "That suggestion is gone.")
        if found["status"] != "open":
            raise HTTPException(409, "You already answered this one.")
        if body.get("act") == "apply" and found["data"]["kind"] == "change":
            if found["bot"] not in home.bots():
                raise HTTPException(404, "That bot is gone.")
            told(lambda: improver.apply(found))
        elif body.get("act") == "dismiss":
            store.close_idea(idea, "dismissed")
        else:
            raise HTTPException(400, "That isn't an answer to this suggestion.")
        changed()
        return {"ok": True}

    @app.post("/api/jobs/{job}/wrong")
    def mark_wrong(job: str, body: dict):
        """Your thumbs down. The job's whole trace becomes a case; saying what it should have done can wait."""
        if not store.job(job):
            raise HTTPException(404, "That job is gone.")
        if runner.mood(job) not in ("idle", "stuck"):
            raise HTTPException(409, "Wait until it's done, or stop it first.")
        check = told(lambda: improver.mark(job, body.get("message"), want(body) if body.get("want") else ""))
        changed()
        return {"ok": True, "id": check}

    @app.patch("/api/checks/{check}")
    def change_check(check: str, body: dict):
        store.change_check(check, want(body))
        changed()
        return {"ok": True}

    @app.delete("/api/checks/{check}")
    def delete_check(check: str):
        store.drop_check(check)
        changed()
        return {"ok": True}

    # what bots read
    @app.get("/api/harness")
    def shared_guidance():
        def view(name):
            return {"name": name, "text": harness.read(name), "edited": harness.edited(name), "versions": store.versions(harness.key(name))}
        return {"prompt": view("prompt.md"), "tools": [view(n) for n in SHIPPED if n.startswith("tools/")], "most": MOST,
                "fixed": [r[2:] for r in FIXED.replace("{reach}", "You have a headless browser and one shared folder, nothing else.").replace("{sites}", "your site list").split("\n")]}

    @app.put("/api/harness/{name:path}")
    def save_guidance(name: str, body: dict):
        if "was" in body and body["was"] != told(lambda: harness.read(name)):
            raise HTTPException(409, "This changed while you were editing. Copy your text, open it again, and add your changes.")
        told(lambda: harness.write(name, str(body.get("text", ""))))
        changed()
        return {"ok": True}

    @app.delete("/api/harness/{name:path}")
    def original_guidance(name: str):
        """Back to the text KnockBot came with."""
        told(lambda: harness.write(name, SHIPPED.get(name, "")))
        changed()
        return {"ok": True}

    @app.get("/api/bots/{bot}/reads")
    def what_a_bot_reads(bot: str):
        info = home.bots().get(bot)
        if not info:
            raise HTTPException(404, "That bot is gone.")
        return runner.reads(info)
