import pytest

from docgen import PAGES, system_architecture


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.OUT.stem)
def test_docs_are_current(page):
    new = page.render()  # every page must build, even the ones that aren't in the repo
    if page is system_architecture or page.OUT.exists():
        assert page.OUT.read_text(encoding="utf-8") == new, f"docs/{page.OUT.name} is out of date: run make docs"
