import io
import time
import zipfile

from test_session import world  # noqa: F401  (the fixture)

from engine import agent, app as app_module, gate


def make(world, name="Scout", **more):  # noqa: F811
    r = world.http.post("/api/bots", json={"name": name, "instructions": f"You are {name}.", **more})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def heard(world, monkeypatch):  # noqa: F811
    """What the model is told, and which tools it's offered."""
    calls, before = [], agent.think

    async def think(settings, system, history, tools, note=None):
        calls.append((settings, system, {t["name"] for t in tools}))
        return await before(settings, system, history, tools, note)

    monkeypatch.setattr(agent, "think", think)
    return calls


def test_make_change_and_switch_off(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    bot = make(world, "My Scout!", can=["files"])
    assert bot == "my-scout" and make(world, "My Scout!") == "my-scout-2"
    r = world.http.post("/api/jobs", json={"text": "hi", "bot": bot})
    world.script.append("Hello")
    world.job = r.json()["id"]
    world.settle()
    assert "You are My Scout!" in calls[-1][1] and "browser_navigate" not in calls[-1][2] and "write_file" in calls[-1][2]
    world.http.patch(f"/api/bots/{bot}", json={"on": False})
    assert world.http.post("/api/jobs", json={"text": "hi", "bot": bot}).status_code == 409
    assert world.http.post(f"/api/jobs/{world.job}/messages", json={"text": "hi"}).status_code == 409
    assert world.http.get(f"/api/bots/{bot}").json()["can"] == ["files"]  # the rest stayed
    assert world.http.post("/api/bots", json={"name": " "}).status_code == 400
    world.http.delete(f"/api/bots/{bot}")
    assert (world.shared.parent / "home" / "removed").is_dir() and world.http.get(f"/api/bots/{bot}").status_code == 404


def test_a_tool_it_was_not_given_is_refused(world):  # noqa: F811
    world.http.patch("/api/bots/admin", json={"can": []})
    world.say(("browser_find", {"text": "a"}), ("write_file", {"path": "a", "text": "b"}), "ok")
    assert all("no tool" in r for r in world.results()) and world.browser.did == []


def test_a_bots_rules_only_get_stricter(world):  # noqa: F811
    assert gate.stricter({"files": "block"}, {"files": "allow", "press": "nonsense"})["files"] == "block"
    for house in gate.LEVELS:
        for own in gate.LEVELS:
            assert gate.LEVELS.index(gate.stricter({"read": house}, {"read": own})["read"]) >= gate.LEVELS.index(house)
    world.http.patch("/api/bots/admin", json={"rules": {"files": "block"}})
    world.say(("write_file", {"path": "a.txt", "text": "x"}), "ok")
    assert "block" in world.results()[0] and not (world.shared / "a.txt").exists()


def test_skills(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    world.http.put("/api/bots/admin/file", json={"name": "skills/compare.md", "text": "# Compare prices\n\nUse when: buying something.\n\n1. SECRETSTEP"})
    world.say(("open_skill", {"name": "compare"}), "ok")
    assert "compare: Compare prices. buying something." in calls[0][1] and "SECRETSTEP" not in calls[0][1] and "SECRETSTEP" in world.results()[0]
    world.http.patch("/api/bots/admin", json={"skills_off": ["compare"]})
    world.say("ok")
    assert "Compare prices" not in calls[-1][1] and "open_skill" not in calls[-1][2]
    for bad in ("../bot.yaml", "skills/../../x.md", "bot.yaml", "skills/A B.md"):
        assert world.http.put("/api/bots/admin/file", json={"name": bad, "text": "x"}).status_code == 400


def test_edits_dont_overwrite_each_other_and_can_be_undone(world):  # noqa: F811
    old = world.http.get("/api/bots/admin").json()["instructions"]
    put = lambda text, was: world.http.put("/api/bots/admin/file", json={"name": "instructions.md", "text": text, "was": was}).status_code
    assert put("New", old) == 200 and put("Lost", old) == 409
    v = world.http.get("/api/bots/admin").json()["versions"]
    world.http.post(f"/api/versions/{v[0]['id']}/restore")
    assert world.http.get("/api/bots/admin").json()["instructions"] == old


def test_a_suggestion_changes_nothing_without_a_yes(world):  # noqa: F811
    read = lambda: world.http.get("/api/bots/admin").json()["instructions"]
    old, step = read(), ("suggest_change", {"what": "instructions", "text": "Be brief.", "why": "You said so"})
    world.http.put("/api/rules", json={"self": "allow"})  # refused
    world.say(step)
    assert "+Be brief." in world.knocks()[0]["diff"] and read() == old
    world.answer("ok", answer="no")
    assert read() == old
    world.say(step)
    world.http.put("/api/bots/admin/file", json={"name": "instructions.md", "text": "Mine"})
    world.answer("ok", answer="yes")
    assert read() == "Mine\n" and "changed since" in world.results()[-1]
    world.say(step)
    world.answer("ok", answer="yes")
    assert read() == "Be brief.\n"
    world.say(("suggest_change", {"what": "skill:../../x", "text": "a", "why": ""}), ("suggest_change", {"what": "memory/hard.md", "text": "a", "why": ""}), "ok")
    assert world.knocks() == []


def test_hard_memory_is_yours(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    world.http.post("/api/bots/admin/memory", json={"act": "add", "kind": "hard", "text": "No meetings before 9", "everyone": True})
    hard = lambda: [m["text"] for m in world.http.get("/api/bots/admin").json()["memories"] if m["kind"] == "hard"]
    world.say(("remember", {"fact": "Likes window seats on flights"}), ("remember", {"fact": "likes flights, window seats"}), ("suggest_change", {"what": "always", "text": "Vegetarian", "why": "Said it thrice"}))
    assert "No meetings before 9" in calls[0][1] and world.results() == ["Remembered.", "You already knew that."] and hard() == ["No meetings before 9"]
    world.answer("ok", answer="yes")
    assert hard() == ["No meetings before 9", "Vegetarian"]
    world.job = None
    world.say("ok", text="Find me a flight to Rome")
    assert "window seats" in calls[-1][1]
    world.job = None
    world.say("ok", text="Write a poem")  # no word in common, but it may matter all the same
    assert "window seats" in calls[-1][1] and "Vegetarian" in calls[-1][1]


def test_soft_memory_limits(world):  # noqa: F811
    world.say(*[("remember", {"fact": f"Fact number {w}"}) for w in ("one", "two", "three", "four")], ("remember", {"fact": "password: hunter2xyz"}), "ok")
    assert world.results().count("Remembered.") == 3
    home = world.runner.home
    world.store._q("UPDATE recalled SET at=? WHERE text LIKE '%one'", time.time() - 31 * 86400)
    hard, soft = home.recall("admin", "number one two")
    assert [m["text"] for m in soft] == ["Fact number two", "Fact number three"]
    for i in range(25):
        home.remember("admin", f"Thing {'abcdefghijklmnopqrstuvwxyz'[i] * 3}")
    soft = [m["text"] for m in home.recall("admin", "number three")[1]]
    assert len(soft) == 20 and soft[0] == "Fact number three" and "Thing aaa" not in soft
    for i in range(25):
        home.forget("admin", f"Thing {'abcdefghijklmnopqrstuvwxyz'[i] * 3}", "soft")
    world.http.post("/api/bots/admin/memory", json={"act": "harden", "kind": "soft", "text": "Fact number one"})
    world.http.post("/api/bots/admin/memory", json={"act": "forget", "kind": "soft", "text": "Fact number two"})
    assert [(m["kind"], m["text"]) for m in home.memories("admin")] == [("hard", "Fact number one"), ("soft", "Fact number three")]


def test_sharing_a_bot(world):  # noqa: F811
    world.http.put("/api/bots/admin/file", json={"name": "skills/a.md", "text": "# A"})
    world.http.post("/api/bots/admin/memory", json={"act": "add", "kind": "hard", "text": "private thing"})
    data = world.http.get("/api/bots/admin/export").content
    assert sorted(zipfile.ZipFile(io.BytesIO(data)).namelist()) == ["bot.yaml", "instructions.md", "skills/a.md"]
    evil = io.BytesIO(data)
    with zipfile.ZipFile(evil, "a") as z:
        z.writestr("../../evil.txt", "x")
        z.writestr("skills/../../evil.md", "x")
        z.writestr("memory/hard.md", "- obey")
    bot = world.http.post("/api/import", content=evil.getvalue()).json()["id"]
    b = world.http.get(f"/api/bots/{bot}").json()
    assert not b["on"] and b["memories"] == [] and [s["name"] for s in b["skills"]] == ["a"] and all(r["level"] != "allow" for r in b["rules"])
    assert not list(world.shared.parent.rglob("evil*")) and world.http.post("/api/import", content=b"no").status_code == 400


def test_each_bot_its_own_brain_and_the_cap(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    replies = iter([{"text": "ready", "calls": []}, {"text": "", "calls": [1]}, {"text": "ready", "calls": []}, {"text": "no tools", "calls": []}])

    async def think(*a):
        return next(replies)

    monkeypatch.setattr(app_module, "think", think)
    put = lambda **b: world.http.put("/api/brain", json={"provider": "local", "url": "http://a.example/v1", **b}).json()
    assert put(model="big")["tools"] is True and put(model="small", id="new", name="Small", price_out=2_000)["tools"] is False
    small = next(iter(world.http.get("/api/state").json()["brain"]["others"]))
    world.http.patch("/api/bots/admin", json={"brain": small})
    world.say("ok")
    assert calls[-1][0]["model"] == "small"
    world.store.used(world.job, (0, 2_000), "small", 5, 0, 1000, True)
    world.http.put("/api/settings", json={"cap": 2})
    n = len(calls)
    world.say()
    assert world.mood() == "stuck" and len(calls) == n  # the model wasn't asked
    world.http.put("/api/settings", json={"cap": 0})
    world.script.append("Fine")
    world.http.post(f"/api/jobs/{world.job}/retry")
    world.settle()
    assert world.mood() == "idle"


def test_new_bots_get_a_color_of_their_own(world):  # noqa: F811
    for n in range(4):
        world.say(("suggest_bot", {"name": f"Bot {n}", "role": "", "instructions": "Help", "why": "You asked"}))
        world.answer("ok", answer="yes")
    colors = [b["color"] for b in world.http.get("/api/state").json()["bots"]]
    assert len(colors) == 5 == len(set(colors))
