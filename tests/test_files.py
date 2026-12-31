import time

import pytest
from test_session import world  # noqa: F401  (the fixture)

from engine import papers


def tree(world):  # noqa: F811
    return {f["path"]: f for f in world.http.get("/api/files").json()["files"]}


def test_you_can_do_it_all_in_the_app(world):  # noqa: F811
    h = world.http
    assert h.post("/api/folder", json={"path": "Trips/Seattle"}).status_code == 200
    assert h.put("/api/file/Trips/packing.txt", json={"text": "socks"}).status_code == 200
    v = h.get("/api/file/Trips/packing.txt").json()
    assert v["kind"] == "text" and v["text"] == "socks"
    assert h.put("/api/file/Trips/packing.txt", json={"text": "x"}).status_code == 409  # it exists
    assert h.put("/api/file/Trips/packing.txt", json={"text": "socks, hat", "was": v["mark"]}).status_code == 200
    assert h.put("/api/file/Trips/packing.txt", json={"text": "lost", "was": v["mark"]}).status_code == 409  # it changed meanwhile
    v = h.get("/api/file/Trips/packing.txt").json()
    assert v["text"] == "socks, hat" and h.get(f"/api/versions/{v['versions'][0]['id']}").json()["text"] == "socks"
    assert h.post("/api/move", json={"path": "Trips", "to": "Travel"}).status_code == 200
    assert list(tree(world)) == ["Travel/packing.txt"] and [f["path"] for f in h.get("/api/files").json()["folders"]] == ["Travel", "Travel/Seattle"]
    assert h.get("/api/file/Travel/packing.txt").json()["versions"]  # its history came along
    h.delete("/api/file/Travel")
    assert tree(world) == {}
    gone = h.get("/api/deleted").json()["files"]
    assert [g["path"] for g in gone] == ["Travel/packing.txt"]
    h.post(f"/api/versions/{gone[0]['id']}/restore")
    assert h.get("/api/file/Travel/packing.txt").json()["text"] == "socks, hat"


def test_uploads(world):  # noqa: F811
    for _ in range(2):
        r = world.http.post("/api/upload/in/a.txt", content=b"one")
    assert r.json()["path"] == "in/a (2).txt" and len(tree(world)) == 2


@pytest.mark.parametrize("name", ["../x", "/../x", "a/../../x", ".hidden", "a/.b", "", "a\nb"])
def test_bad_names(world, name):  # noqa: F811
    assert world.http.post("/api/folder", json={"path": name}).status_code == 400
    assert world.http.post("/api/move", json={"path": name, "to": "ok"}).status_code in (400, 404)


def test_what_bots_may_do(world):  # noqa: F811
    (world.shared / "secret").mkdir()
    (world.shared / "secret" / "diary.txt").write_text("dear diary")
    (world.shared / "rules.txt").write_text("rules")
    assert world.http.put("/api/access/secret", json={"level": "hidden"}).status_code == 200
    world.http.put("/api/access/rules.txt", json={"level": "read"})
    world.say(("list_files", {}), ("read_file", {"path": "secret/diary.txt"}), ("read_file", {"path": "x/../secret/diary.txt"}), ("write_file", {"path": "secret/new.txt", "text": "x"}),
              ("move_file", {"path": "secret/diary.txt", "to": "mine.txt"}), ("move_file", {"path": "rules.txt", "to": "b.txt"}), ("write_file", {"path": "rules.txt", "text": "x"}),
              ("delete_file", {"path": "rules.txt"}), ("read_file", {"path": "rules.txt"}), "ok")
    r = world.results()
    assert "diary" not in r[0] and "rules.txt" in r[0] and "dear" not in "".join(r) and world.knocks() == [] and r[-1] == "rules"
    assert not (world.shared / "secret" / "new.txt").exists() and (world.shared / "rules.txt").read_text() == "rules"
    world.http.post("/api/move", json={"path": "secret", "to": "private"})
    assert tree(world)["private/diary.txt"]["level"] == "hidden"  # it stays hidden under a new name


def test_its_own_work_needs_no_knock_until_you_touch_it(world):  # noqa: F811
    save = lambda t: ("write_file", {"path": "a.txt", "text": t})
    world.say(save("one"), save("two"), "ok")
    assert world.knocks() == [] and (world.shared / "a.txt").read_text() == "two"
    import os
    (world.shared / "a.txt").write_text("mine now")
    os.utime(world.shared / "a.txt", (time.time() + 5, time.time() + 5))
    world.say(save("three"))
    assert "Replace a.txt" in world.knocks()[0]["title"] and (world.shared / "a.txt").read_text() == "mine now"


def test_moving_and_deleting_knock(world):  # noqa: F811
    (world.shared / "a.txt").write_text("one")
    world.say(("delete_file", {"path": "a.txt"}))
    assert (world.shared / "a.txt").exists() and "Delete a.txt" in world.knocks()[0]["title"]
    world.answer("ok", answer="yes")
    assert not (world.shared / "a.txt").exists() and len(world.http.get("/api/deleted").json()["files"]) == 1


def test_pdfs(world):  # noqa: F811
    text = "# Packing list\n\nFor **Lisbon**, in May.\n\n- [ ] socks\n- hat\n\n| Item | Count |\n|---|---|\n| socks | 4 |\n\n1. go\n" + "Long line. " * 400
    world.say(("make_pdf", {"path": "list.pdf", "markdown": text}), ("read_file", {"path": "list.pdf"}), ("make_pdf", {"path": "x.txt", "markdown": "a"}), "ok")
    assert "Packing list" in world.results()[1] and "socks" in world.results()[1] and ".pdf" in world.results()[2]
    v = world.http.get("/api/file/list.pdf").json()
    page = world.http.get("/api/page/list.pdf?n=1")
    assert v["kind"] == "pdf" and v["pages"] >= 2 and page.content[:4] == b"\x89PNG" and world.http.get("/api/page/list.pdf?n=99").status_code == 400
    (world.shared / "bad.pdf").write_bytes(b"%PDF-nonsense")
    assert world.http.get("/api/file/bad.pdf").json()["kind"] == "other"


@pytest.mark.parametrize("text", ["", "~~~", "| a |\n| b | c |", "[x](javascript:1) **un closed __ --", "日本 😀 ‘q’", "- " + "x" * 3000, "#" * 9])
def test_any_text_makes_a_pdf(text):
    assert papers.make_pdf(text)[:4] == b"%PDF"
