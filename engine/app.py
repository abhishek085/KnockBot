"""KnockBot's web server: the UI, a small API for it, and nothing else."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import gate
from .agent import Runner, pending
from .brain import PRESETS, BrainError, think
from .browser import Browser
from .store import Store
from .tools import Folder

HERE = Path(__file__).resolve().parent.parent
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def load_bots(folder):
    bots = {}
    for d in sorted(Path(folder).iterdir()):
        if (d / "bot.yaml").is_file():
            info = yaml.safe_load((d / "bot.yaml").read_text()) or {}
            bots[d.name] = {"id": d.name, "name": str(info.get("name", d.name)), "role": str(info.get("role", "")),
                            "color": str(info.get("color", "#6a5cff")), "shape": str(info.get("shape", "arch")),
                            "instructions": (d / "instructions.md").read_text() if (d / "instructions.md").is_file() else ""}
    return bots


def create_app(data=None, bots=None, shared=None, browser_url=None):
    data = Path(data or os.environ.get("KNOCKBOT_DATA", HERE / "data"))
    frames = data / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    store = Store(data / "knockbot.db")
    os.chmod(data / "knockbot.db", 0o600)  # it holds your model key
    listeners = set()

    def changed():
        for q in listeners:
            if q.empty():
                q.put_nowait(1)

    browser = Browser(browser_url or os.environ.get("KNOCKBOT_BROWSER", "http://browser:8931/mcp"))
    runner = Runner(store, browser, Folder(shared or os.environ.get("KNOCKBOT_SHARED", HERE / "shared")),
                    load_bots(bots or os.environ.get("KNOCKBOT_BOTS", HERE / "bots")), frames, changed)

    @asynccontextmanager
    async def life(app):
        for bot in runner.bots:  # pick up anything a restart cut short
            history = [m for m in store.messages(bot) if m["role"] != "notice"]
            if history and (pending(history) or history[-1]["role"] != "assistant") and not store.waiting(bot):
                runner.go(bot)
        yield
        for task in list(runner.tasks.values()):
            task.cancel()
        await browser.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store, app.state.runner, app.state.browser = store, runner, browser

    @app.middleware("http")
    async def only_you(request: Request, call_next):
        """Only a page opened at localhost may use this. That shuts out other websites,
        and also the bots' own browser, which can reach this server but not as localhost."""
        host = request.headers.get("host", "")
        if host.rsplit(":", 1)[0] not in ("localhost", "127.0.0.1"):
            return JSONResponse({"detail": "Open KnockBot at http://localhost instead."}, 403)
        origin = request.headers.get("origin")
        if origin and origin != f"http://{host}":
            return JSONResponse({"detail": "Not allowed."}, 403)
        if request.method not in ("GET", "HEAD") and request.headers.get("x-knockbot") != "1":
            return JSONResponse({"detail": "Not allowed."}, 403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def need(bot):
        if bot not in runner.bots:
            raise HTTPException(404, "There is no such bot.")

    def brain_view():
        b = store.get("brain") or {}
        return {"provider": b.get("provider", ""), "url": b.get("url", ""), "model": b.get("model", ""),
                "has_key": bool(b.get("key")), "presets": PRESETS}

    @app.get("/api/state")
    async def state():
        out = []
        for bot, info in runner.bots.items():
            waiting = store.waiting(bot)
            mood = "knock" if waiting else "work" if runner.running(bot) else "idle"
            out.append({**{k: info[k] for k in ("id", "name", "role", "color", "shape")}, "mood": mood})
        rules = {**gate.DEFAULTS, **store.get("rules", {})}
        return {"bots": out, "brain": brain_view(), "grants": store.grants(),
                "knocks": [{k: v for k, v in n.items() if k != "seen"} | {"picture": (frames / f"{n['id']}.jpg").exists()}
                           for n in store.knocks(status="open")],
                "rules": [{"key": k, "title": v[1], "about": v[2], "level": rules[k], "no_allow": k == "risky"}
                          for k, v in gate.RULES.items()],
                "browser": {"url": browser.url, "title": browser.title, "picture": browser.frame is not None}}

    @app.get("/api/bots/{bot}/messages")
    async def messages(bot: str):
        need(bot)
        knocks = {k["call"]: k for k in store.knocks(bot)}
        out = []
        for m in store.messages(bot):
            item = {"id": m["id"], "role": m["role"], "at": m["at"], "text": m["text"], "retry": m.get("retry", False)}
            if m["role"] == "tool":
                continue
            item["steps"] = []
            for c in m.get("calls", []):
                k = knocks.get(c["id"])
                args = c["args"] if isinstance(c["args"], dict) else {}
                item["steps"].append({"tool": c["name"], "about": str(args.get("url") or args.get("path") or args.get("text") or "")[:120],
                                      "knock": k and {x: k.get(x) for x in ("id", "kind", "title", "detail", "status", "answer")}})
            out.append(item)
        return out

    @app.post("/api/bots/{bot}/messages")
    async def say(bot: str, body: dict):
        need(bot)
        text = str(body.get("text", "")).strip()[:20_000]
        if not text:
            raise HTTPException(400, "Write something first.")
        busy = runner.busy()
        if busy:
            who = runner.bots[busy]["name"]
            raise HTTPException(409, f"{who} is waiting for your answer." if store.waiting(busy) else f"{who} is still working.")
        store.add(bot, role="user", text=text)
        runner.go(bot)
        return {"ok": True}

    @app.post("/api/bots/{bot}/stop")
    async def stop(bot: str):
        need(bot)
        await runner.stop(bot)
        return {"ok": True}

    @app.post("/api/bots/{bot}/retry")
    async def retry(bot: str):
        need(bot)
        if runner.busy():
            raise HTTPException(409, "A bot is still working.")
        runner.go(bot)
        return {"ok": True}

    @app.post("/api/bots/{bot}/clear")
    async def clear(bot: str):
        need(bot)
        await runner.stop(bot)
        for k in store.knocks(bot):
            (frames / f"{k['id']}.jpg").unlink(missing_ok=True)
        store.clear(bot)
        changed()
        return {"ok": True}

    @app.post("/api/knocks/{kid}")
    async def answer(kid: str, body: dict):
        k = store.get_knock(kid)
        if not k:
            raise HTTPException(404, "That knock is gone.")
        said, note = body.get("answer"), str(body.get("note", "")).strip()[:4000]
        allowed = {"approve": ("yes", "always", "no"), "ask": ("text",), "tell": ("seen",)}[k["kind"]]
        if said not in allowed or (said == "text" and not note) or (said == "always" and not k.get("site")):
            raise HTTPException(400, "That isn't an answer to this knock.")
        if not store.answer(kid, {"answer": "yes" if said == "always" else said, "note": note}):
            raise HTTPException(409, "You already answered this one.")
        if said == "always":
            store.grant(k["site"])
        if k["kind"] != "tell":
            runner.go(k["bot"])
        changed()
        return {"ok": True}

    @app.put("/api/rules")
    async def rules(body: dict):
        try:
            store.set("rules", {**store.get("rules", {}), **gate.check_rules(body)})
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        changed()
        return {"ok": True}

    @app.delete("/api/grants/{site}")
    async def revoke(site: str):
        store.revoke(site)
        changed()
        return {"ok": True}

    @app.put("/api/brain")
    async def brain(body: dict):
        provider = body.get("provider")
        if provider not in PRESETS:
            raise HTTPException(400, "Choose a brain.")
        old = store.get("brain") or {}
        url = str(body.get("url") or PRESETS[provider]["url"]).strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "The address should start with http:// or https://")
        new = {"provider": provider, "url": url, "model": str(body.get("model", "")).strip(), "key": str(body.get("key", "")).strip()}
        if not new["key"] and (old.get("provider"), old.get("url")) == (provider, url):
            new["key"] = old.get("key", "")  # a key is never sent to a different address
        if not new["model"]:
            raise HTTPException(400, "Which model should it use?")
        try:
            await think(new, "Reply with the single word: ready", [{"role": "user", "text": "Are you there?"}], [])
        except BrainError as e:
            raise HTTPException(400, str(e))
        store.set("brain", new)
        changed()
        return {"ok": True}

    @app.get("/api/browser.jpg")
    async def picture():
        if not browser.frame:
            raise HTTPException(404)
        return Response(browser.frame, media_type="image/jpeg")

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
