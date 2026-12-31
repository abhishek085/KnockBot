"""Finds personal details in what a bot is about to give a website.

It looks at what is sent, never at the pages a bot reads. Three signals:
  your list    what you wrote down under My details, however it is spaced or encoded
  the text     emails, phone and card numbers, keys (from nokast-privacy-masker), bank accounts
  the field    what the page or the bot calls it: a password, a name, a street
A name or street that isn't on your list, in a field that doesn't say so, gets past this.
"""
import base64
import binascii
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote_plus, urlsplit

from privacy_masker.patterns import BUILTIN_PATTERNS

KINDS = {"email": "an email address", "phone": "a phone number", "name": "a name", "address": "a street address", "born": "a date of birth",
         "bank": "bank details", "card": "a card number", "ssn": "a social security number", "password": "a password or key"}
ALWAYS_ASK = {"bank", "card", "ssn", "password"}  # never "always" for these
FOUND_AS = {"email": "email", "phone": "phone", "ssn": "ssn", "credit_card": "card", "secret": "password"}
PATTERNS = [(kind, p) for c, kind in FOUND_AS.items() for p in BUILTIN_PATTERNS[c]]  # a missing one must stop the start, not go unnoticed
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b", re.I)
ABROAD = re.compile(r"(?<![\w+])\+\d(?:[\s.()-]{0,2}\d){7,14}(?!\d)")  # phone numbers the masker's pattern, made for US ones, misses
FIELD = [(k, re.compile(r, re.I)) for k, r in (
    ("card", r"\b(credit|debit|payment)? ?card ?(number|no\b|details)|\bcv[vc]2?\b|card.*(security code|expir)|security code"),
    ("password", r"pass ?(word|code|phrase|key)|\bpwd\b|\bpin\b|one.?time|verification code|\b2fa\b|\botp\b|api.?key|secret"),
    ("ssn", r"social security|\bssn\b|national insurance|\btax id|passport"),
    ("bank", r"\biban\b|account (number|no\b)|routing|sort code|\bswift\b"),
    ("born", r"birth ?da|date of birth|\bdob\b"),
    ("phone", r"\b(tele)?phone\b|\bmobile\b|\btel\b"),
    ("address", r"(?<!mail )(?<!web )(?<!ip )\baddress\b|\bstreet\b|\bzip\b|postal|post ?code"),
    ("name", r"\b(first|last|full|middle|given|family|your|customer|legal|cardholder'?s?) ?name\b|\bsurname\b|name on card|^\s*name\s*\*?\s*$"))]
IN_URL = {"card", "password", "ssn", "bank"}  # a web address's ?name= and ?address= are mostly ordinary words
SECRET_PARAM = re.compile(r"passw|passcode|\bpwd\b|api.?key|secret|\bssn\b|\biban\b|card.?(number|no)|\bcv[vc]\b", re.I)
SEARCH = re.compile(r"search|find|look ?up", re.I)
WORDS_ONLY = {"checkbox", "radio", "slider"}


@dataclass(frozen=True)
class Found:
    kind: str    # what a yes would cover
    what: str    # in words: "your home address", "an email address"
    shown: str   # masked, for the knock
    where: str = ""


def mask(kind, value):
    """Enough to recognise a detail, not enough to use it."""
    value = " ".join(value.split())
    if kind == "password":
        return "••••••"
    if kind == "email" and "@" in value:
        name, _, host = value.partition("@")
        return f"{name[:1]}•••@{host}"
    digits = re.sub(r"\W", "", value)
    if kind in ("phone", "card", "bank", "ssn"):
        return "•••" + digits[-4:] if len(digits) >= 8 else "••••"
    return " ".join(w[0] + "•••" for w in value.split()[:3])


def kind_of(label, value):
    """What an entry of My details is, from its label or its value."""
    if re.search(r"e-?mail", label, re.I):
        return "email"
    for kind, rule in FIELD:
        if rule.search(label):
            return kind
    for kind, rule in PATTERNS:
        if any(rule.finditer(value)):
            return kind
    return " ".join(label.lower().split())[:40]


def _loose(text):
    """Matches the same letters and digits with anything between them: Jane Doe, jane-doe, JANEDOE."""
    chars = [re.escape(c) for c in text if c.isalnum()]
    if len(chars) < 2:
        return None
    edge = ("(?<![^\\W_])", "(?![^\\W_])") if len(chars) < 8 else ("", "")
    return re.compile(edge[0] + r"[\W_]{0,3}".join(chars) + edge[1], re.I)


def _own(entry):
    """The ways one entry of My details can turn up."""
    value, digits = entry["value"], re.sub(r"\D", "", entry["value"])
    forms = [value]
    if len(digits) >= 7 and not re.search(r"[^\W\d_]", value):
        forms = [digits, digits[-10:]] if len(digits) > 10 else [digits]  # with and without the country code
    elif kind_of(entry["label"], value) == "address":  # a street on its own counts, a city doesn't
        forms += [p for p in re.split(r"[,\n]", value) if re.search(r"\d", p) and re.search(r"[^\W\d_]{3}", p)]
    return [r for r in map(_loose, forms) if r]


def _readings(text):
    """The text as written, and as it reads once percent, base64 and hex coding is undone."""
    seen = [text]
    for _ in range(3):
        plain = unquote_plus(seen[-1])
        if plain == seen[-1]:
            break
        seen.append(plain)
    for token in {t for s in seen for t in re.findall(r"[\w+/-]{8,}={0,2}", s)}:
        for undo in (lambda t: base64.b64decode(t.rstrip("=").replace("-", "+").replace("_", "/") + "=" * (-len(t.rstrip("=")) % 4), validate=True), bytes.fromhex):
            try:
                plain = undo(token).decode()
            except (ValueError, binascii.Error):
                continue
            if plain.isprintable():
                seen.append(plain)
    return seen


def _iban(text):
    for m in IBAN.finditer(text):
        s = re.sub(r"\s", "", m[0]).upper()
        if int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97 == 1:
            yield m[0]


def hide(text, mine=()):
    """The same text without personal details, for something you may pass on."""
    for entry in mine:
        for rule in _own(entry):
            text = rule.sub(f"[{entry['label']}]", text)
    hits = [(hit.text, kind) for kind, rule in PATTERNS for hit in rule.finditer(text)] + [(m[0], "phone") for m in ABROAD.finditer(text)] + [(t, "bank") for t in _iban(text)]
    for hit, kind in sorted(hits, key=lambda h: -len(h[0])):
        text = text.replace(hit, f"[{KINDS[kind].removeprefix('an ').removeprefix('a ')}]")
    return text


def look(text, label="", mine=(), role="", url=False):
    """The personal details in one piece of text, each kind once."""
    found, where = {}, "the web address" if url else label.strip(" :*")[:60]
    readings = _readings(text)
    for entry in mine:
        rules = _own(entry)
        if any(r.search(t) for r in rules for t in readings):
            kind = kind_of(entry["label"], entry["value"])
            words = entry["label"] if entry["label"].isupper() else entry["label"][:1].lower() + entry["label"][1:]
            found.setdefault(kind, Found(kind, "your " + re.sub(r"^my ", "", words, flags=re.I), mask(kind, entry["value"]), where))
    for t in readings:
        for kind, rule in PATTERNS:
            if url and "passwd" in rule.regex.pattern:
                continue  # ?token= and ?auth= are in half the web's own links; SECRET_PARAM covers the telling ones
            for hit in rule.finditer(t):
                if kind == "card" and (hit.text[0] not in "23456" or not re.sub(r"\D", "", hit.text).strip("0")):
                    continue
                found.setdefault(kind, Found(kind, KINDS[kind], mask(kind, hit.text), where))
        for hit in ABROAD.finditer(t):
            found.setdefault("phone", Found("phone", KINDS["phone"], mask("phone", hit[0]), where))
        for hit in _iban(t):
            found.setdefault("bank", Found("bank", KINDS["bank"], mask("bank", hit), where))
    if url:
        try:
            parts = urlsplit(text)
            params = parse_qsl(parts.query) + parse_qsl(parts.fragment)
        except ValueError:
            params = []
        for name, value in params:
            if value and SECRET_PARAM.search(name):
                kind = next((k for k, r in FIELD if k in IN_URL and r.search(name)), "password")
                found.setdefault(kind, Found(kind, KINDS[kind], mask(kind, value), where))
    elif text.strip() and label and role not in WORDS_ONLY:
        kind = next((k for k, r in FIELD if r.search(label)), None)
        searching = role == "searchbox" or SEARCH.search(label)
        numbers = len(re.findall(r"\d", text))
        if (kind in ("card", "password", "ssn", "bank", "born") or kind == "name" and not searching
                or kind == "phone" and numbers >= 5 or kind == "address" and numbers and not searching):
            found.setdefault(kind, Found(kind, KINDS[kind], mask(kind, text), where))
    return list(found.values())


def leaving(tool, args, element, typed="", mine=()):
    """The personal details one step would give a website. element(ref) is what the page calls a field."""
    pieces = []  # (text, label, role)
    if tool == "browser_navigate":
        return look(str(args.get("url", "")), mine=mine, url=True)
    if tool in ("browser_type", "browser_select_option"):
        el = element(str(args.get("target", ""))) or ("", "", "")
        text = args.get("text", "") if tool == "browser_type" else " ".join(map(str, args.get("values", [])))
        pieces.append((str(text), el[1], el[0]))
    elif tool == "browser_fill_form":
        for f in args.get("fields", []):
            if isinstance(f, dict):
                el = element(str(f.get("target", ""))) or ("", "", "")
                label, said = el[1], str(f.get("name", ""))
                pieces.append((str(f.get("value", "")), label if said.lower() in label.lower() else f"{label} {said}".strip(), el[0] or str(f.get("type", ""))))
    elif tool == "browser_press_key" and len(str(args.get("key", ""))) == 1:
        before = {f.kind for f in look(typed, mine=mine)}  # one letter at a time still adds up
        return [f for f in look(typed + args["key"], mine=mine) if f.kind not in before]
    found = {}
    for text, label, role in pieces:
        for f in look(text, label, mine, role):
            found.setdefault(f.kind, f)
    if len(pieces) > 1:  # and so does a card number split over boxes
        for f in look(" ".join(p[0] for p in pieces), mine=mine):
            found.setdefault(f.kind, f)
    return list(found.values())


def listed(words):
    """a, b and c"""
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
