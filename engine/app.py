"""KnockBot's web server: the UI, a small API for it, and nothing else."""
import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import details, gate
from . import app_bots, app_files, app_improve, app_memory
from .agent import Runner, pending
from .brain import PRESETS, BrainError, list_models, think
from .browser import Browser
from .dashboard import summary
from .home import Home
from .improve import Improver
from .learn import Learner
from .logs import setup_logging
from .meaning import Meaning
from .memory import Memory
from .search import Search
from .sites import Door, Sites, clean_site
from .store import Store, short_title
from .tools import Folder, about
from .workflows import Workflows, midnight, zone

log = logging.getLogger("knockbot.app")
HERE = Path(__file__).resolve().parent.parent
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; manifest-src 'self'; frame-ancestors 'none'")


def create_app(data=None, home=None, shared=None, browser_url=None, door_port=None):
    data = Path(data or os.environ.get("KNOCKBOT_DATA", HERE / "data"))
    frames = data / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    setup_logging(data)
    store = Store(data / "knockbot.db")
    os.chmod(data / "knockbot.db", 0o600)  # it holds your model key
    listeners = set()

    def changed():
        for q in listeners:
            if q.empty():
                q.put_nowait(1)

    door = Door(Sites(store))
    door_port = int(os.environ.get("KNOCKBOT_DOOR_PORT", "3128")) if door_port is None else door_port
    browser_url = browser_url or os.environ.get("KNOCKBOT_BROWSER", "http://browser:8931/mcp")
    home = Home(home or os.environ.get("KNOCKBOT_HOME", HERE / "home"), store, HERE / "bots")
    folder = Folder(shared or os.environ.get("KNOCKBOT_SHARED", HERE / "shared"), store)
    memory = Memory(store, home.root, Meaning(HERE / "words"))
    runner = Runner(store, lambda: Browser(browser_url), folder, home, frames, changed, door, memory, Search(os.environ.get("KNOCKBOT_SEARCH", "http://search:8080")))
    improver = Improver(store, home, runner, changed)
    learner = Learner(store, memory, runner, folder, changed)
    runner.after = learner.soon
    workflows = Workflows(home.root / "workflows", store, runner)
    started = time.time()
    naming = set()  # keeps the background naming tasks alive

    @asynccontextmanager
    async def life(app):
        await door.start(door_port)
        log.info("started bots=%s", ",".join(runner.bots()))
        for job in store.jobs():  # pick up anything a restart cut short
            history = store.messages(job["id"])
            if history and history[-1]["role"] != "notice" and not store.waiting(job["id"]) \
                    and (pending(history) or history[-1]["role"] != "assistant"):
                log.info("resuming job=%s after a restart", job["id"])
                runner.go(job["id"])
        clock = asyncio.create_task(workflows.keep_time())
        yield
        clock.cancel()
        await improver.stop()
        await learner.stop()
        await runner.close()
        await door.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.runner, app.state.door, app.state.workflows, app.state.improver = store, runner, door, workflows, improver
    app.state.memory, app.state.learner = memory, learner

    @app.middleware("http")
    async def only_you(request: Request, call_next):
        """Only a page opened at localhost may use this. That shuts out other websites,
        and also the bots' own browser, which can reach this server but not as localhost."""
        def refuse(why):
            log.warning("refused %s %s: %s", request.method, request.url.path, why)

        host = request.headers.get("host", "")
        if host.rsplit(":", 1)[0] not in ("localhost", "127.0.0.1"):
            refuse("wrong host")
            return JSONResponse({"detail": "Open KnockBot at http://localhost instead."}, 403)
        origin = request.headers.get("origin")
        if origin and origin != f"http://{host}":
            refuse("another website")
            return JSONResponse({"detail": "Not allowed."}, 403)
        if request.method not in ("GET", "HEAD") and request.headers.get("x-knockbot") != "1":
            refuse("missing header")
            return JSONResponse({"detail": "Not allowed."}, 403)
        began = time.monotonic()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("crashed %s %s", request.method, request.url.path)
            raise
        log.log(logging.DEBUG if request.method in ("GET", "HEAD") else logging.INFO, "%s %s %s %dms",
                request.method, request.url.path, response.status_code, (time.monotonic() - began) * 1000)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    app_files.add_routes(app, store, folder, home, runner.harness, changed)
    app_bots.add_routes(app, store, runner, home, workflows, improver, changed)
    app_improve.add_routes(app, store, runner, home, improver, changed)
    app_memory.add_routes(app, store, runner, folder, memory, learner, changed)

    def on(bot):
        if not runner.bots().get(bot, {}).get("on"):
            raise HTTPException(409, "This bot is switched off. Switch it on under Bots.")

    def need(job):
        found = store.job(job)
        if not found:
            raise HTTPException(404, "That job is gone.")
        return found

    def words(body):
        text = str(body.get("text", "")).strip()[:20_000]
        if not text:
            raise HTTPException(400, "Write something first.")
        return text

    def free(job):
        mood = runner.mood(job)
        if mood in ("knock", "work", "queue"):
            raise HTTPException(409, "Answer the knock first." if mood == "knock" else "It's still working on this.")

    def brain_view():
        def view(b):
            return {"name": b.get("name", ""), "provider": b.get("provider", ""), "url": b.get("url", ""), "model": b.get("model", ""),
                    "has_key": bool(b.get("key")), "price_in": b.get("price_in", 0), "price_out": b.get("price_out", 0)}
        return {**view(store.get("brain") or {}), "presets": PRESETS, "others": {k: view(b) for k, b in store.get("brains", {}).items()}}

    @app.get("/api/state")
    async def state():
        rules = {**gate.DEFAULTS, **store.get("rules", {})}
        jobs = [{**{k: j[k] for k in ("id", "bot", "title", "line", "at", "updated")}, "mood": runner.mood(j["id"]),
                 "workflow": (j["plan"] or {}).get("id"),
                 "news": j["updated"] > j["seen"]} for j in store.jobs() if not j["parent"]]
        return {"bots": [{k: b[k] for k in ("id", "name", "role", "color", "shape", "on", "brain")} for b in runner.bots().values()],
                "paused": bool(store.get("paused")), "cap": store.get("cap"), "tz": store.get("tz"), "spent": store.spent(midnight(store.get("tz"))),
                "jobs": jobs, "brain": brain_view(), "grants": store.grants(), "ideas": store.open_ideas(), "guesses": sum(not f["sure"] for f in memory.all()) + bool(store.get("about_draft")),
                "knocks": [{k: v for k, v in n.items() if k != "seen"} | {"root": store.root(n["job"]), "bot": (store.job(n["job"]) or {}).get("bot"), "picture": (frames / f"{n['id']}.jpg").exists()}
                           for n in store.knocks(status="open")],
                "rules": [{"key": k, "title": v[1], "about": v[2], "level": rules[k], "no_allow": k in gate.NO_ALLOW}
                          for k, v in gate.RULES.items()],
                "sites": sorted(door.sites.always),
                "mine": [{"id": m["id"], "label": m["label"], "shown": details.mask(details.kind_of(m["label"], m["value"]), m["value"])}
                         for m in store.get("mine", [])],
                "given": [{"site": s, "kinds": [details.KINDS.get(k, f"your {k}") for s2, k in store.given() if s2 == s]}
                          for s in dict.fromkeys(s for s, _ in store.given())]}

    @app.get("/api/dashboard")
    async def dashboard(today: float = 0):
        now = time.time()
        return await summary(store, runner, home, browser_url, data, started, today if now - 2 * 86400 < today <= now else now - 86400)

    @app.post("/api/jobs")
    async def new_job(body: dict):
        text, bots_now = words(body), runner.bots()
        bot = body.get("bot") or next((b for b in bots_now if bots_now[b]["on"]), next(iter(bots_now), None))
        if bot not in bots_now:
            raise HTTPException(404, "There is no such bot.")
        on(bot)
        job = store.new_job(bot, short_title(text))
        store.add(job, role="user", text=text)
        memory.keep_links(text, job)
        log.info("job started job=%s bot=%s", job, bot)
        runner.go(job)
        task = asyncio.create_task(runner.name(job, text))
        naming.add(task)
        task.add_done_callback(naming.discard)
        return {"ok": True, "id": job}

    @app.get("/api/jobs/{job}")
    async def one_job(job: str):
        info = need(job)
        knocks, marked, known = {k["call"]: k for k in store.knocks(job)}, store.marked(job), {f["id"]: f for f in memory.all()}
        messages = []
        for m in store.messages(job):
            if m["role"] == "tool":
                continue
            item = {"id": m["id"], "role": m["role"], "at": m["at"], "text": m["text"], "retry": m.get("retry", False), "minded": [known[f]["text"] for f in m.get("minded", []) if f in known], "steps": [], "wrong": marked.get(m["id"])}
            for c in m.get("calls", []):
                k = knocks.get(c["id"])
                child = store.job(store.child_for(c["id"])) if c["name"] == "hand_off" else None
                item["steps"].append({"tool": c["name"], "about": about(c), "child": child and {"id": child["id"], "bot": child["bot"], "title": child["title"],
                                                                                               "line": child["line"], "mood": runner.mood(child["id"])},
                                      "knock": k and {x: k.get(x) for x in ("id", "kind", "title", "detail", "status", "answer", "opens", "draft")}})
            messages.append(item)
        of = next((j for j in reversed(store.family(job)) if j in runner.browsers and (j == job or runner.mood(j) != "idle")), job)
        b = runner.browsers.get(of)  # its own browser, or the one of the bot that's busy for it
        return {"id": job, "bot": info["bot"], "title": info["title"], "parent": info["parent"], "workflow": (info["plan"] or {}).get("id"), "browser_of": of, "mood": runner.mood(job), "messages": messages,
                "learned": [{k: f[k] for k in ("id", "text", "kind", "sure")} | {"changed": bool(f["before"])} for f in known.values() if f["job"] == job],
                "files": [p for p, f in store.makers().items() if f["job"] in store.family(job) and folder.exists(p)],
                "sites": sorted(s for s, j in door.sites.once if j == store.root(job)),
                "browser": {"url": b.url, "title": b.title, "picture": b.frame is not None, "stopped": list(b.stopped)} if b else None}

    @app.patch("/api/jobs/{job}")
    async def rename(job: str, body: dict):
        need(job)
        title = " ".join(str(body.get("title", "")).split())[:80]
        if not title:
            raise HTTPException(400, "Give it a name.")
        store.rename(job, title)
        changed()
        return {"ok": True}

    @app.delete("/api/jobs/{job}")
    async def delete(job: str):
        need(job)
        await runner.forget(job)
        return {"ok": True}

    @app.post("/api/jobs/{job}/messages")
    async def say(job: str, body: dict):
        need(job)
        text = words(body)
        free(job)
        info = store.job(job)
        if info["plan"] or info["parent"]:
            raise HTTPException(409, "Start a new job to say something. This one follows its steps." if info["plan"] else "Say it in the job this belongs to.")
        on(info["bot"])
        left = pending(store.messages(job))
        for j in store.family(job)[1:] if left else []:
            store.add(j, role="notice", text="Stopped.")
        for call in left:  # it was paused halfway
            store.add(job, role="tool", call=call["id"], text="This was left unfinished. The user said something new instead.")
        store.add(job, role="user", text=text)
        memory.keep_links(text, job)
        runner.go(job)
        return {"ok": True}

    @app.post("/api/jobs/{job}/seen")
    async def seen(job: str):
        need(job)
        store.look(job)
        changed()
        return {"ok": True}

    @app.post("/api/jobs/{job}/stop")
    async def stop(job: str):
        need(job)
        await runner.stop(job)
        return {"ok": True}

    @app.post("/api/jobs/{job}/retry")
    async def retry(job: str):
        need(job)
        free(job)
        runner.carry_on(job)
        return {"ok": True}

    @app.get("/api/jobs/{job}/browser.jpg")
    async def picture(job: str):
        b = runner.browsers.get(job)
        if not b or not b.frame:
            raise HTTPException(404)
        return Response(b.frame, media_type="image/jpeg")

    @app.post("/api/knocks/{kid}")
    async def answer(kid: str, body: dict):
        k = store.get_knock(kid)
        if not k:
            raise HTTPException(404, "That knock is gone.")
        said, note = body.get("answer"), str(body.get("note", "")).strip()[:20_000]
        allowed = {"approve": ("yes", "always", "copy", "no"), "ask": ("text",), "tell": ("seen",), "review": ("yes", "back", "stop")}[k["kind"]]
        if said not in allowed or (said in ("text", "back") and not note) or (said == "copy" and not k.get("copy")) or (said == "always" and not (k.get("site") or k.get("opens") or k.get("keep")))\
                or (said == "always" and k.get("gives") and not k.get("keep")):
            raise HTTPException(400, "That isn't an answer to this knock.")
        if not store.answer(kid, {"answer": "yes" if said == "always" else said, "note": note}):
            raise HTTPException(409, "You already answered this one.")
        log.info("answered knock=%s job=%s kind=%s answer=%s", kid, k["job"], k["kind"], said)
        if said == "stop":
            await runner.stop(k["job"])
            return {"ok": True}
        if said in ("yes", "always"):
            for site in k.get("opens", []):
                door.sites.add(site, "" if said == "always" else store.root(k["job"]))
        if said == "always" and k["site"]:
            store.grant(k["site"])
        if said == "always" and k.get("keep"):
            for g in k["gives"]:
                store.give(k["gives_to"], g["kind"])
        if k["kind"] != "tell":
            runner.go(k["job"])
        changed()
        return {"ok": True}

    @app.put("/api/rules")
    async def rules(body: dict):
        try:
            store.set("rules", {**store.get("rules", {}), **gate.check_rules(body)})
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        log.info("rules changed %s", " ".join(f"{k}={v}" for k, v in body.items()))
        changed()
        return {"ok": True}

    @app.post("/api/sites")
    async def add_site(body: dict):
        try:
            site = clean_site(body.get("site", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))
        door.sites.add(site)
        log.info("site added site=%r", site)
        changed()
        return {"ok": True, "site": site}

    @app.delete("/api/sites/{site}")
    async def remove_site(site: str):
        door.sites.remove(site)
        log.info("site removed site=%r", site)
        changed()
        return {"ok": True}

    @app.post("/api/mine")
    async def add_mine(body: dict):
        label, value = (" ".join(str(body.get(k, "")).split()) for k in ("label", "value"))
        if not label or not value:
            raise HTTPException(400, "Fill in both boxes.")
        if len(label) > 40 or len(value) > 200:
            raise HTTPException(400, "That's too long. Use up to 40 letters for what it is and 200 for the detail.")
        if sum(c.isalnum() for c in value) < 3:
            raise HTTPException(400, "That's too short to recognise. Use at least 3 letters or digits.")
        kept = store.get("mine", [])
        if len(kept) >= 50:
            raise HTTPException(400, "The list is full.")
        store.set("mine", kept + [{"id": uuid.uuid4().hex[:8], "label": label, "value": value}])
        log.info("a personal detail was added")
        changed()
        return {"ok": True}

    @app.delete("/api/mine/{mid}")
    async def remove_mine(mid: str):
        store.set("mine", [m for m in store.get("mine", []) if m["id"] != mid])
        log.info("a personal detail was removed")
        changed()
        return {"ok": True}

    @app.delete("/api/given/{site}")
    async def take_back(site: str):
        store.take_back(site)
        log.info("details taken back site=%r", site)
        changed()
        return {"ok": True}

    @app.delete("/api/grants/{site}")
    async def revoke(site: str):
        store.revoke(site)
        log.info("grant removed site=%r", site)
        changed()
        return {"ok": True}

    @app.put("/api/brain")
    async def brain(body: dict):
        provider = body.get("provider")
        if provider not in PRESETS:
            raise HTTPException(400, "Choose a brain.")
        brains, which = store.get("brains", {}), body.get("id") or "main"
        if which not in ("main", "new", *brains):
            raise HTTPException(404, "That brain is gone.")
        old = brains.get(which, {}) if which != "main" else store.get("brain") or {}
        try:
            prices = {k: max(0.0, min(float(body.get(k) or 0), 10_000)) for k in ("price_in", "price_out")}
        except (TypeError, ValueError):
            raise HTTPException(400, "A price should be a number.")
        name = " ".join(str(body.get("name", "")).split())[:40]
        if which != "main" and not name:
            raise HTTPException(400, "Give this brain a name.")
        url = str(body.get("url") or PRESETS[provider]["url"]).strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "The address should start with http:// or https://")
        new = {"provider": provider, "url": url, "model": str(body.get("model", "")).strip(), "key": str(body.get("key", "")).strip(), "name": name, **prices}
        if not new["key"] and (old.get("provider"), old.get("url")) == (provider, url):
            new["key"] = old.get("key", "")  # a key is never sent to a different address
        if not new["model"]:
            raise HTTPException(400, "Which model should it use?")
        try:
            await think(new, "Reply with the single word: ready", [{"role": "user", "text": "Are you there?"}], [])
        except BrainError as e:
            raise HTTPException(400, str(e))
        tools = True
        try:  # some models chat well but can't use tools: better to learn that here
            reply = await think(new, "Use the tool you are given.", [{"role": "user", "text": "Call the tool ready."}], [
                {"name": "ready", "description": "Say you are ready.", "schema": {"type": "object", "properties": {}, "required": []}}])
            tools = bool(reply["calls"])
        except BrainError:
            tools = False
        if which == "main":
            store.set("brain", new)
        else:
            store.set("brains", {**brains, uuid.uuid4().hex[:8] if which == "new" else which: new})
        log.info("brain changed provider=%s model=%r tools=%s", provider, new["model"], tools)
        changed()
        return {"ok": True, "tools": tools}

    @app.delete("/api/brains/{which}")
    async def remove_brain(which: str):
        """Bots that used it go back to the main one."""
        store.set("brains", {k: v for k, v in store.get("brains", {}).items() if k != which})
        changed()
        return {"ok": True}

    @app.put("/api/settings")
    async def change_settings(body: dict):
        if "tz" in body:
            store.set("tz", zone(str(body["tz"])).key)
        if "learn" in body:
            store.set("learn", body["learn"] is True)
        if "cap" in body:
            try:
                store.set("cap", max(0.0, min(float(body["cap"] or 0), 100_000)) or None)
            except (TypeError, ValueError):
                raise HTTPException(400, "The limit should be a number.")
        changed()
        return {"ok": True}

    @app.post("/api/brain/models")
    async def models(body: dict):
        url = str(body.get("url", "")).strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "The address should start with http:// or https://")
        old = store.get("brain") or {}
        key = str(body.get("key", "")).strip() or (old.get("key", "") if old.get("url") == url else "")
        try:
            return {"models": await list_models(url, key)}
        except BrainError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/knocks/{kid}.jpg")
    async def knock_picture(kid: str):
        path = frames / f"{kid}.jpg"
        if not store.get_knock(kid) or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/jpeg")

    @app.get("/api/events")
    async def events():
        async def stream():
            q = asyncio.Queue()
            listeners.add(q)
            try:
                yield "data: {}\n\n"
                while True:
                    try:
                        await asyncio.wait_for(q.get(), 20)
                        yield f"data: {json.dumps({'changed': True})}\n\n"
                    except asyncio.TimeoutError:
                        yield ": still here\n\n"
            finally:
                listeners.discard(q)
        return StreamingResponse(stream(), media_type="text/event-stream")

    app.mount("/", StaticFiles(directory=HERE / "web", html=True))
    return app
