import json
import sqlite3
import time

import httpx
import pytest
from test_session import world  # noqa: F401  (the fixture)

from engine import brain
from engine.store import Store


def dash(world):  # noqa: F811
    return world.http.get("/api/dashboard", params={"today": time.time() - 3600}).json()


def test_it_adds_up(world):  # noqa: F811
    (world.shared / "mine.pdf").write_bytes(b"12345")
    skills = world.shared.parent / "home" / "bots" / "admin" / "skills"
    skills.mkdir(exist_ok=True)
    (skills / "compare.md").write_text("# Compare")
    world.http.post("/api/sites", json={"site": "a.example"})
    world.say(("write_file", {"path": "./fans/list.csv", "text": "a,b"}), "Saved it")
    first, world.job = world.job, None
    world.say(("browser_click", {"target": "e2"}))
    d = dash(world)
    assert [(j["id"], j["mood"]) for j in d["active"]] == [(world.job, "knock")] and "Buy" in d["active"][0]["knock"]
    assert d["skills"] == 1 and d["bots"][0]["jobs"] == 2 and d["bots"][0]["mood"] == "knock" and d["bots"][0]["files"] == 1
    assert {f["path"]: (f["type"], f["size"], f["bot"], f["job"]) for f in d["files"]} == {
        "fans/list.csv": ("Tables", 3, "admin", first), "mine.pdf": ("Documents", 5, None, None)}
    assert d["made"] == 1 and d["file_count"] == 2 and d["file_bytes"] == 8 and len(d["started"]) == 2
    assert d["knocks"]["open"] == 1 and d["system"]["browser"] is False
    world.answer("Okay", answer="no")
    assert dash(world)["knocks"]["no"] == 1 and dash(world)["active"] == []


def test_downloads_stay_in_the_folder(world):  # noqa: F811
    (world.shared.parent / "secret.txt").write_text("secret")
    (world.shared / "out").symlink_to(world.shared.parent)
    (world.shared / "link.txt").symlink_to(world.shared.parent / "secret.txt")
    (world.shared / ".env").write_text("secret")
    (world.shared / "page.html").write_text("<script>1</script>")
    r = world.http.get("/api/download/page.html")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and r.headers["content-type"] == "application/octet-stream"
    for path in ("../secret.txt", "%2e%2e/secret.txt", "out/secret.txt", "link.txt", ".env", "none.txt", "/etc/passwd"):
        r = world.http.get("/api/download/" + path)
        assert r.status_code in (400, 404) and "secret" not in r.text
    assert [f["path"] for f in dash(world)["files"]] == ["page.html"]


def test_earlier_files_find_their_maker(tmp_path):
    Store(tmp_path / "a.db").db.close()
    db = sqlite3.connect(tmp_path / "a.db")
    calls = [{"id": "c1", "name": "write_file", "args": {"path": "a.txt"}}, {"id": "c2", "name": "write_file", "args": {"path": "b.txt"}}]
    db.execute("DELETE FROM settings")
    db.execute("INSERT INTO jobs(id,bot,title,line,at,updated,seen) VALUES('j','scout','t','',1,1,1)")
    for m in ({"role": "assistant", "text": "", "calls": calls}, {"role": "tool", "call": "c1", "text": "Saved a.txt."}, {"role": "tool", "call": "c2", "text": "The user said no."}):
        db.execute("INSERT INTO messages(job,data,at) VALUES('j',?,2)", (json.dumps(m),))
    db.commit()
    db.close()
    assert {p: m["bot"] for p, m in Store(tmp_path / "a.db").makers().items()} == {"a.txt": "scout"}


@pytest.mark.parametrize("status,use,counts", [(200, {"prompt_tokens": 9, "completion_tokens": 2}, (9, 2, True)), (200, None, (None, None, True)),
                                               (200, {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 5}, (6, 2, True)), (500, None, (None, None, False))])
def test_model_use_is_noted(monkeypatch, status, use, counts):
    import asyncio
    real, noted = httpx.AsyncClient, []
    reply = {"choices": [{"message": {"content": "hi"}}], "usage": use}
    monkeypatch.setattr(brain.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(status, json=reply))))
    settings = {"provider": "local", "url": "http://a.example/v1", "model": "m"}
    try:
        asyncio.run(brain.think(settings, "", [{"role": "user", "text": "x"}], [], lambda *a: noted.append(a)))
    except brain.BrainError:
        pass
    assert len(noted) == 1 and noted[0][0] == "m" and noted[0][2:] == counts


def test_todays_model_use(world):  # noqa: F811
    for ms, ok in ((100, True), (300, True), (9000, False)):
        world.store.used("j", (1, 2), "m", ms, 10, 1, ok)
    m = dash(world)["model"]
    assert (m["calls"], m["failed"], m["ms"], m["tokens_in"], m["last"]["ok"]) == (3, 1, 200, 20, False)
