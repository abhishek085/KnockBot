import base64

import pytest
from test_session import world  # noqa: F401  (the fixture)

from engine import gate
from engine.details import leaving, look, mask

MINE = [{"id": "1", "label": "Name", "value": "Jane Doe"}, {"id": "2", "label": "Home address", "value": "12 Main Street, Springfield"},
        {"id": "3", "label": "Phone", "value": "+1 (555) 123-4567"}, {"id": "4", "label": "Member number", "value": "QX-7781"}]
FORM = ('- Page URL: https://shop.example/\n- textbox "Email" [ref=e1]\n- textbox "Phone" [ref=e2]\n- searchbox "Search" [ref=e3]\n'
        '- textbox "Notes" [ref=e4]\n- textbox "Password" [ref=e5]\n- button "Submit order" [ref=e6]')
EMAIL = ("browser_type", {"target": "e1", "text": "jane@mail.example"})


def kinds(text, label="", url=False):
    return sorted(f.kind for f in look(text, label, MINE, url=url))


@pytest.mark.parametrize("text,label,found", [
    ("jane@mail.example", "", ["email"]), ("call 555-123-9999", "", ["phone"]), ("4111 1111 1111 1111", "", ["card"]), ("078-05-1120", "", ["ssn"]), ("ring +44 20 7946 0958", "", ["phone"]), ("+4917012345678", "", ["phone"]),
    ("GB82 WEST 1234 5698 7654 32", "", ["bank"]), ("hunter2", "Password", ["password"]), ("492", "Security code (CVV)", ["card"]),
    ("Ann", "First name", ["name"]), ("9 Elm Road", "Street address", ["address"]), ("JANE  DOE", "", ["name"]), ("doing it for janedoe", "", ["name"]),
    ("12 main street", "", ["address"]), ("5551234567", "", ["phone"]), ("qx7781", "", ["member number"])])
def test_found(text, label, found):
    assert kinds(text, label) == found


@pytest.mark.parametrize("text,label", [
    ("quiet desk fans under 40 dollars", "Search"), ("Springfield", "City"), ("Springfield", "Search by city or ZIP"), ("weather in Paris on 2026-12-29", ""),
    ("4111 1111 1111 1112", ""), ("Python", "Search by name"), ("Home", "Address type"), ("doe a deer", ""), ("2+2 and 10+20000000", ""), ("model RT-2024-88 1.5 kg", ""), ("", "Password")])
def test_ordinary_words_pass(text, label):
    assert kinds(text, label) == []


@pytest.mark.parametrize("url,found", [
    ("https://a.example/?q=jane%40mail.example", ["email"]), ("https://a.example/?q=jane%2540mail.example", ["email"]),
    ("https://a.example/hi/jane-doe", ["name"]), ("https://a.example/?d=" + base64.urlsafe_b64encode(b"jane@mail.example").decode().rstrip("="), ["email"]),
    ("https://a.example/?d=" + b"jane@mail.example".hex(), ["email"]), ("https://a.example/#password=hunter2", ["password"]),
    ("https://a.example/?tel=%2B15551234567", ["phone"]), ("https://u:hunter2pass@a.example/", ["email", "password"]),
    ("https://a.example/search?q=desk+fans&page=2&token=abc123&name=fan&address=home", []), ("https://en.wiki.example/wiki/Springfield", []),
    ("https://a.example/item/1735500000000?ref=9f86d081884c7d65", [])])
def test_web_addresses(url, found):
    assert kinds(url, url=True) == found


def test_letter_by_letter_and_split_over_boxes():
    none = lambda ref: None
    typed = "jane@mail.exampl"
    assert [f.kind for f in leaving("browser_press_key", {"key": "x"}, none, "jane@mail.e")] == ["email"]
    assert leaving("browser_press_key", {"key": "e"}, none, typed) == []  # it knocked when the address first read as one
    boxes = [{"target": f"e{i}", "name": "", "type": "textbox", "value": "1111" if i else "4111"} for i in range(4)]
    assert [f.kind for f in leaving("browser_fill_form", {"fields": boxes}, none)] == ["card"]


def test_masks():
    shown = [mask("email", "jane@mail.example"), mask("phone", "+1 555 123 4567"), mask("password", "hunter2"), mask("name", "Jane Doe"), mask("card", "492")]
    assert shown == ["j•••@mail.example", "•••4567", "••••••", "J••• D•••", "••••"]


def form(world):  # noqa: F811
    world.browser.snapshot = FORM
    return world


def test_typing_an_email_knocks_and_no_means_no(world):  # noqa: F811
    form(world).say(EMAIL)
    k = world.knocks()[0]
    assert k["title"] == "Give an email address to shop.example" and k["gives"][0]["shown"] == "j•••@mail.example"
    assert "jane@" not in world.http.get("/api/state").text and world.browser.did == []
    world.answer("Fine", answer="no")
    assert world.browser.did == [] and "nothing was sent" in world.results()[-1]


def test_yes_counts_once_and_always_covers_that_kind_there(world):  # noqa: F811
    form(world).say(EMAIL)
    world.answer(EMAIL, answer="yes")
    assert len(world.browser.did) == 1 and len(world.knocks()) == 1  # it asks again
    world.answer(EMAIL, ("browser_type", {"target": "e2", "text": "555-123-4567"}), answer="always")
    assert len(world.browser.did) == 3 and "phone number" in world.knocks()[0]["title"]
    assert world.http.get("/api/state").json()["given"] == [{"site": "shop.example", "kinds": ["an email address"]}]
    world.http.delete("/api/given/shop.example")
    assert world.store.given() == []


def test_passwords_never_get_always(world):  # noqa: F811
    form(world).say(("browser_type", {"target": "e5", "text": "hunter2"}))
    k = world.knocks()[0]
    assert not k["keep"] and world.http.post(f"/api/knocks/{k['id']}", json={"answer": "always"}).status_code == 400


def test_a_web_address_knocks_even_on_an_allowed_site(world):  # noqa: F811
    world.http.post("/api/sites", json={"site": "shop.example"})
    world.say(("browser_navigate", {"url": "https://shop.example/?q=jane@mail.example"}))
    assert "email" in world.knocks()[0]["title"] and world.browser.did == []


def test_one_knock_says_both(world):  # noqa: F811
    world.say(("browser_navigate", {"url": "https://new.example/?q=jane@mail.example"}))
    k = world.knocks()[0]
    assert "email" in k["title"] and "new.example" in k["detail"] and not k["keep"]
    assert world.http.post(f"/api/knocks/{k['id']}", json={"answer": "always"}).status_code == 400
    world.answer("ok", answer="yes")
    assert len(world.browser.did) == 1


def test_submitting_too_is_said_and_the_page_must_not_change(world):  # noqa: F811
    form(world).say(("browser_type", {"target": "e4", "text": "I'm jane@mail.example", "submit": True}))
    assert "presses Enter" in world.knocks()[0]["detail"]
    world.browser.snapshot = FORM.replace("Notes", "Public comment")
    world.answer("Hm", answer="yes")
    assert world.browser.did == [] and "page changed" in world.results()[-1]


def test_my_details_stay_masked(world):  # noqa: F811
    add = lambda **b: world.http.post("/api/mine", json=b).status_code
    assert add(label="Name", value="Jane Doe") == 200 and add(label="x", value="") == 400 and add(label="x", value="ab") == 400
    form(world).say(("browser_type", {"target": "e4", "text": "Regards, jane doe"}))
    assert world.knocks()[0]["title"] == "Give your name to shop.example"
    state = world.http.get("/api/state")
    assert "Jane Doe" not in state.text and state.json()["mine"][0]["shown"] == "J••• D•••"
    world.http.delete("/api/mine/" + state.json()["mine"][0]["id"])
    assert world.store.get("mine") == []


def test_the_rule_can_block_but_not_allow(world):  # noqa: F811
    assert world.http.put("/api/rules", json={"details": "allow"}).status_code == 400
    world.http.put("/api/rules", json={"details": "block"})
    form(world).say(EMAIL, "ok")
    assert world.knocks() == [] and world.browser.did == [] and "Nothing was sent" in world.results()[-1]


def test_an_ordinary_search_is_no_different(world):  # noqa: F811
    form(world).say(("browser_type", {"target": "e3", "text": "desk fans"}), "ok")
    assert world.knocks() == [] and len(world.browser.did) == 1


def test_a_submitted_search_knocks_only_for_details(world):  # noqa: F811
    form(world).say(("browser_type", {"target": "e3", "text": "desk fans", "submit": True}), "ok")
    assert world.knocks() == [] and len(world.browser.did) == 1
    world.say(("browser_type", {"target": "e3", "text": "maya@mail.example", "submit": True}), "ok")
    assert "email" in world.knocks()[0]["title"] and len(world.browser.did) == 1


def test_a_grant_for_buttons_does_not_cover_details():
    a = gate.Action("press", "Search", site="a.example", grantable=True, gives=["x"])
    assert gate.decide(a, {}, ["a.example"]) == "knock"
