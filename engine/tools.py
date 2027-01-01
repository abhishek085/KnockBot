"""What bots can do. harness/tools.md tells the model when to use each tool, and gate.py judges every call."""
import hashlib
import os
import re
from pathlib import Path, PurePosixPath

from fpdf.errors import FPDFException

from . import papers


def sections(text):
    """What harness/tools.md says about each tool: {name: words}"""
    return {m[1]: m[2].strip() for m in re.finditer(r"^## (\w+)[ \t]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)}


SAYS = sections((Path(__file__).resolve().parent.parent / "harness" / "tools.md").read_text(encoding="utf-8"))


def _tool(name, required=(), /, **props):
    return {"name": name, "description": SAYS[name],
            "schema": {"type": "object", "properties": props, "required": list(required)}}


S, B, N = {"type": "string"}, {"type": "boolean"}, {"type": "number"}
REF = {"type": "string", "description": "The element's ref from the latest page, such as e12"}
WHY = {"type": "string", "description": "One sentence to the user, saying you and not the user"}

TOOLS = [
    _tool("knock_to_tell",
          ["title", "message"], title=S, message=S),
    _tool("knock_to_ask",
          ["question"], question=S, choices={"type": "array", "items": S, "description": "Up to 4 short answers"}),
    _tool("browser_navigate", ["url"], url=S),
    _tool("browser_navigate_back"),
    _tool("browser_snapshot"),
    _tool("browser_find", ["text"], text=S),
    _tool("browser_wait_for", text=S, time=N),
    _tool("browser_click", ["target"], target=REF, element=S),
    _tool("browser_type", ["target", "text"],
          target=REF, text=S, submit=B),
    _tool("browser_fill_form", ["fields"], fields={"type": "array", "items": {
        "type": "object", "required": ["target", "name", "type", "value"], "properties": {
            "target": REF, "name": S, "value": S,
            "type": {"type": "string", "enum": ["textbox", "checkbox", "radio", "combobox", "slider"]}}}}),
    _tool("browser_select_option", ["target", "values"],
          target=REF, values={"type": "array", "items": S}),
    _tool("browser_press_key", ["key"], key=S),
    _tool("load_page_parts", ["sites"], sites={"type": "array", "items": S}),
    _tool("web_search", ["query"], query=S),
    _tool("list_files", folder=S),
    _tool("read_file", ["path"], path=S),
    _tool("write_file", ["path", "text"], path=S, text=S),
    _tool("make_pdf", ["path", "markdown"], path=S, markdown=S),
    _tool("move_file", ["path", "to"], path=S, to=S),
    _tool("delete_file", ["path"], path=S),
    _tool("remember", ["fact"], fact=S, always={"type": "boolean", "description": "true if they said always, never or from now on, or if forgetting it could harm them, such as an allergy"}),
    _tool("find_links", about={"type": "string", "description": "What the link was about. Leave empty for the latest ones"}),
    _tool("open_skill", ["name"], name=S),
    _tool("suggest_change", ["what", "text", "why"],
          what={"type": "string", "description": "instructions, always, or skill: and its name, such as skill:compare-prices"},
          text={"type": "string", "description": "The whole new text. For always: the one fact. A skill starts with '# Title', then a line 'Use when: …', then the steps"}, why=WHY),
    _tool("suggest_bot", ["name", "role", "instructions", "why"],
          name=S, role=S, instructions=S, why=WHY),
    _tool("hand_off", ["to", "goal"],
          to={"type": "string", "description": "The bot's id"}, goal=S, files={"type": "array", "items": S, "description": "Files in the shared folder it needs"},
          expect={"type": "string", "description": "What you want back"}),
]
FILE_TOOLS = {"list_files", "read_file", "write_file", "make_pdf", "move_file", "delete_file"}
BY_NAME = {t["name"]: t for t in TOOLS}
LEVELS = ("edit", "read", "hidden")  # what bots may do with a file, loosest first


def check_args(name, args):
    """A plain-words problem with the arguments, or None. Drops anything we don't offer."""
    schema = BY_NAME[name]["schema"]
    if not isinstance(args, dict):
        return None, "The arguments weren't valid JSON."
    missing = [k for k in schema["required"] if k not in args]
    if missing:
        return None, "Missing: " + ", ".join(missing)
    kinds = {"string": str, "boolean": bool, "number": (int, float), "array": list}
    args = {k: v for k, v in args.items() if k in schema["properties"]}
    for k, v in args.items():  # models write a price or a page number as a bare number
        if schema["properties"][k]["type"] == "string" and isinstance(v, (int, float)) and not isinstance(v, bool):
            args[k] = str(v)
    wrong = [k for k, v in args.items() if not isinstance(v, kinds[schema["properties"][k]["type"]])]
    return (None, "Wrong type: " + ", ".join(wrong)) if wrong else (args, None)


def about(call):
    """What a step was about, in a few words: an address, a file, a button."""
    args = call["args"] if isinstance(call["args"], dict) else {}
    return next((str(args[a]) for a in ("url", "path", "element", "fact", "name", "goal", "what", "query", "about", "text", "key") if args.get(a)), "")[:160]


class Folder:
    """The one folder bots share with you. It lives in the container; you see it in the app."""

    def __init__(self, root, store):
        self.root, self.store = Path(root).resolve(), store

    def path(self, name):
        p = (self.root / name).resolve()
        if p == self.root or not p.is_relative_to(self.root):
            raise ValueError("That's outside the shared folder.")
        return p

    def inside(self, path):
        """The path within the folder, links followed: the one name a file has everywhere."""
        return path.relative_to(self.root).as_posix()

    def clean(self, name):
        """A path you typed. No hidden files, nothing that leads out."""
        parts = [p.strip() for p in str(name).replace("\\", "/").split("/") if p.strip() not in ("", ".")]
        if not parts or any(p.startswith(".") or len(p.encode()) > 200 or any(ord(c) < 32 for c in p) for p in parts):
            raise ValueError("Choose another name.")
        return self.path("/".join(parts))

    def level(self, name, access=None):
        """What bots may do with it. A folder's setting covers everything inside."""
        access = self.store.access() if access is None else access
        p = PurePosixPath(name)
        return max((access.get(str(x), "edit") for x in (p, *p.parents)), key=LEVELS.index)

    def _walk(self):
        for folder, folders, names in os.walk(self.root):
            folders[:] = sorted(f for f in folders if not f.startswith(".") and not (Path(folder) / f).is_symlink())
            yield Path(folder), folders, sorted(n for n in names if not n.startswith("."))

    def files(self):
        """Every file: (path inside the folder, its details). Hidden files and links are left out."""
        found = []
        for folder, _, names in self._walk():
            for n in names:
                try:
                    if (folder / n).is_file() and not (folder / n).is_symlink():
                        found.append((self.inside(folder / n), (folder / n).stat()))
                except OSError:
                    continue
        return found

    def folders(self):
        return [self.inside(at / f) for at, inner, _ in self._walk() for f in inner]

    def exists(self, name):
        try:
            return self.path(name).exists()
        except (ValueError, OSError):
            return False

    def free(self, path):
        """The path, or one like it that isn't taken: list (2).csv"""
        new, n = path, 2
        while new.exists():
            new, n = path.with_name(f"{path.stem} ({n}){path.suffix}"), n + 1
        return new

    @staticmethod
    def mark(data):
        return hashlib.sha256(data).hexdigest()[:16]

    def save(self, path, data, by):
        """Write a file, keeping the version before it."""
        if path.is_file():
            old = path.read_bytes()
            if old != data:
                self.store.keep("files/" + self.inside(path), old, by)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f".{path.name[:80]}.part")
        part.write_bytes(data)
        part.replace(path)

    def move(self, path, to):
        if to.exists():
            raise ValueError("There's already something with that name.")
        if to.is_relative_to(path):
            raise ValueError("A folder can't go inside itself.")
        to.parent.mkdir(parents=True, exist_ok=True)
        old, new = self.inside(path), self.inside(to)
        path.rename(to)
        self.store.moved(old, new)

    def delete(self, path, by):
        """Gone from the folder; each file's last version is kept for a while."""
        name = self.inside(path)
        for p in sorted(path.rglob("*"), reverse=True) if path.is_dir() else [path]:
            if p.is_file() and not p.is_symlink():
                self.store.keep("files/" + self.inside(p), p.read_bytes(), by)
            p.rmdir() if p.is_dir() and not p.is_symlink() else p.unlink()
        if path.is_dir():
            path.rmdir()
        self.store.moved(name, "")

    def refuse(self, tool, args):
        """Why a bot can't do this to a file, or None. Asked before any knock."""
        try:
            if tool == "list_files":
                return None
            names = [args["path"]] + ([args["to"]] if tool == "move_file" else [])
            paths = [self.path(n) for n in names]
            for name, p in zip(names, paths):
                level = self.level(self.inside(p))
                if any(part.startswith(".") for part in p.relative_to(self.root).parts):
                    return "Names can't start with a dot."
                if level == "hidden":
                    return f"There is no file called {name}." if p == paths[0] and tool in ("read_file", "delete_file", "move_file") else "Choose another name."
                if level == "read" and tool != "read_file":
                    return f"The user only lets bots read {name}."
            if tool in ("read_file", "delete_file", "move_file") and not paths[0].is_file():
                return f"There is no file called {names[0]}."
            if tool in ("write_file", "make_pdf") and paths[0].is_dir():
                return "That's a folder."
            if tool == "move_file" and paths[1].exists():
                return f"There's already a file called {names[1]}."
            if tool == "make_pdf" and paths[0].suffix.lower() != ".pdf":
                return "The name must end in .pdf."
            if tool == "write_file" and paths[0].suffix.lower() == ".pdf":
                return "Use make_pdf for a PDF."
        except (OSError, ValueError) as e:
            return f"That didn't work: {e}"
        return None

    def run(self, tool, args, by):
        try:
            if tool == "list_files":
                access, within = self.store.access(), str(args.get("folder", "")).strip("/ .")
                rows = [f"{name} ({info.st_size} bytes)" for name, info in self.files()
                        if self.level(name, access) != "hidden" and (not within or name.startswith(within + "/"))]
                return "\n".join(rows[:300]) + ("\n[And more. Ask for one folder.]" if len(rows) > 300 else "") or "There are no files here."
            path = self.path(args["path"])
            if tool == "read_file":
                if path.suffix.lower() == ".pdf":
                    text = papers.pdf_text(path)
                    return text[:100_000] + ("\n[The file goes on.]" if len(text) > 100_000 else "")
                with path.open("rb") as f:
                    data = f.read(100_001)
                if b"\0" in data[:4000]:
                    return "That isn't a text file."
                return data[:100_000].decode("utf-8", "replace") + ("\n[The file goes on.]" if len(data) > 100_000 else "")
            if tool == "delete_file":
                self.delete(path, by)
                return f"Deleted {args['path']}."
            if tool == "move_file":
                self.move(path, self.path(args["to"]))
                return f"Moved {args['path']} to {args['to']}."
            self.save(path, papers.make_pdf(args["markdown"]) if tool == "make_pdf" else args["text"].encode(), by)
            return f"Saved {args['path']}."
        except (OSError, ValueError, FPDFException) as e:
            return f"That didn't work: {getattr(e, 'strerror', None) or e}"
