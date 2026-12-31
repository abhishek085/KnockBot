import asyncio

import pytest
from test_session import world  # noqa: F401  (the fixture)

from engine.sites import Door, Sites, clean_site
from engine.store import Store

LINKS = ('- Page URL: https://shop.example/\n- link "Reviews" [ref=e1]\n  - /url: https://reviews.example/fans\n'
         '- link "Fans" [ref=e2]\n  - /url: /fans\n- link "Buy" [ref=e3]\n  - /url: https://pay.example/')


@pytest.fixture
def sites(tmp_path):
    return Sites(Store(tmp_path / "x.db"))


@pytest.mark.parametrize("text,site", [("https://www.Shop.example/fans?x=1", "shop.example"), ("shop.example", "shop.example"),
                                       ("shop.example:8080/a", "shop.example"), ("bücher.example", "xn--bcher-kva.example"), ("en.wiki.example.", "en.wiki.example")])
def test_clean_site(text, site):
    assert clean_site(text) == site


@pytest.mark.parametrize("text", ["", "com", "localhost", "192.168.1.1", "http://[::1]/", "host.docker.internal", "engine", "a b.example", "*.example.com", "0x7f.1", "//"])
def test_not_a_site(text):
    with pytest.raises(ValueError):
        clean_site(text)


def test_a_site_covers_its_subdomains_and_nothing_else(sites):
    sites.add("shop.example")
    assert sites.allows("shop.example") and sites.allows("img.SHOP.example.")
    for host in ("evilshop.example", "shop.example.evil.example", "example", "other.example", "", "127.0.0.1", "engine"):
        assert not sites.allows(host)


def test_sites_for_one_job_are_forgotten(sites):
    sites.add("a.example", "job1")
    sites.add("c.example", "job2")
    sites.add("b.example")
    sites.add("b.example", "job1")  # allowing it once never weakens "always"
    assert sites.allows("a.example", "job1") and not sites.allows("a.example", "job2") and sites.allows("a.example")
    sites.end_job("job1")
    assert not sites.allows("a.example") and sites.allows("b.example", "job1") and sites.allows("c.example", "job2")


def through(sites, *requests, address=None):
    """Send raw requests through a real door, to a pretend website."""
    async def main():
        asked = []

        async def website(r, w):
            asked.append((await r.readuntil(b"\r\n\r\n")).decode())
            w.write(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nhello")
            w.close()

        site = await asyncio.start_server(website, "127.0.0.1", 0)
        door = Door(sites)
        if address:
            async def lookup(host, port, real=door.lookup):
                return await real(address, port)
            door.lookup = lookup
        else:
            async def connect(host, port):
                return await asyncio.open_connection("127.0.0.1", site.sockets[0].getsockname()[1])
            door._connect = connect
        port, replies = await door.start(0), []
        for request in requests:
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(request.encode())
            replies.append((await asyncio.wait_for(r.read(), 5)).decode())
            w.close()
        await door.close()
        site.close()
        return replies, asked, list(door.stopped)
    return asyncio.run(main())


def test_the_door(sites):
    sites.add("shop.example")
    replies, asked, stopped = through(
        sites, "GET http://shop.example/a?b=1 HTTP/1.1\r\nHost: shop.example\r\nProxy-Connection: keep-alive\r\n\r\n",
        "CONNECT img.shop.example:443 HTTP/1.1\r\n\r\nGET / HTTP/1.1\r\n\r\n",
        "GET http://evil.example/?d=secret HTTP/1.1\r\n\r\n", "CONNECT evil.example:443 HTTP/1.1\r\n\r\n", "CONNECT shop.example:22 HTTP/1.1\r\n\r\n",
        "CONNECT host.docker.internal:443 HTTP/1.1\r\n\r\n", "CONNECT 192.168.1.1:443 HTTP/1.1\r\n\r\n", "CONNECT [::1]:443 HTTP/1.1\r\n\r\n",
        "GET / HTTP/1.1\r\nHost: shop.example\r\n\r\n", "nonsense\r\n\r\n")
    assert replies[0].endswith("hello") and "200 Connection established" in replies[1] and replies[1].endswith("hello")
    assert [r.split(" ")[1] for r in replies[2:9]] == ["403"] * 6 + ["400"] and replies[9] == ""
    assert len(asked) == 2 and asked[0].startswith("GET /a?b=1 HTTP/1.1") and "Connection: close" in asked[0] and "Proxy" not in asked[0]
    assert stopped == ["evil.example"]


def test_an_allowed_name_cannot_lead_home(sites):
    sites.add("shop.example")
    replies, asked, _ = through(sites, "CONNECT shop.example:443 HTTP/1.1\r\n\r\n", address="127.0.0.1")
    assert "502" in replies[0] and asked == []


def test_a_new_site_knocks_and_once_ends_with_the_job(world):  # noqa: F811
    go = ("browser_navigate", {"url": "https://www.new.example/a?q=1"})
    world.say(go)
    k = world.knocks()[0]
    assert "new.example" in k["title"] and "q=1" in k["detail"] and not k["picture"] and world.browser.did == []
    assert not world.door.sites.allows("new.example")
    world.answer(go, "Done", answer="yes")  # the second visit in the same job doesn't ask
    assert len(world.browser.did) == 2 and world.mood() == "idle" and not world.door.sites.allows("new.example")
    world.say(go)
    world.answer("Done", answer="always")
    assert world.door.sites.allows("new.example") and world.http.get("/api/state").json()["sites"] == ["new.example"]


def test_no_keeps_the_door_shut(world):  # noqa: F811
    world.say(("browser_navigate", {"url": "https://new.example/"}))
    world.answer("Okay", answer="no")
    assert world.browser.did == [] and world.door.sites.always == set()


def test_links_to_other_sites_knock(world):  # noqa: F811
    world.browser.snapshot = LINKS
    world.http.post("/api/sites", json={"site": "https://shop.example/x"})
    world.say(("browser_click", {"target": "e2"}), ("browser_click", {"target": "e1"}))
    assert len(world.browser.did) == 1 and "reviews.example" in world.knocks()[0]["detail"]
    world.answer(("browser_click", {"target": "e3"}), answer="yes")
    assert "Buy" in world.knocks()[0]["title"] and "pay.example" in world.knocks()[0]["detail"]


def test_missing_parts(world):  # noqa: F811
    world.http.post("/api/sites", json={"site": "shop.example"})
    world.say("Hello")
    asyncio.run(world.runner.browser(world.job)).stopped["cdn.example"] = True
    world.say(("browser_find", {"text": "fan"}), ("load_page_parts", {"sites": ["made-up.example"]}), ("load_page_parts", {"sites": ["cdn.example", "made-up.example"]}))
    assert "didn't stop" in world.results()[1]
    k = world.knocks()[0]
    assert k["opens"] == ["cdn.example"] and "made-up" not in k["detail"]
    world.answer("Done", answer="yes")
    assert world.browser.did[1:] == [("browser_navigate", {"url": "https://shop.example/"})]


def test_the_list_in_the_ui(world):  # noqa: F811
    assert world.http.post("/api/sites", json={"site": "192.168.1.1"}).status_code == 400
    assert world.http.put("/api/rules", json={"new_site": "allow"}).status_code == 400
    world.http.post("/api/sites", json={"site": "a.example"})
    world.http.delete("/api/sites/a.example")
    assert world.http.get("/api/state").json()["sites"] == []
    world.http.put("/api/rules", json={"new_site": "block"})
    world.say(("browser_navigate", {"url": "https://new.example/"}), "end")
    assert world.knocks() == [] and "block" in world.results()[0]
