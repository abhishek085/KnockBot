from . import PAGES

for page in PAGES:
    page.OUT.parent.mkdir(exist_ok=True)
    page.OUT.write_text(page.render(), encoding="utf-8")
    print(f"wrote docs/{page.OUT.name}")
