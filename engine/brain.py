"""Talks to the model: Claude, or anything with an OpenAI-style endpoint."""
import json
import uuid

import httpx

PRESETS = {
    "claude": {"label": "Claude", "url": "https://api.anthropic.com", "model": "claude-sonnet-5-6"},
    "openai": {"label": "OpenAI", "url": "https://api.openai.com/v1", "model": ""},
    "local": {"label": "Local or other endpoint", "url": "http://host.docker.internal:11434/v1", "model": ""},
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


async def _post(url, headers, body):
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=15)) as http:
            r = await http.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        raise BrainError(f"Couldn't reach the model at {url.split('/v1')[0]}.") from e
    if r.status_code in (401, 403):
        raise BrainError("The model provider didn't accept the key.")
    if r.status_code == 429:
        raise BrainError("The model provider says to slow down, or the account is out of credit.")
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200:
        err = data.get("error") if isinstance(data, dict) else None
        reason = err.get("message") if isinstance(err, dict) else err
        raise BrainError(f"The model returned an error ({r.status_code}). {str(reason or '')[:300]}".strip())
    return data


async def think(settings, system, history, tools):
    """One reply: {"text", "calls": [{"id", "name", "args"}], "raw"?}"""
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
                                "messages": to_claude(history), **offer})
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
            "model": settings["model"], "messages": to_openai(system, history), **offer})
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
        raise BrainError("The model sent back something KnockBot doesn't understand.") from e
