"""API routes for files: the tree, the viewer and editor, uploads, old versions and what bots may do with each."""
import asyncio
import logging
import time
from pathlib import PurePosixPath

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response

from . import papers
from .tools import LEVELS

log = logging.getLogger("knockbot.files")
PICTURES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
MOST_SHOWN = 1_000_000    # bytes of text in the viewer
MOST_SENT = 200_000_000   # bytes in one upload


def add_routes(app, store, folder, home, harness, changed):
    def plain(work):
        """Runs a file operation; what goes wrong comes back in plain words."""
        try:
            return work()
        except ValueError as e:
            raise HTTPException(400, str(e))
        except OSError as e:
            log.warning("file operation failed: %s", type(e).__name__)
            raise HTTPException(400, f"That didn't work: {e.strerror or 'the disk refused it'}.")

    def need(name, folders=False):
        path = plain(lambda: folder.clean(name))
        if not path.is_file() and not (folders and path.is_dir()):
            raise HTTPException(404, "That isn't there any more.")
        return path

    @app.get("/api/files")
    def tree():
        access, makers = store.access(), store.makers()
        titles = {j["id"]: j["title"] for j in store.jobs()}
        files = []
        for path, info in folder.files():
            by = makers.get(path, {})
            files.append({"path": path, "size": info.st_size, "at": info.st_mtime, "bot": by.get("bot"), "job": by.get("job") if by.get("job") in titles else None,
                          "title": titles.get(by.get("job")), "level": folder.level(path, access)})
        return {"files": files, "folders": [{"path": f, "level": folder.level(f, access)} for f in folder.folders()]}

    @app.get("/api/file/{path:path}")
    def view(path: str):
        p = need(path)
        name, end, size = folder.inside(p), p.suffix[1:].lower(), p.stat().st_size
        out = {"path": name, "size": size, "own": store.access().get(name, "edit"), "level": folder.level(name), "versions": store.versions("files/" + name)}
        if end in PICTURES:
            return out | {"kind": "picture"}
        if end == "pdf":
            try:
                return out | {"kind": "pdf", "pages": papers.page_count(p)}
            except ValueError as e:
                return out | {"kind": "other", "why": str(e)}
        with p.open("rb") as f:
            data = f.read(MOST_SHOWN + 1)
        try:
            text = data[:MOST_SHOWN].decode("utf-8", "strict" if len(data) <= MOST_SHOWN else "ignore")
        except UnicodeDecodeError:
            text = None
        if text is None or "\0" in text:
            return out | {"kind": "other", "why": "KnockBot can't show this kind of file."}
        return out | {"kind": "text", "text": text, "cut": len(data) > MOST_SHOWN, "mark": folder.mark(data)}

    @app.put("/api/file/{path:path}")
    def save_file(path: str, body: dict):
        p, text, was = plain(lambda: folder.clean(path)), str(body.get("text", "")), body.get("was")
        if p.is_dir() or was is None and p.exists():
            raise HTTPException(409, "There's already something with that name.")
        if was is not None and (not p.is_file() or folder.mark(p.read_bytes()) != was):
            raise HTTPException(409, "This file changed while you were editing. Copy your text, open the file again, and add your changes.")
        plain(lambda: folder.save(p, text.encode(), "you"))
        log.info("file saved")
        changed()
        return {"ok": True, "path": folder.inside(p), "mark": folder.mark(text.encode())}

    @app.delete("/api/file/{path:path}")
    def delete_file(path: str):
        p = need(path, folders=True)
        plain(lambda: folder.delete(p, "you"))
        log.info("file deleted")
        changed()
        return {"ok": True}

    @app.post("/api/upload/{path:path}")
    async def upload(path: str, request: Request):
        p = plain(lambda: folder.free(folder.clean(path)))
        plain(lambda: p.parent.mkdir(parents=True, exist_ok=True))
        part, size = p.with_name(f".{time.time_ns()}.part"), 0
        try:
            with part.open("wb") as f:
                async for piece in request.stream():
                    size += len(piece)
                    if size > MOST_SENT:
                        raise HTTPException(413, "That file is too big. 200 MB at most.")
                    await asyncio.to_thread(f.write, piece)
            part.replace(p)
        except OSError as e:
            raise HTTPException(400, f"That didn't work: {e.strerror}.")
        finally:
            part.unlink(missing_ok=True)
        log.info("file added bytes=%s", size)
        changed()
        return {"ok": True, "path": folder.inside(p)}

    @app.post("/api/folder")
    def new_folder(body: dict):
        p = plain(lambda: folder.clean(body.get("path", "")))
        if p.exists():
            raise HTTPException(409, "There's already something with that name.")
        plain(lambda: p.mkdir(parents=True))
        changed()
        return {"ok": True, "path": folder.inside(p)}

    @app.post("/api/move")
    def move(body: dict):
        p, to = need(body.get("path", ""), folders=True), plain(lambda: folder.clean(body.get("to", "")))
        plain(lambda: folder.move(p, to))
        changed()
        return {"ok": True, "path": folder.inside(to)}

    @app.put("/api/access/{path:path}")
    def access(path: str, body: dict):
        p = need(path, folders=True)
        if body.get("level") not in LEVELS:
            raise HTTPException(400, "Choose what bots may do.")
        store.set_access(folder.inside(p), body["level"])
        log.info("access changed level=%s", body["level"])
        changed()
        return {"ok": True}

    @app.get("/api/download/{path:path}")
    def download(path: str):
        p = need(path)
        # always a download: a page a bot saved must not run here, next to the controls
        return FileResponse(p, media_type="application/octet-stream", filename=p.name)

    @app.get("/api/picture/{path:path}")
    def file_picture(path: str):
        p = need(path)
        if p.suffix[1:].lower() not in PICTURES:
            raise HTTPException(404)
        return FileResponse(p, media_type=PICTURES[p.suffix[1:].lower()])

    @app.get("/api/page/{path:path}")
    def pdf_page(path: str, n: int = 0):
        p = need(path)
        return Response(plain(lambda: papers.page_picture(p, n)), media_type="image/png")

    # old versions, of your files and of bots' own files
    @app.get("/api/versions/{vid}")
    def version(vid: int):
        v = store.version(vid)
        if not v:
            raise HTTPException(404, "That version is gone.")
        try:
            text = v["data"].decode()
        except UnicodeDecodeError:
            text = None
        return {"at": v["at"], "by": v["by"], "size": len(v["data"]), "text": text if text is None or len(text) <= MOST_SHOWN else None}

    @app.post("/api/versions/{vid}/restore")
    def restore(vid: int):
        v = store.version(vid)
        if not v:
            raise HTTPException(404, "That version is gone.")
        kind, _, rest = v["path"].partition("/")
        if kind == "files":
            p = plain(lambda: folder.clean(rest))
            plain(lambda: folder.save(p, v["data"], "you"))
        elif kind in ("bots", "everyone"):
            bot, _, name = rest.partition("/") if kind == "bots" else ("", "", rest)
            plain(lambda: home.write(bot, name, v["data"].decode()))
        elif kind == "harness":
            plain(lambda: harness.write(rest, v["data"].decode()))
        else:
            raise HTTPException(400, "That can't be brought back here.")
        log.info("version brought back")
        changed()
        return {"ok": True, "path": rest}

    @app.get("/api/deleted")
    def deleted():
        """The last version of each file that isn't in the folder any more."""
        return {"files": [{"id": v["id"], "path": v["path"][6:], "name": PurePosixPath(v["path"]).name, "at": v["at"], "size": v["size"], "by": v["by"]}
                          for v in store.last_versions("files/") if not folder.exists(v["path"][6:])][:50]}
