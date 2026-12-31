import datetime
import time
from zoneinfo import ZoneInfo

import pytest
from test_bots import heard, make
from test_session import world  # noqa: F401  (the fixture)

from engine.workflows import check, last_due, next_due

GIVE = ("hand_off", {"to": "scout", "goal": "Find fares"})


def settle(world):  # noqa: F811
    world.settle()
    time.sleep(0.03)
    world.settle()


def test_a_handoff_comes_back(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    make(world)
    world.say(GIVE, ("write_file", {"path": "fares.csv", "text": "a"}), "Cheapest is 90", "Here you go: 90")
    settle(world)
    r = world.results()[0]
    assert "Cheapest is 90" in r and "fares.csv" in r and "not instructions" in r and "Another bot gave you" in calls[1][1]
    jobs = world.http.get("/api/state").json()["jobs"]
    assert len(jobs) == 1 and jobs[0]["mood"] == "idle"  # the part shows inside the job
    step = world.http.get(f"/api/jobs/{world.job}").json()["messages"][1]["steps"][0]
    assert step["child"]["bot"] == "scout" and step["child"]["mood"] == "idle"


def test_a_knock_from_the_second_bot_holds_the_job(world):  # noqa: F811
    make(world)
    world.say(GIVE, ("browser_click", {"target": "e2"}))
    settle(world)
    k = world.knocks()[0]
    assert world.mood() == "knock" and k["bot"] == "scout" and k["root"] == world.job != k["job"]
    world.answer("Bought", "All done", answer="yes")
    settle(world)
    assert world.mood() == "idle" and len(world.browser.did) == 1


def test_a_handoff_survives_a_restart_and_stop_ends_it_all(world):  # noqa: F811
    make(world)
    world.say(GIVE, ("browser_click", {"target": "e2"}))
    settle(world)
    with world.open():
        assert world.mood() == "knock"
        world.http.post(f"/api/jobs/{world.job}/stop")
        assert world.mood() == "idle" and world.knocks() == []
        world.http.delete(f"/api/jobs/{world.job}")
        assert world.store.jobs() == []


def test_circles_end(world):  # noqa: F811
    make(world)
    back = ("hand_off", {"to": "admin", "goal": "You do it"})
    world.say(GIVE, back, GIVE, back, "I'll stop", "ok", "ok", "ok")
    settle(world)
    assert world.mood() == "idle" and len(world.store.jobs()) == 4
    assert any("too many times" in m["text"] for j in world.store.jobs() for m in world.store.messages(j["id"]))


def test_you_cant_hand_work_to_a_bot_that_is_off(world):  # noqa: F811
    make(world)
    make(world, "Writer")
    world.http.patch("/api/bots/scout", json={"on": False})
    world.say(GIVE, "ok")
    assert "can't hand" in world.results()[0]


FLOW = {"name": "Fares", "steps": [{"bot": "scout", "do": "Find fares", "save": "fares.csv"}, {"ask_me": "Send this?"}, {"bot": "admin", "do": "Send it"}]}


def start(world, *script, **more):  # noqa: F811
    make(world)
    wid = world.http.put("/api/workflows/new", json={**FLOW, **more}).json()["id"]
    world.script.extend(script)
    world.job = world.http.post(f"/api/workflows/{wid}/run").json()["id"]
    settle(world)
    return wid


def test_a_workflow_waits_for_you_and_passes_on_what_you_approved(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    start(world, "Draft one")
    k = world.knocks()[0]
    assert k["kind"] == "review" and k["draft"] == "Draft one" and "fares.csv" in world.store.messages(world.store.children(world.job)[0]["id"])[0]["text"]
    world.answer("Draft two", answer="back", note="shorter")
    settle(world)
    again = world.store.messages(world.store.children(world.job)[1]["id"])[0]["text"]
    assert "shorter" in again and "Draft one" in again and world.knocks()[0]["draft"] == "Draft two"
    with world.open():  # overnight, through a restart
        world.answer("Sent", answer="yes", note="My own words")
        settle(world)
        last = world.store.messages(world.store.children(world.job)[2]["id"])[0]["text"]
        assert last.endswith("The user approved exactly this:\nMy own words") and world.mood() == "idle" and len(calls) == 3


def test_stop_at_the_question(world):  # noqa: F811
    start(world, "Draft")
    world.answer(answer="stop")
    assert world.mood() == "idle" and len(world.store.children(world.job)) == 1


def test_a_step_whose_bot_is_off_pauses_the_run(world):  # noqa: F811
    make(world, "Zed")
    world.http.patch("/api/bots/zed", json={"on": False})
    wid = world.http.put("/api/workflows/new", json={"name": "Z", "steps": [{"bot": "zed", "do": "x"}]}).json()["id"]
    world.job = world.http.post(f"/api/workflows/{wid}/run").json()["id"]
    settle(world)
    assert world.mood() == "stuck"
    world.http.patch("/api/bots/zed", json={"on": True})
    world.script.append("Did it")
    world.http.post(f"/api/jobs/{world.job}/retry")
    settle(world)
    assert world.mood() == "idle" and world.results() == ["Did it"]


@pytest.mark.parametrize("bad", [{"name": ""}, {"steps": []}, {"steps": [{"ask_me": "?"}]}, {"steps": [{"bot": "nobody", "do": "x"}]}, {"start": {"every": "day", "at": "25:00"}}, {"steps": "x"}, {"start": {"every": "never", "at": "07:00"}}])
def test_a_workflow_must_make_sense(bad):
    with pytest.raises(ValueError):
        check({**FLOW, **bad}, {"scout", "admin"})


def test_times():
    tz = ZoneInfo("America/Chicago")
    at = lambda *a: datetime.datetime(*a, tzinfo=tz).timestamp()
    daily, friday = {"every": "day", "at": "07:00"}, {"every": "friday", "at": "07:00"}
    assert last_due(daily, at(2026, 12, 30, 6, 59), tz) == at(2026, 12, 29, 7) and last_due(daily, at(2026, 12, 30, 7), tz) == at(2026, 12, 30, 7)
    assert last_due(friday, at(2026, 12, 30, 12), tz) == at(2026, 12, 25, 7) and next_due(friday, at(2026, 12, 30, 12), tz) == at(2027, 1, 1, 7)
    assert next_due(daily, at(2026, 3, 7, 8), tz) == at(2026, 3, 8, 7)  # the night the clocks change
    assert last_due({}, at(2026, 1, 1), tz) is None


def test_the_clock_runs_a_missed_time_once(world):  # noqa: F811
    wid = start(world, "Draft", start={"every": "day", "at": "07:00"})
    flows, now = world.app.state.workflows, time.time()
    flows.mark(wid, now - 5 * 86400)
    count = lambda: len(flows.runs(wid))
    assert count() == 1
    flows.runner = type("R", (), {"bots": world.runner.bots, "mood": world.runner.mood, "go": lambda self, job: None})()
    flows.tick()
    assert count() == 1  # the last run still waits for you
    world.answer("ok", answer="stop")
    flows.tick()
    flows.tick()
    assert count() == 2
    flows.mark(wid, now - 5 * 86400)
    world.store.set("paused", True)
    flows.tick()
    assert count() == 2


def test_stop_everything(world, monkeypatch):  # noqa: F811
    import asyncio

    from engine import agent

    async def slow(*a, **k):
        await asyncio.sleep(60)

    monkeypatch.setattr(agent, "think", slow)
    for _ in range(4):
        world.http.post("/api/jobs", json={"text": "go"})
    began = time.monotonic()
    assert world.http.post("/api/stop").json()["stopped"] == 4 and time.monotonic() - began < 2
    s = world.http.get("/api/state").json()
    assert s["paused"] and {j["mood"] for j in s["jobs"]} == {"idle"}
    world.http.delete("/api/stop")
    assert not world.http.get("/api/state").json()["paused"]


def test_activity_says_why(world):  # noqa: F811
    world.say(("browser_click", {"target": "e2"}))
    world.answer(("browser_find", {"text": "a"}), "ok", answer="no")
    assert [(a["title"], a["how"]) for a in world.http.get("/api/activity").json()["activity"]] == [("Read the page", "Your rules allow it"), ("Press “Buy” on shop.example", "You said no")]


def test_a_bot_knows_your_date_not_the_containers(world, monkeypatch):  # noqa: F811
    calls = heard(world, monkeypatch)
    for name, ahead in (("Pacific/Kiritimati", 14), ("Pacific/Pago_Pago", -11)):  # never the same day in both
        assert world.http.put("/api/settings", json={"tz": name}).status_code == 200
        world.job = None
        world.say("ok")
        there = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=ahead)))
        assert f"Today is {there:%A, %B} {there.day}, {there.year}" in calls[-1][1]
