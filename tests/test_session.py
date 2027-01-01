import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from engine import agent, app as app_module, learn
from engine.brain import BrainError, to_claude, to_openai
from engine.browser import Browser, readable
from engine.tools import check_args

BUTTON = '- Page URL: https://shop.example/\n- button "Show more" [ref=e1]\n- button "Buy" [ref=e2]'


class FakeBrowser:
    def __init__(self, url):
        self.url, self.title, self.snapshot, self.frame = "https://shop.example/", "Shop", BUTTON, b"jpeg"
        self.did = []

    async def act(self, name, args):
        if name != "browser_snapshot":
            self.did.append((name, args))
        return self.snapshot

    async def close(self):
        pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    """KnockBot with a scripted model and a pretend browser."""
    script = []

    async def think(settings, system, history, tools, note=None):
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, str):
            return {"text": step, "calls": []}
        calls = step if isinstance(step, list) else [step]  # a list: several calls in one step
        return {"text": "", "calls": [{"id": f"c{time.monotonic_ns()}-{n}", "name": name, "args": args} for n, (name, args) in enumerate(calls)]}

    monkeypatch.setattr(agent, "think", think)
    async def no_name(settings, text, note=None):
        return None

    monkeypatch.setattr(agent, "name_job", no_name)
    async def nothing(*a, **k):
        return {"text": "", "calls": []}

    monkeypatch.setattr(learn, "think", nothing)
    browser = FakeBrowser("")
    monkeypatch.setattr(app_module, "Browser", lambda url: browser)
    (tmp_path / "shared").mkdir()

    class World:
        shared = tmp_path / "shared"
        job = None

        def open(self):
            app = app_module.create_app(data=tmp_path / "data", home=tmp_path / "home", shared=self.shared, door_port=0)
            self.app = app
            self.store, self.runner, self.door = app.state.store, app.state.runner, app.state.door
            self.browser = browser
            self.http = TestClient(app, base_url="http://localhost:8000", headers={"X-KnockBot": "1"})
            return self.http

        def say(self, *steps, text="go"):
            script.extend(steps)
            r = self.http.post(f"/api/jobs/{self.job}/messages" if self.job else "/api/jobs", json={"text": text})
            assert r.status_code == 200
            self.job = self.job or r.json()["id"]
            self.settle()

        def settle(self):
            for _ in range(300):
                if self.mood() not in ("work", "queue"):
                    return
                time.sleep(0.01)
            raise AssertionError("still working")

        def mood(self):
            return next(j["mood"] for j in self.http.get("/api/state").json()["jobs"] if j["id"] == self.job)

        def knocks(self):
            return self.http.get("/api/state").json()["knocks"]

        def answer(self, *steps, **body):
            script.extend(steps)
            r = self.http.post(f"/api/knocks/{self.knocks()[-1]['id']}", json=body)
            self.settle()
            return r

        def results(self):
            return [m["text"] for m in self.store.messages(self.job) if m["role"] == "tool"]

    w = World()
    w.script = script
    with w.open():
        yield w


def test_yes_means_once(world):
    world.say(("browser_click", {"target": "e2"}))
    k = world.knocks()[0]
    assert k["kind"] == "approve" and "Buy" in k["title"] and k["picture"] and world.browser.did == []
    world.answer("Done", answer="yes")
    assert world.browser.did == [("browser_click", {"target": "e2"})]
    assert world.http.post(f"/api/knocks/{k['id']}", json={"answer": "yes"}).status_code == 409
    assert len(world.browser.did) == 1


def test_no_does_nothing_and_passes_the_note_on(world):
    world.say(("browser_click", {"target": "e2"}))
    world.answer("Okay", answer="no", note="too expensive")
    assert world.browser.did == [] and "too expensive" in world.results()[-1]


def test_yes_is_void_if_the_page_changed(world):
    world.say(("browser_click", {"target": "e1"}))
    world.browser.snapshot = BUTTON.replace("Show more", "Buy everything")
    world.answer("Hm", answer="yes")
    assert world.browser.did == [] and "page changed" in world.results()[-1]


def test_stop_asking_on_this_site(world):
    world.say(("browser_click", {"target": "e1"}))
    world.answer(("browser_click", {"target": "e1"}), ("browser_click", {"target": "e2"}), answer="always")
    assert len(world.browser.did) == 2 and "Buy" in world.knocks()[0]["title"]
    assert world.http.post(f"/api/knocks/{world.knocks()[0]['id']}", json={"answer": "always"}).status_code == 400


def test_knock_to_tell_does_not_wait(world):
    world.say(("knock_to_tell", {"title": "Found it", "message": "The kettle is 19.00"}), "Bye")
    assert world.mood() == "idle" and world.knocks()[0]["kind"] == "tell"
    world.answer(answer="seen")
    assert world.knocks() == []


def test_knock_to_ask_waits(world):
    world.say(("knock_to_ask", {"question": "Which size?", "choices": ["S", "M"]}))
    assert world.mood() == "knock"
    assert world.http.post(f"/api/jobs/{world.job}/messages", json={"text": "hi"}).status_code == 409
    world.answer("Thanks", answer="text", note="M")
    assert world.results()[-1].endswith("M")


def test_a_knock_survives_a_restart(world):
    world.say(("browser_click", {"target": "e1"}))
    with world.open():
        assert world.mood() == "knock"
        world.answer("Done", answer="yes")
        assert len(world.browser.did) == 1


def test_an_interrupted_action_is_not_repeated(world):
    world.say(("browser_click", {"target": "e1"}))
    k = world.store.knocks(world.job, "open")[0]
    world.store.answer(k["id"], {"answer": "yes"})
    world.store.start(k["call"])  # it began, then KnockBot was switched off
    world.script.append("I'll check")
    with world.open():
        world.settle()
        assert world.browser.did == [] and "may or may not" in world.results()[-1]


def test_stop_cancels_the_knock(world):
    world.say(("browser_click", {"target": "e2"}))
    world.http.post(f"/api/jobs/{world.job}/stop")
    assert world.knocks() == [] and world.mood() == "idle"
    world.say("Hello again")
    assert world.browser.did == []


def test_shared_folder(world):
    (world.shared.parent / "secret.txt").write_text("secret")
    (world.shared / "sneaky").symlink_to(world.shared.parent)
    world.say(("write_file", {"path": "a.txt", "text": "one"}), ("read_file", {"path": "../secret.txt"}),
              ("read_file", {"path": "sneaky/secret.txt"}), ("write_file", {"path": "../evil.txt", "text": "x"}),
              ("write_file", {"path": "a.txt", "text": "one"}), "ok")
    world.job = None
    world.say(("write_file", {"path": "a.txt", "text": "two"}))
    assert not (world.shared.parent / "evil.txt").exists()
    assert "Replace a.txt" in world.knocks()[0]["title"] and (world.shared / "a.txt").read_text() == "one"
    world.answer("ok", answer="yes")
    assert (world.shared / "a.txt").read_text() == "two"


def test_blocked_unknown_and_broken_calls(world):
    world.http.put("/api/rules", json={"press": "block"})
    world.say(("browser_click", {"target": "e1"}), ("browser_run_code_unsafe", {"code": "x"}), ("browser_click", None),
              ("browser_navigate", {"url": "http://engine:8000/api/state"}), "end")
    assert world.browser.did == [] and world.knocks() == []
    assert ["block" in r or "no tool" in r or "didn't work" in r or "private" in r for r in world.results()] == [True] * 4


def test_model_trouble_can_be_retried(world):
    world.say(BrainError("No luck"))
    world.script.append("Here I am")
    world.http.post(f"/api/jobs/{world.job}/retry")
    world.settle()
    assert world.http.get(f"/api/jobs/{world.job}").json()["messages"][-1]["text"] == "Here I am"


def test_only_localhost_gets_in(world):
    get, post = world.http.get, world.http.post
    for host in ("engine:8000", "evil.example", "host.docker.internal:8000", "localhost.evil.example"):
        assert get("/api/state", headers={"Host": host}).status_code == 403
        assert get("/", headers={"Host": host}).status_code == 403
    assert get("/api/state", headers={"Origin": "https://evil.example"}).status_code == 403
    assert post("/api/jobs", json={"text": "x"}, headers={"X-KnockBot": ""}).status_code == 403


def test_the_key_never_comes_back_or_moves(world, monkeypatch):
    used = []

    async def think(settings, system, history, tools):
        if not tools:
            used.append((settings["url"], settings["key"]))
        return {"text": "", "calls": []}

    monkeypatch.setattr(app_module, "think", think)
    put = lambda **b: world.http.put("/api/brain", json={"provider": "local", "model": "m", **b})
    assert put(url="http://a.example/v1", key="sk-1").status_code == 200
    assert put(url="http://a.example/v1").status_code == 200
    assert put(url="http://b.example/v1").status_code == 200
    assert used == [("http://a.example/v1", "sk-1"), ("http://a.example/v1", "sk-1"), ("http://b.example/v1", "")]
    put(url="http://a.example/v1", key="sk-2")
    assert "sk-2" not in world.http.get("/api/state").text


def test_history_shapes():
    history = [{"role": "user", "text": "hi"},
               {"role": "assistant", "text": "", "calls": [{"id": "a", "name": "t", "args": {}}, {"id": "b", "name": "t", "args": None}]},
               {"role": "tool", "call": "a", "text": "1"}, {"role": "tool", "call": "b", "text": ""}, {"role": "user", "text": "more"}]
    claude = to_claude(history)
    assert [m["role"] for m in claude] == ["user", "assistant", "user"]
    assert [b["type"] for b in claude[2]["content"]] == ["tool_result", "tool_result", "text"]
    assert [m["role"] for m in to_openai("s", history)] == ["system", "user", "assistant", "tool", "tool", "user"]


SHOP = """### Page
- Page URL: https://shop.example/fan
- Page Title: Fan
### Snapshot r1
```yaml
- generic [ref=e1]:
  - navigation "Menu" [ref=e2]:
    - listitem [ref=e3]:
      - link "Skip" [ref=e4] [cursor=pointer]:
        - /url: "#main"
    - listitem [ref=e5]:
      - link "Deals" [ref=e6] [cursor=pointer]:
        - /url: https://shop.example/deals/ref=nav?x=%s
  - main [ref=e7]:
    - generic [ref=e8]:
      - generic [ref=e9]: $39.94
      - generic [ref=e10]: $39.94
      - generic [ref=e11] [cursor=pointer]: Pick white
      - 'button "Buy: now [quick], it''s here" [ref=e12] [cursor=pointer]':
        - generic [ref=e14]: Now
  - contentinfo [ref=e13]:
    - text: The end
```""" % ("a" * 200)


def test_a_page_is_read_without_its_wrappers():
    page = readable(SHOP)
    assert "- Page URL: https://shop.example/fan" in page and page.endswith("```")
    assert page.count("$39.94") == 1 and "[ref=e9]" not in page  # nothing to do with it, so no ref
    for ref in ("e4", "e6", "e11", "e12"):  # everything that can be clicked still can be
        assert f"[ref={ref}]" in page
    assert ' - button "Buy: now [quick], it\'s here" [ref=e12]\n' in page and "The end" in page
    assert "#main" not in page and "/url: https://shop.example/deals\n" in page
    assert len(page) < len(SHOP) - 400


def test_a_long_page_starts_with_its_main_part():
    page = readable(SHOP, limit=240)
    assert "$39.94" in page and page.index("$39.94") < (page + "Deals").index("Deals")
    assert "- Page URL: https://shop.example/fan" in page and "browser_find" in page


def test_a_bare_number_is_fine_where_words_are_expected():
    assert check_args("browser_find", {"text": 39.94}) == ({"text": "39.94"}, None)
    assert check_args("browser_find", {"text": True})[1] == "Wrong type: text"


def test_it_waits_for_a_page_that_is_still_filling(monkeypatch):
    monkeypatch.setattr("engine.browser.FILL_WAIT", 0)

    async def public(url):
        return False

    monkeypatch.setattr("engine.browser.private_address", public)

    def looks(*pages):
        """How often it looks when the page shows these, one after the other, and what the model gets."""
        browser, left, seen = Browser(""), list(pages), []

        async def call(name, args):
            text = ""
            if name == "browser_snapshot":
                seen.append(1)
                text = "- Page URL: https://shop.example/\n```yaml\n" + (left.pop(0) if len(left) > 1 else left[0]) + "\n```"
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], is_error=False)

        monkeypatch.setattr(browser, "_call", call)
        page = asyncio.run(browser.act("browser_navigate", {"url": "https://shop.example/"}))
        return page, len(seen)

    full = "\n".join(f"- text: Fan {i}" for i in range(60))
    page, times = looks("", "- text: Loading", full)
    assert "Fan 59" in page and times == 3
    assert looks("- text: All there is")[1] == 2  # a short page costs one more look
    assert looks(full)[1] == 1
    assert looks("")[1] == 4  # it never fills: give up
