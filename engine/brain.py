"""Talks to the model: Claude, or anything with an OpenAI-style endpoint."""
import json
import logging
import time
import uuid

import httpx

log = logging.getLogger("knockbot.brain")

PRESETS = {
    "local": {"label": "Local or other server", "url": "http://host.docker.internal:11434/v1", "model": ""},
    "claude": {"label": "Claude", "url": "https://api.anthropic.com", "model": "claude-sonnet-5-6"},
    "openai": {"label": "OpenAI", "url": "https://api.openai.com/v1", "model": ""},
}
OLD_RESULT = 600   # older tool results are cut to this many characters
FRESH_RESULTS = 4  # except the latest few


class BrainError(Exception):
    pass


def new_id():
    return "c_" + uuid.uuid4().hex[:20]


def tidy(history):
    """Drop notices and shorten old pages, so long jobs still fit in the model's memory."""
    kept = [dict(m) for m in history if m["role"] != "notice"]
    results = [m for m in kept if m["role"] == "tool"]
    for m in results[:-FRESH_RESULTS]:
        if len(m["text"]) > OLD_RESULT:
            m["text"] = m["text"][:OLD_RESULT] + "\n[Shortened]"
    return kept


def _blocks(m):
    if m["role"] == "user":
        return [{"type": "text", "text": m["text"]}]
    if m["role"] == "tool":
        return [{"type": "tool_result", "tool_use_id": m["call"], "content": m["text"] or "(empty)"}]
    if m.get("raw"):
        return m["raw"]
    text = [{"type": "text", "text": m["text"]}] if m["text"].strip() else []
    return text + [{"type": "tool_use", "id": c["id"], "name": c["name"],
                    "input": c["args"] if isinstance(c["args"], dict) else {}} for c in m.get("calls", [])]


def to_claude(history):
    out = []
    for m in history:
        role = "assistant" if m["role"] == "assistant" else "user"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += _blocks(m)
        else:
            out.append({"role": role, "content": list(_blocks(m))})
    return out


def to_openai(system, history):
    out = [{"role": "system", "content": system}]
    for m in history:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["call"], "content": m["text"]})
        elif m.get("calls"):
            out.append({"role": "assistant", "content": m["text"] or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {
                    "name": c["name"], "arguments": json.dumps(c["args"] if isinstance(c["args"], dict) else {})}}
                for c in m["calls"]]})
        else:
            out.append({"role": m["role"], "content": m["text"]})
    return out


def _tokens(data):
    """Tokens read and written, as the server counts them. None if it doesn't say."""
    use = data.get("usage") if isinstance(data, dict) else None
    use = use if isinstance(use, dict) else {}
    counts = [use.get("prompt_tokens", use.get("input_tokens")), use.get("completion_tokens", use.get("output_tokens"))]
    counts = [n if isinstance(n, int) else None for n in counts]
    if counts[0] is not None:  # Claude counts what it had cached apart
        counts[0] += sum(use.get(k) or 0 for k in ("cache_creation_input_tokens", "cache_read_input_tokens"))
    return counts


async def _post(url, headers, body, note):
    began = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=15)) as http:
            r = await http.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        log.warning("model unreachable model=%r error=%s", body["model"], type(e).__name__)
        note(body["model"], (time.monotonic() - began) * 1000, None, None, False)
        raise BrainError(f"Couldn't reach the model at {url.split('/v1')[0]}.") from e
    ms = (time.monotonic() - began) * 1000
    try:
        data = r.json()
    except ValueError:
        data = {}
    note(body["model"], ms, *_tokens(data), r.status_code == 200)
    log.log(logging.INFO if r.status_code == 200 else logging.WARNING, "model call model=%r status=%s %dms",
            body["model"], r.status_code, ms)
    if r.status_code in (401, 403):
        raise BrainError("The model provider didn't accept the key.")
    if r.status_code == 429:
        raise BrainError("The model provider says to slow down, or the account is out of credit.")
    if r.status_code != 200:
        err = data.get("error") if isinstance(data, dict) else None
        reason = err.get("message") if isinstance(err, dict) else err
        raise BrainError(f"The model returned an error ({r.status_code}). {str(reason or '')[:300]}".strip())
    return data


async def think(settings, system, history, tools, note=lambda *use: None):
    """One reply: {"text", "calls": [{"id", "name", "args"}], "raw"?}

    note(model, ms, tokens in, tokens out, ok) hears about the call, for the dashboard."""
    if not settings or not settings.get("model"):
        raise BrainError("Choose a brain first, under Brain.")
    history, base = tidy(history), settings["url"].rstrip("/")
    try:
        if settings["provider"] == "claude":
            offer = {"tools": [{"name": t["name"], "description": t["description"],
                                "input_schema": t["schema"]} for t in tools]} if tools else {}
            data = await _post(f"{base}/v1/messages",
                               {"x-api-key": settings.get("key", ""), "anthropic-version": "2023-06-01"},
                               {"model": settings["model"], "max_tokens": 8000, "system": system,
                                "messages": to_claude(history), **offer}, note)
            raw, calls = data["content"], []
            cut = data.get("stop_reason") == "max_tokens"
            if cut:  # a half-written tool call must never run
                raw = [b for b in raw if b["type"] != "tool_use"]
            for block in raw:
                if block["type"] == "tool_use":
                    block["id"] = new_id()
                    calls.append({"id": block["id"], "name": block["name"], "args": block["input"]})
            text = "".join(b["text"] for b in raw if b["type"] == "text")
            if not raw or data.get("stop_reason") == "refusal":
                return {"text": text or "The model had nothing to say to that.", "calls": []}
            return {"text": text, "calls": calls, "raw": raw}

        offer = {"tools": [{"type": "function", "function": {
            "name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools]} if tools else {}
        headers = {"Authorization": f"Bearer {settings['key']}"} if settings.get("key") else {}
        data = await _post(f"{base}/chat/completions", headers, {
            "model": settings["model"], "messages": to_openai(system, history), **offer}, note)
        choice = data["choices"][0]
        message, calls = choice["message"], []
        if choice.get("finish_reason") != "length":
            for c in message.get("tool_calls") or []:
                args = c["function"].get("arguments") or "{}"
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                except ValueError:
                    args = None
                calls.append({"id": new_id(), "name": c["function"]["name"], "args": args})
        return {"text": message.get("content") or ("" if calls else "The model had nothing to say to that."), "calls": calls}
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        log.warning("model reply not understood model=%r error=%s", settings["model"], type(e).__name__)
        raise BrainError("The model sent back something KnockBot doesn't understand.") from e


async def name_job(settings, text, note=lambda *use: None):
    """A short name for a job, or None if the model doesn't give a usable one."""
    try:
        reply = await think(settings, "You name jobs. Reply with a name of 2 to 5 words for the user's request, like: Weekend flights. Capitalize only the first word. "
                            "No quotes, no full stop. Don't do the job.", [{"role": "user", "text": text[:2000]}], [], note)
    except BrainError:
        return None
    name = " ".join(reply["text"].split()).strip("\"'“”.")
    return name if 2 < len(name) <= 48 else None


async def list_models(url, key=""):
    """The models a server with an OpenAI-style API offers."""
    try:
        async with httpx.AsyncClient(timeout=8) as http:
            r = await http.get(f"{url.rstrip('/')}/models", headers={"Authorization": f"Bearer {key}"} if key else {})
        return [str(m["id"]) for m in r.json()["data"]][:100]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        raise BrainError("No answer there. Check that the model server is running and the address is right.") from e
