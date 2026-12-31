from test_session import world  # noqa: F401  (the fixture)


def test_log_tells_the_story_without_the_contents(world):  # noqa: F811
    with world.open():
        world.say(("browser_click", {"target": "e2"}), text="my secret job")
        kid = world.store.waiting(world.job)["id"]
        world.http.post(f"/api/knocks/{kid}", json={"answer": "no", "note": "private note"})
        world.settle()
    log = (world.shared.parent / "data" / "logs" / "knockbot.log").read_text()
    assert "rule risky=knock tool=browser_click" in log
    assert f"answered knock={kid} job={world.job} kind=approve answer=no" in log
    assert "secret" not in log and "private note" not in log
