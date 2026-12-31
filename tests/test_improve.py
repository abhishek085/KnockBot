import time

import pytest
from test_session import world  # noqa: F401  (the fixture)

from engine import details, improve, trial
from engine.brain import BrainError, new_id


def call(name, **args):
    return {"text": "", "calls": [{"id": new_id(), "name": name, "args": args}]}


@pytest.fixture
def lab(world, monkeypatch):  # noqa: F811
    """A model that suggests what the test says, does the job right only if it reads RIGHT, and a judge that looks for "good"."""
    class Lab:
        ideas, bot_runs, asked = [], 0, []

        def go(self):
            assert world.http.post("/api/improve").status_code == 200
            for _ in range(500):
                got = world.http.get("/api/improve").json()
                if not got["running"]:
                    return got
                time.sleep(0.01)
            raise AssertionError("still improving")

    lab = Lab()

    async def think(settings, system, history, tools, note=None):
        if system == improve.SYSTEM:
            lab.asked.append(history)
            step = lab.ideas.pop(0)
            if isinstance(step, Exception):
                raise step
            return step
        if system == trial.JUDGE:
            return call("verdict", met="BOT: good" in history[0]["text"], why="I looked")
        lab.bot_runs += 1
        return {"text": "good" if "RIGHT" in system or any("RIGHT" in t["description"] for t in tools) else "bad", "calls": []}

    monkeypatch.setattr(improve, "think", think)
    world.http.put("/api/bots/admin/file", json={"name": "instructions.md", "text": "Help."})
    world.store.set("brain", {"provider": "local", "url": "http://x", "model": "m"})
    lab.world = world
    return lab


def wrong(world, want="Say good"):  # noqa: F811
    world.say("bad", text="do it")
    message = world.http.get(f"/api/jobs/{world.job}").json()["messages"][-1]["id"]
    return world.http.post(f"/api/jobs/{world.job}/wrong", json={"message": message, "want": want})


FIX = dict(old="", new="RIGHT", why="It helps", want="Say good")


def test_a_change_that_helps_waits_for_your_yes(lab):
    world = lab.world  # noqa: F811
    assert wrong(world).status_code == 200
    lab.ideas = [call("suggest_edit", where="instructions", **FIX)]
    got = lab.go()
    idea = got["ideas"][0]
    assert (idea["status"], idea["before"], idea["after"], idea["diff"]) == ("open", 0, 3, [" Help.", "+RIGHT"]) and "case" not in idea
    read = lambda: world.http.get("/api/bots/admin").json()["instructions"]
    assert read() == "Help.\n" and world.http.get("/api/state").json()["ideas"] == 1
    assert world.http.post(f"/api/ideas/{idea['id']}", json={"act": "apply"}).status_code == 200
    assert read() == "Help.\nRIGHT\n" and world.http.post(f"/api/ideas/{idea['id']}", json={"act": "apply"}).status_code == 409
    v = world.http.get("/api/bots/admin").json()["versions"][0]
    world.http.post(f"/api/versions/{v['id']}/restore")
    assert read() == "Help.\n" and len(got["checks"]) == 1
    lab.ideas = []
    assert lab.go()["last"]["looked"] == 0  # handled once


def test_what_does_not_help_is_not_offered(lab):
    wrong(lab.world)
    lab.ideas = [call("suggest_edit", where="prompt", **{**FIX, "new": "useless"}), call("suggest_edit", where="tool:web_search", **{**FIX, "new": "useless"})]
    idea = lab.go()["ideas"][0]
    assert idea["status"] == "closed" and "didn't help" in idea["reason"] and lab.world.http.get("/api/state").json()["ideas"] == 0


def test_a_job_that_goes_right_anyway_needs_no_change(lab):
    lab.world.http.put("/api/bots/admin/file", json={"name": "instructions.md", "text": "RIGHT"})
    wrong(lab.world)
    lab.ideas = [call("suggest_edit", where="instructions", **{**FIX, "new": "more"})]
    idea = lab.go()["ideas"][0]
    assert idea["status"] == "closed" and "without any change" in idea["reason"] and lab.bot_runs == 3


def test_a_change_may_not_break_another_check(lab, monkeypatch):
    world = lab.world  # noqa: F811
    wrong(world, "old check")
    first = world.job
    lab.ideas = [call("nothing", why="fine")]
    lab.go()
    world.job = None
    wrong(world)

    async def score(ask_bot, ask, info, texts, tools, case, runs=3, say=None):
        changed = "RIGHT" in texts["instructions"]
        return (runs if changed != (case["job"] == first) else 0), ["no"]

    monkeypatch.setattr(improve, "score", score)
    lab.ideas = [call("suggest_edit", where="instructions", **FIX), call("nothing", why="x")]
    idea = lab.go()["ideas"][0]
    assert idea["status"] == "closed" and "old check" in idea["reason"]


def test_a_change_is_void_if_the_text_moved_on(lab):
    wrong(lab.world)
    lab.ideas = [call("suggest_edit", where="skill:greet", **{**FIX, "new": "# Greet RIGHT\n\nUse when: asked."})]
    idea = lab.go()["ideas"][0]
    assert idea["status"] == "open"
    lab.world.http.put("/api/bots/admin/file", json={"name": "skills/greet.md", "text": "mine"})
    r = lab.world.http.post(f"/api/ideas/{idea['id']}", json={"act": "apply"})
    assert r.status_code == 400 and "changed since" in r.json()["detail"]


def test_it_can_only_touch_texts(lab):
    imp = lab.world.app.state.improver
    for where in ("rules", "fixed", "tool:nope", "skill:../../x", "gate.py", "tool:../prompt", ""):
        with pytest.raises(ValueError):
            imp.edit("admin", {"where": where, "old": "", "new": "x"})
    with pytest.raises(ValueError):
        imp.edit("admin", {"where": "instructions", "old": "not there", "new": "x"})
    with pytest.raises(ValueError):
        imp.edit("admin", {"where": "prompt", "old": "", "new": "x" * 6000})


def test_bug_reports_leave_out_personal_details(lab):
    lab.world.store.set("mine", [{"id": "a", "label": "Full name", "value": "Jane Q Doe"}])
    wrong(lab.world)
    lab.ideas = [call("report_bug", title="Search fails", details="jane q. doe wrote to jane@doe.org")]
    idea = lab.go()["ideas"][0]
    assert idea["kind"] == "bug" and "Doe" not in idea["details"] and "doe.org" not in idea["details"] and "[Full name]" in idea["details"]
    assert details.hide("nothing here") == "nothing here"


def test_model_trouble_stop_and_the_spending_limit(lab):
    wrong(lab.world)
    lab.ideas = [BrainError("Couldn't reach the model.")]
    assert "reach the model" in lab.go()["last"]["end"]
    lab.world.store.set("cap", 1)
    lab.world.store.used("x", (1e6, 0), "m", 1, 2, 0, True)
    assert "spending limit" in lab.go()["last"]["end"]


def test_one_press_keeps_the_trace_and_words_can_follow(lab):
    world = lab.world  # noqa: F811
    world.say("bad", text="do it")
    last = lambda: world.http.get(f"/api/jobs/{world.job}").json()["messages"][-1]
    press = lambda: world.http.post(f"/api/jobs/{world.job}/wrong", json={"message": last()["id"]})
    first = press().json()["id"]
    assert press().json()["id"] == first and last()["wrong"] == {"id": first, "want": ""}
    lab.ideas = [call("nothing", why="Hard to say.")]
    got = lab.go()
    assert "next try" in got["ideas"][0]["reason"] and got["checks"][0]["tried"]
    world.http.patch(f"/api/checks/{first}", json={"want": "Say good"})
    lab.ideas = [call("suggest_edit", where="instructions", **FIX)]
    assert lab.go()["ideas"][0]["status"] == "open" and "Say good" in lab.asked[-1][0]["text"]
    world.http.delete(f"/api/checks/{first}")
    assert last()["wrong"] is None


def test_a_run_that_was_stopped_or_paused_can_be_marked(lab):
    world = lab.world  # noqa: F811
    world.say(BrainError("No model"))
    m = world.http.get(f"/api/jobs/{world.job}").json()["messages"][-1]
    assert m["role"] == "notice" and world.http.post(f"/api/jobs/{world.job}/wrong", json={"message": m["id"]}).status_code == 200
    assert world.http.post(f"/api/jobs/{world.job}/wrong", json={"message": 999}).status_code == 400


def test_a_workflows_run_is_kept_whole_and_the_step_at_fault_is_found(lab, monkeypatch):
    world = lab.world  # noqa: F811
    world.http.post("/api/bots", json={"name": "Second", "instructions": "Help too."})
    flow = {"name": "Two", "on": True, "start": {}, "steps": [{"bot": "admin", "do": "First"}, {"bot": "second", "do": "Then"}]}
    wid = world.http.put("/api/workflows/new", json=flow).json()["id"]
    world.script.extend(["one", "bad"])
    world.job = world.http.post(f"/api/workflows/{wid}/run").json()["id"]
    for _ in range(300):
        m = world.http.get(f"/api/jobs/{world.job}").json()["messages"]
        if m and m[-1]["text"].startswith("Done"):
            break
        time.sleep(0.01)
    world.settle()
    assert world.http.post(f"/api/jobs/{world.job}/wrong", json={"message": m[-1]["id"], "want": "Say good"}).status_code == 200
    kept = world.store.checks()[0]["data"]
    assert [s["bot"] for s in kept["steps"]] == ["admin", "second"] and all(s["messages"] for s in kept["steps"])
    before = improve.think

    async def think(settings, system, history, tools, note=None):
        return call("step", number=2) if system == improve.PICK else await before(settings, system, history, tools, note)

    monkeypatch.setattr(improve, "think", think)
    lab.ideas = [call("suggest_edit", where="instructions", **FIX)]
    got = lab.go()
    assert (got["ideas"][0]["bot"], got["ideas"][0]["status"]) == ("second", "open") and world.store.checks()[0]["bot"] == "second"
    world.http.delete(f"/api/jobs/{world.job}")
    assert world.http.get("/api/improve").json()["ideas"] == []


def test_signs_of_trouble():
    user, bot = lambda t: {"role": "user", "text": t}, {"role": "assistant", "text": "done", "calls": []}
    assert improve.turns([user("a"), bot]) == {}
    found = improve.turns([user("a"), bot, user("no, b"), {"role": "tool", "call": "x", "text": "The user said no. They added: cheaper"}, {"role": "notice", "text": "Paused after 60 steps, so it can't run forever."}])
    assert "no, b" in found[0][0] and len(found[2]) == 2


def test_work_you_sent_back_counts_for_the_bot_that_did_it(lab):
    world = lab.world  # noqa: F811
    flow = {"name": "Mail", "on": True, "start": {}, "steps": [{"bot": "admin", "do": "Write"}, {"ask_me": "Send this?"}]}
    wid = world.http.put("/api/workflows/new", json=flow).json()["id"]
    world.script.append("Draft one")
    world.job = world.http.post(f"/api/workflows/{wid}/run").json()["id"]
    for _ in range(300):
        if world.knocks():
            break
        time.sleep(0.01)
    world.answer("Draft two", answer="back", note="shorter please")
    for _ in range(300):
        if world.knocks():
            break
        time.sleep(0.01)
    world.answer(answer="yes")
    cases, _ = world.app.state.improver._cases()
    assert len(cases) == 1 and cases[0]["bot"] == "admin" and cases[0]["job"] != world.job and "shorter please" in cases[0]["signs"][0]


def test_deleting_a_job_takes_its_recording_along(lab):
    wrong(lab.world)
    lab.ideas = [call("suggest_edit", where="instructions", **FIX)]
    assert lab.go()["ideas"]
    lab.world.http.delete(f"/api/jobs/{lab.world.job}")
    got = lab.world.http.get("/api/improve").json()
    assert got["ideas"] == [] and got["checks"] == []


def test_practice_never_does_anything_real(world):  # noqa: F811
    c = lambda i, name, **args: {"id": i, "name": name, "args": args}
    messages = [{"role": "user", "text": "go"}, {"role": "assistant", "text": "", "calls": [c("1", "browser_navigate", url="https://www.a.com/"), c("2", "read_file", path="in.txt"), c("3", "web_search", query="blue fans")]},
                {"role": "tool", "call": "1", "text": "PAGE"}, {"role": "tool", "call": "2", "text": "INPUT"}, {"role": "tool", "call": "3", "text": "FOUND"}]
    p = trial.Practice(messages, [])
    assert p.step("browser_navigate", {"url": "http://a.com"}) == "PAGE" and p.step("browser_snapshot", {}) == "PAGE"
    assert "wasn't recorded" in p.step("browser_navigate", {"url": "https://b.com"}) and "wasn't recorded" in p.step("browser_click", {"target": "e1"})
    assert p.step("web_search", {"query": "quiet blue fans"}) == "FOUND" and p.step("read_file", {"path": "in.txt"}) == "INPUT"
    p.step("write_file", {"path": "out.txt", "text": "x"})
    assert p.new == {"out.txt": "x"} and p.step("read_file", {"path": "out.txt"}) == "x" and not list(world.shared.iterdir())
