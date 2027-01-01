"""What the docs pages share: the page shell, the diagram helpers, and readers for the source code."""
import ast
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
esc = html.escape

CSS = """
:root{--paper:#f6f6f7;--card:#fff;--ink:#18181b;--soft:#5b5b63;--line:#d4d4d8;--bot:#5a4be0;--botsoft:#ebe9ff;--knock:#b57900;--knocksoft:#fff4d1;color-scheme:light}
@media(prefers-color-scheme:dark){:root{--paper:#18181b;--card:#232327;--ink:#f4f4f5;--soft:#b4b4bd;--line:#46464e;--bot:#a3a6ff;--botsoft:#2f2c52;--knock:#ffc42e;--knocksoft:#40351a;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 Inter,system-ui,sans-serif}
main{max-width:1000px;margin:auto;padding:36px 16px 72px}h1{font-size:36px;line-height:1.15;margin:0 0 8px}h2{font-size:22px;margin:44px 0 10px}
p,li{max-width:760px}.lede,footer,.soft{color:var(--soft)}a{color:var(--bot)}nav{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:14px}
code,pre{font:13px/1.5 ui-monospace,Menlo,monospace}code{overflow-wrap:anywhere}pre{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;overflow-x:auto}
.scroll{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:8px}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}tr:last-child td{border:0}
svg{display:block;width:100%;min-width:820px;height:auto;font-family:Inter,system-ui,sans-serif}
.box{fill:var(--card);stroke:var(--soft)}.box.bot{fill:var(--botsoft);stroke:var(--bot)}.box.knock{fill:var(--knocksoft);stroke:var(--knock)}.box.out{stroke-dasharray:5 4}
.t{font-size:15px;font-weight:650;fill:var(--ink)}.s{font-size:12.5px;fill:var(--soft)}.w{stroke:var(--soft);fill:none;stroke-width:1.5}.lane{stroke:var(--line);stroke-dasharray:4 4}.head{fill:var(--soft)}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;color:var(--soft)}.legend i{display:inline-block;width:14px;height:10px;border:1.5px solid var(--soft);border-radius:3px;margin-right:6px}
.legend .bot{border-color:var(--bot);background:var(--botsoft)}.legend .knock{border-color:var(--knock);background:var(--knocksoft)}.legend .out{border-style:dashed}footer{margin-top:48px;font-size:13px}
"""
LEGEND = ('<p class="legend"><span><i class="bot"></i>the bot and its model</span><span><i class="knock"></i>rules and knocks</span>'
          '<span><i></i>other KnockBot parts</span><span><i class="out"></i>outside KnockBot</span></p>')


def page(title, lede, sections):
    """sections: [(anchor, heading, html)]"""
    nav = "".join(f'<a href="#{a}">{esc(h)}</a>' for a, h, _ in sections)
    body = "".join(f'<h2 id="{a}">{esc(h)}</h2>\n{b}\n' for a, h, b in sections)
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{esc(title)} · KnockBot</title><style>{CSS}</style></head>\n<body><main><h1>{esc(title)}</h1><p class="lede">{esc(lede)}</p><nav>{nav}</nav>\n'
            f'{body}<footer>Built from the code by <code>make docs</code>. A test fails when this page is out of date.</footer></main></body></html>\n')


def table(heads, rows):
    """Cells are plain text; a cell starting with ` is shown as code."""
    def cell(c):
        return f"<code>{esc(c[1:])}</code>" if c.startswith("`") else esc(c)
    return ('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in heads) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")


def svg(w, h, label, *parts):
    return (f'<div class="scroll"><svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}"><defs><marker id="h" viewBox="0 0 10 10" refX="9" refY="5" '
            f'markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" class="head"/></marker></defs>{"".join(parts)}</svg></div>')


def text(x, y, words, cls="s", anchor="start"):
    return f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{esc(words)}</text>'


def box(x, y, w, h, title, lines=(), kind=""):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" class="box {kind}"/>' + text(x + 14, y + 24, title, "t")
            + "".join(text(x + 14, y + 44 + i * 17, line) for i, line in enumerate(lines)))


def arrow(d):
    return f'<path d="{d}" class="w" marker-end="url(#h)"/>'


def source(name):
    return (ROOT / name).read_text(encoding="utf-8")


def constant(file, name):
    """A top-level constant's value, read without importing the file."""
    for node in ast.parse(source(file)).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name:
            return ast.literal_eval(node.value)
    raise LookupError(f"{file} has no {name}")


def routes():
    """[(method, path, function name)] in the order app.py and the app_ files declare them."""
    found = []
    for n, file in enumerate(("app", "app_files", "app_bots", "app_memory", "app_improve")):
        for node in ast.walk(ast.parse(source(f"engine/{file}.py"))):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                for d in node.decorator_list:
                    if isinstance(d, ast.Call) and getattr(d.func, "attr", "") in ("get", "post", "put", "patch", "delete"):
                        found.append((n, node.lineno, d.func.attr.upper(), d.args[0].value, node.name))
    return [r[2:] for r in sorted(found)]


def settings():
    """[(variable, default as written, file)] for every KNOCKBOT_ setting."""
    found = {}
    for p in sorted((ROOT / "engine").glob("*.py")):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "os.environ.get" and node.args[0].value.startswith("KNOCKBOT_"):
                found[node.args[0].value] = (ast.unparse(node.args[1]) if len(node.args) > 1 else "none", f"engine/{p.name}")
    return [(k, *found[k]) for k in sorted(found)]


def tables():
    """[(table, columns)] from the schema in store.py."""
    return [(n, ", ".join(c.split()[0] for c in cols.split(",")))
            for n, cols in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)\((.*?)\);", constant("engine/store.py", "SCHEMA"), re.S)]
