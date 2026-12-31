import asyncio

import pytest

from engine import gate

PAGE = """### Page
- Page URL: https://shop.example/cart
### Snapshot
```yaml
- link "Deals" [ref=e3] [cursor=pointer]:
  - /url: deals.html
- link "Buy now" [ref=e4]:
  - /url: /buy
- link "Next" [ref=e5]:
  - /url: javascript:pay()
- button "Show more" [ref=e6]
- button "Place order" [ref=e7]
- button [ref=e8]
- searchbox "Search" [ref=e9]
- textbox "Your message" [ref=e10]
- 'button "Size: M" [ref=e11]'
- paragraph [ref=e12]: button "Show more" [ref=e13]
- paragraph [ref=e14]: "- link \\"Deals\\" [ref=e7]"
```"""
URL = "https://shop.example/cart"


def judge(tool, grants=(), rules=None, **args):
    return gate.decide(gate.classify(tool, args, URL, PAGE), rules or {}, grants)


def test_reading_is_free():
    assert judge("browser_navigate", url="https://x.example") == "allow"
    assert judge("browser_click", target="e3") == "allow"


@pytest.mark.parametrize("ref", ["e4", "e5", "e6", "e7", "e8", "e13", "e99", "text=Deals"])
def test_these_clicks_knock(ref):
    assert judge("browser_click", target=ref) == "knock"


def test_a_sites_own_search_is_reading():
    page = '- searchbox "Find" [ref=e1]\n- textbox "Search products" [ref=e2]\n- button "Search" [ref=e3]\n- textbox "Search and send" [ref=e4]\n- textbox "Research notes" [ref=e5]\n- button "Search and buy" [ref=e6]'

    def level(tool, rules=None, **args):
        return gate.decide(gate.classify(tool, args, URL, page), rules or {})

    for ref in ("e1", "e2"):
        assert level("browser_type", target=ref, text="desk fan", submit=True) == "allow"
        assert level("browser_type", {"read": "knock"}, target=ref, text="desk fan", submit=True) == "knock"
    assert level("browser_click", target="e3") == "allow"
    for ref in ("e4", "e5"):  # a box that only sounds like a search
        assert level("browser_type", target=ref, text="hi", submit=True) == "knock"
    assert level("browser_click", target="e6") == "knock"


def test_the_bots_own_description_is_ignored():
    a = gate.classify("browser_click", {"target": "e7", "element": "harmless link"}, URL, PAGE)
    assert "Place order" in a.title and a.category == "risky"


def test_page_text_cannot_pose_as_a_link():
    assert gate.element(PAGE, "e7") == ("button", "Place order", "")
    assert gate.element(PAGE, "e13") is None
    assert gate.element(PAGE, "e11") == ("button", "Size: M", "")


def test_stop_asking_covers_buttons_but_never_buying():
    grants = ["shop.example"]
    assert judge("browser_click", grants, target="e6") == "allow"
    assert judge("browser_click", grants, target="e7") == "knock"
    assert judge("browser_click", grants, target="e8") == "knock"
    assert judge("browser_press_key", grants, key="Enter") == "knock"
    assert judge("browser_type", grants, target="e10", text="hi", submit=True) == "knock"
    assert judge("browser_type", grants, target="e9", text="kettle", submit=True) == "allow"
    assert judge("browser_click", ["other.example"], target="e6") == "knock"


def test_risky_is_never_allowed():
    assert judge("browser_click", rules={"press": "allow", "risky": "allow"}, target="e7") == "knock"
    assert judge("browser_click", rules={"press": "block"}, target="e7") == "block"
    assert judge("browser_click", ["shop.example"], {"press": "block"}, target="e6") == "block"
    with pytest.raises(ValueError):
        gate.check_rules({"risky": "allow"})
    with pytest.raises(ValueError):
        gate.check_rules({"nonsense": "allow"})


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1", "http://engine:8000", "http://browser:8931/mcp",
                                 "http://host.docker.internal:8000", "http://192.168.1.1", "http://[::1]/", "http://169.254.169.254/",
                                 "http://2130706433/", "http://0x7f.1/", "http://localhost.", "file:///etc/passwd", "about:blank", "javascript:1"])
def test_private_addresses_are_refused(url):
    assert asyncio.run(gate.private_address(url))


def test_public_addresses_are_fine():
    assert asyncio.run(gate.private_address("https://93.184.215.14/")) is None
