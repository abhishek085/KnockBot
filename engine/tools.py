"""What bots can do. Each tool is described to the model here and judged in gate.py."""
from pathlib import Path


def _tool(name, description, required=(), **props):
    return {"name": name, "description": description,
            "schema": {"type": "object", "properties": props, "required": list(required)}}


S, B, N = {"type": "string"}, {"type": "boolean"}, {"type": "number"}
REF = {"type": "string", "description": "The element's ref from the latest page, such as e12"}

TOOLS = [
    _tool("knock_to_tell", "Knock to tell the user something they'd want to know now: a finished job, a deadline, a "
          "surprise. They get a notification and you carry on. Don't use it for small progress updates.",
          ["title", "message"], title=S, message=S),
    _tool("knock_to_ask", "Knock to ask the user a question you can't answer yourself. You wait until they answer.",
          ["question"], question=S, choices={"type": "array", "items": S, "description": "Up to 4 short answers"}),
    _tool("browser_navigate", "Open a web page.", ["url"], url=S),
    _tool("browser_navigate_back", "Go back one page."),
    _tool("browser_snapshot", "Read the current page again."),
    _tool("browser_find", "Search for text on the current page.", ["text"], text=S),
    _tool("browser_wait_for", "Wait for text to appear, or for some seconds (30 at most).", text=S, time=N),
    _tool("browser_click", "Click a link, button or field.", ["target"], target=REF, element=S),
    _tool("browser_type", "Type into a field. submit presses Enter afterwards.", ["target", "text"],
          target=REF, text=S, submit=B),
    _tool("browser_fill_form", "Fill in several fields at once.", ["fields"], fields={"type": "array", "items": {
        "type": "object", "required": ["target", "name", "type", "value"], "properties": {
            "target": REF, "name": S, "value": S,
            "type": {"type": "string", "enum": ["textbox", "checkbox", "radio", "combobox", "slider"]}}}}),
    _tool("browser_select_option", "Choose from a dropdown.", ["target", "values"],
          target=REF, values={"type": "array", "items": S}),
    _tool("browser_press_key", "Press a key, such as PageDown.", ["key"], key=S),
    _tool("list_files", "List the files in the user's shared folder."),
    _tool("read_file", "Read a text file from the shared folder.", ["path"], path=S),
    _tool("write_file", "Save a text file in the shared folder.", ["path", "text"], path=S, text=S),
]
BY_NAME = {t["name"]: t for t in TOOLS}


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
    wrong = [k for k, v in args.items() if not isinstance(v, kinds[schema["properties"][k]["type"]])]
    return (None, "Wrong type: " + ", ".join(wrong)) if wrong else (args, None)


class Folder:
    """The one folder bots share with you."""

    def __init__(self, root):
        self.root = Path(root).resolve()

    def path(self, name):
        p = (self.root / name).resolve()
        if p == self.root or not p.is_relative_to(self.root):
            raise ValueError("That's outside the shared folder.")
        return p

    def exists(self, name):
        try:
            return self.path(name).exists()
        except (ValueError, OSError):
            return False

    def run(self, tool, args):
        try:
            if tool == "list_files":
                files = sorted(p for p in self.root.rglob("*") if p.is_file() and not p.name.startswith("."))
                lines = [f"{p.relative_to(self.root)} ({p.stat().st_size} bytes)" for p in files[:300]]
                return "\n".join(lines) or "The shared folder is empty."
            path = self.path(args["path"])
            if tool == "read_file":
                with path.open("rb") as f:
                    data = f.read(100_001)
                text = data[:100_000].decode("utf-8", "replace")
                return text + ("\n[The file goes on.]" if len(data) > 100_000 else "")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(args["text"], encoding="utf-8")
            return f"Saved {args['path']}."
        except (OSError, ValueError) as e:
            return f"That didn't work: {getattr(e, 'strerror', None) or e}"
