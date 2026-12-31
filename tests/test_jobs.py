import sqlite3
import time

from test_session import FakeBrowser, world  # noqa: F401  (the fixture)

from engine import agent, app as app_module
from engine.store import Store, short_title

CLICK = ("browser_click", {"target": "e2"})


def jobs(world):  # noqa: F811
    return world.http.get("/api/state").json()["jobs"]


def test_jobs_have_their_own_chats(world):  # noqa: F811
    world.say(CLICK, text="First")
    first, world.job = world.job, None
    world.say("Hi", text="Second")  # one job's knock doesn't hold up another
    assert [(j["title"], j["mood"]) for j in jobs(world)] == [("Second", "idle"), ("First", "knock")]
    assert [m["text"] for m in world.http.get(f"/api/jobs/{world.job}").json()["messages"]] == ["Second", "Hi"]
    world.http.delete(f"/api/jobs/{first}")
    assert [j["title"] for j in jobs(world)] == ["Second"] and world.knocks() == []
    assert world.http.get(f"/api/jobs/{first}").status_code == 404 and not list(world.runner.frames.iterdir())


def test_jobs_have_their_own_browsers(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(agent, "OPEN_BROWSERS", 2)
    made = []

    class Closing(FakeBrowser):
        closed = False

        async def close(self):
            self.closed = True

    def new():
        made.append(Closing(""))
        return made[-1]

    world.runner.new_browser = new
    ids = []
    for steps in ((CLICK,), (("browser_find", {"text": "a"}), "ok"), (("browser_find", {"text": "a"}), "ok")):
        world.job = None
        world.say(*steps)
        ids.append(world.job)
    assert len(made) == 3 and [b.closed for b in made] == [False, True, False]  # the one waiting for you stays open
    assert list(world.runner.browsers) == [ids[0], ids[2]]


def test_a_site_allowed_for_one_job_is_not_for_another(world):  # noqa: F811
    go = ("browser_navigate", {"url": "https://new.example/"})
    world.say(go)
    world.answer(CLICK, answer="yes")  # still busy, so the site is still open
    world.job = None
    world.say(go)
    assert "new.example" in world.knocks()[-1]["title"]


def test_names_and_news(world, monkeypatch):  # noqa: F811
    async def name(settings, text, note=None):
        return "Desk fans"

    monkeypatch.setattr(agent, "name_job", name)
    world.say(("knock_to_tell", {"title": "Found it", "message": "x"}), "Done", text="Find me a quiet desk fan please")
    for _ in range(100):
        if jobs(world)[0]["title"] == "Desk fans":
            break
        time.sleep(0.01)
    assert jobs(world)[0]["title"] == "Desk fans" and jobs(world)[0]["news"] and len(world.knocks()) == 1
    world.http.post(f"/api/jobs/{world.job}/seen")
    assert not jobs(world)[0]["news"] and world.knocks() == []
    assert world.http.patch(f"/api/jobs/{world.job}", json={"title": "  My  fans "}).status_code == 200
    assert jobs(world)[0]["title"] == "My fans"
    assert short_title("word " * 40).endswith("…") and len(short_title("word " * 40)) < 50


def test_a_stopped_job_stays_stopped_after_a_restart(world):  # noqa: F811
    world.say(CLICK)
    world.http.post(f"/api/jobs/{world.job}/stop")
    with world.open():
        assert world.mood() == "idle"


def test_home_is_yours(world):  # noqa: F811
    bots = world.shared.parent / "home" / "bots"
    (bots / "admin" / "bot.yaml").write_text("name: Boss")
    (bots / "broken").mkdir()
    (bots / "broken" / "bot.yaml").write_text("name: [")
    assert [b["name"] for b in world.http.get("/api/state").json()["bots"]] == ["Boss"]
    with world.open():  # a restart doesn't put the shipped version back
        assert world.http.get("/api/state").json()["bots"][0]["name"] == "Boss"


def test_the_old_chat_becomes_a_job(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript("""CREATE TABLE messages(id INTEGER PRIMARY KEY, bot TEXT, data TEXT, at REAL);
        CREATE TABLE knocks(id TEXT PRIMARY KEY, bot TEXT, call TEXT UNIQUE, kind TEXT, status TEXT, data TEXT, answer TEXT, at REAL);
        CREATE TABLE sites(site TEXT PRIMARY KEY, always INTEGER);
        INSERT INTO messages VALUES(1, 'admin', '{"role": "user", "text": "Compare fans"}', 5);
        INSERT INTO knocks VALUES('k', 'admin', 'c', 'ask', 'open', '{"title": "Which?"}', NULL, 6);
        INSERT INTO sites VALUES('a.example', 1), ('b.example', 0);""")
    db.close()
    for _ in range(2):  # and opening it again changes nothing
        store = Store(tmp_path / "old.db")
        assert [(j["bot"], j["title"]) for j in store.jobs()] == [("admin", "Compare fans")]
        assert store.waiting(store.jobs()[0]["id"])["title"] == "Which?" and store.allowed() == [("a.example", "")]


def test_finding_models(world, monkeypatch):  # noqa: F811
    async def models(url, key):
        return ["m1", key]

    monkeypatch.setattr(app_module, "list_models", models)
    post = lambda **b: world.http.post("/api/brain/models", json=b)
    assert post(url="http://a.example/v1", key="k").json() == {"models": ["m1", "k"]} and post(url="ftp://x").status_code == 400
