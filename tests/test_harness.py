import httpx
import pytest
from test_bots import heard
from test_session import world  # noqa: F401  (the fixture)

from engine import harness, search
from engine.tools import TOOLS


def test_you_can_read_change_and_reset_what_every_bot_reads(world, monkeypatch):  # noqa: F811
    calls, http = heard(world, monkeypatch), world.http
    before = http.get("/api/harness").json()
    assert {t["name"] for t in before["tools"]} == {f"tools/{t['name']}.md" for t in TOOLS} and not before["prompt"]["edited"]
    assert http.put("/api/harness/prompt.md", json={"text": "SHORTER", "was": before["prompt"]["text"]}).status_code == 200
    assert http.put("/api/harness/prompt.md", json={"text": "lost", "was": before["prompt"]["text"]}).status_code == 409
    world.say("ok")
    assert "SHORTER" in calls[-1][1] and "Never type passwords" in calls[-1][1]  # the safety lines stay
    reads = http.get("/api/bots/admin/reads").json()
    assert reads["system"].split("\n\nThe user's latest jobs")[0] == calls[-1][1].split("\n\nThe user's latest jobs")[0] and {t["name"] for t in reads["tools"]} == calls[-1][2]
    v = http.get("/api/harness").json()["prompt"]["versions"][0]
    http.delete("/api/harness/prompt.md")
    assert http.get("/api/harness").json()["prompt"]["text"] == before["prompt"]["text"] and not (world.shared.parent / "home/harness/prompt.md").exists()
    http.post(f"/api/versions/{v['id']}/restore")
    for name, text in (("prompt.md", " "), ("prompt.md", "x" * 7000), ("../bots/admin/bot.yaml", "x"), ("tools/nope.md", "x")):
        assert http.put(f"/api/harness/{name}", json={"text": text}).status_code in (400, 404, 405)


def test_the_prompt_survives_braces():
    info = {"name": "{x}", "can": []}
    texts = {"instructions": "use {json}", "prompt": "{sites}", "hard": ["{a}"], "soft": [], "skills": [], "team": [], "latest": []}
    text = harness.compose(info, texts, "Monday", ["a.com"], handed=True, ending=True)
    assert "use {json}" in text and "allowed: a.com" in text and "only write to the user" in text


SKILL = {"what": "skill:tidy", "text": "# Tidy\n\nUse when: asked.", "why": "You said so"}


def test_a_bot_may_improve_its_own_skills(world):  # noqa: F811
    world.say(*[("suggest_change", {**SKILL, "text": SKILL["text"] + str(i)}) for i in range(4)])
    assert world.results() == ["The change is saved."] * 3 and world.knocks()[0]["title"].startswith("Change its skill")  # the fourth asks
    s = world.http.get("/api/bots/admin").json()["skills"][0]
    assert s["text"].strip().endswith("2") and len(s["versions"]) == 2


def test_a_skill_says_when_to_use_it(world):  # noqa: F811
    world.say(("suggest_change", {**SKILL, "text": "Make it rhyme"}), "ok")
    assert "Use when" in world.results()[0] and not world.http.get("/api/bots/admin").json()["skills"]


def test_not_after_the_web_and_not_if_you_said_never(world):  # noqa: F811
    world.say(("browser_find", {"text": "a"}), ("suggest_change", SKILL))
    assert world.knocks() and not world.http.get("/api/bots/admin").json()["skills"]
    world.answer("ok", answer="no")
    world.job = None
    world.http.put("/api/rules", json={"self": "block"})
    world.say(("suggest_change", SKILL), "ok")
    assert "block" in world.results()[0]


def test_an_earlier_jobs_file_can_be_kept_next_to_the_new_one(world):  # noqa: F811
    world.say(("write_file", {"path": "list.md", "text": "one\ntwo"}), "ok")
    world.job = None
    world.say(("write_file", {"path": "list.md", "text": "one\nthree"}))
    k = world.knocks()[0]
    assert k["copy"] == "list (2).md" and k["diff"] == [" one", "-two", "+three"]
    world.answer("ok", answer="copy")
    assert (world.shared / "list.md").read_text() == "one\ntwo" and (world.shared / "list (2).md").read_text() == "one\nthree" and "Saved list (2).md" in world.results()[0]
    world.job = None
    world.say(("write_file", {"path": "list.md", "text": "new"}))
    (world.shared / "list.md").write_text("I changed it")
    world.answer("ok", answer="yes")
    assert (world.shared / "list.md").read_text() == "I changed it" and "changed since" in world.results()[0]
    world.job = None
    world.say(("delete_file", {"path": "list.md"}))
    assert world.http.post(f"/api/knocks/{world.knocks()[-1]['id']}", json={"answer": "copy"}).status_code == 400


def test_a_search_with_personal_details_knocks_without_always(world, monkeypatch):  # noqa: F811
    asked = []

    async def find(query):
        asked.append(query)
        return "1. A page"

    monkeypatch.setattr(world.runner.search, "find", find)
    world.say(("web_search", {"query": "quiet fans"}), ("web_search", {"query": "who is jane@doe.org"}))
    k = world.knocks()[0]
    assert asked == ["quiet fans"] and "from_website" in world.results()[0] and "search engines" in k["title"] and not k["keep"]
    assert world.http.post(f"/api/knocks/{k['id']}", json={"answer": "always"}).status_code == 400
    world.answer("ok", answer="no")
    assert len(asked) == 1
    world.http.patch("/api/bots/admin", json={"can": ["files"]})
    world.say(("web_search", {"query": "x"}), "ok")
    assert "no tool" in world.results()[-1]


@pytest.mark.parametrize("status, body, want", [
    (200, {"results": [{"title": "A", "url": "https://a.com/x", "content": " long\n text "}, {"title": "B", "url": "http:///url?x"}, {"title": "C", "url": "javascript:x"}]}, "1. A\nhttps://a.com/x\nlong text"),
    (200, {"results": []}, "Nothing found. Try other words."), (200, {"results": [], "unresponsive_engines": [["x", "CAPTCHA"]]}, search.NOTHING), (500, {}, search.NOTHING), (200, [], search.NOTHING)])
def test_search_results_are_plain(monkeypatch, status, body, want):
    import asyncio
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body))))
    assert asyncio.run(search.Search("http://s").find("q")) == want
