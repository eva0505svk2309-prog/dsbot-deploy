"""
The AI layer of the "House of Elders" project.

Model: Railway Cloud Agent (Claude) — available without a separate provider key,
through the Railway subscription. The bot calls the Railway Agent REST API itself
and parses the SSE stream.

What the AI does: only the text part (explanation, support zones, "repeatable or not").
All the numbers (liquidation, risk in % of margin, level stops) are computed by the bot
in review.py. That way the review is cheaper, more precise, and does not depend on
whether the model invented a number.

Quotas: per user per day — requests and tokens. Over the limit — a refusal.
"""
import os, json, time, urllib.request, urllib.parse, datetime, base64, threading

BASE = os.path.dirname(os.path.abspath(__file__))
import core

API = "https://backboard.railway.com/api/v1/agent"

# --- limits ---
MAX_TOKENS_PER_REQUEST = 4000          # cap on the answer for one request
MAX_REQ_PER_USER_PER_DAY = 20           # requests per user per day
MAX_TOKENS_PER_USER_PER_DAY = 120000    # tokens per user per day
MAX_INPUT_BYTES = 4_500_000             # ~4.5 MB (request body limit)
TIMEOUT = 180                           # seconds per request

_state_lock = threading.Lock()


def _cfg():
    return {
        "token": os.environ.get("RAILWAY_API_TOKEN", "").strip(),
        "project": os.environ.get("DSBOT_PROJECT_ID", "").strip(),
        "env": os.environ.get("DSBOT_ENV_ID", "").strip(),
        "model": os.environ.get("DSBOT_AI_MODEL", "claude-haiku-5-5").strip(),
    }


def available():
    c = _cfg()
    return bool(c["token"] and c["project"] and c["env"])


# --- quotas ---
def _quota_key(uid, day):
    return "ai_quota_%s_%s" % (day, uid)


def quota_state(uid):
    """The current quota state for the user today."""
    day = core.msk_now().strftime("%Y-%m-%d")
    s = core.load_state()
    q = s.get(_quota_key(uid, day)) or {"requests": 0, "tokens": 0}
    return {"requests": int(q.get("requests", 0)), "tokens": int(q.get("tokens", 0)),
            "max_requests": MAX_REQ_PER_USER_PER_DAY,
            "max_tokens": MAX_TOKENS_PER_USER_PER_DAY}


def quota_ok(uid):
    q = quota_state(uid)
    if q["requests"] >= q["max_requests"]:
        return False, "Today's request limit is used up (%d). Come back tomorrow." % q["max_requests"]
    if q["tokens"] >= q["max_tokens"]:
        return False, "Today's volume limit is used up. Come back tomorrow."
    return True, ""


def _quota_add(uid, tokens):
    day = core.msk_now().strftime("%Y-%m-%d")
    with _state_lock:
        s = core.load_state()
        k = _quota_key(uid, day)
        q = s.get(k) or {"requests": 0, "tokens": 0}
        q["requests"] = int(q.get("requests", 0)) + 1
        q["tokens"] = int(q.get("tokens", 0)) + int(tokens or 0)
        s[k] = q
        # clean yesterday's quotas so the state does not grow forever
        for key in [x for x in list(s.keys()) if x.startswith("ai_quota_") and not x.endswith(day)]:
            try:
                if day not in key:
                    del s[key]
            except Exception:
                pass
        core.save_state(s)


# --- the request itself ---
def _sse_text(raw):
    """Extracts the text from the Railway Agent SSE stream.

    The stream contains both chunks (type chunk) and service events (step_finish
    and the like) where the text field is also filled. Concatenating everything
    duplicates the answer. So: collect only the chunks, and if a final full text
    (result.text) arrives — take it as a whole.
    """
    chunks = []
    final = ""
    for line in raw.splitlines():
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
        except Exception:
            continue
        typ = obj.get("type") or ""
        t = obj.get("text")
        if typ == "chunk" and isinstance(t, str) and t:
            chunks.append(t)
        res = obj.get("result")
        if isinstance(res, dict) and isinstance(res.get("text"), str) and res["text"]:
            final = res["text"]
        # the agent's final message without chunks
        if typ in ("message", "assistant_message", "final") and isinstance(t, str) and t:
            final = t
    if final:
        return final
    return "".join(chunks)


def ask(prompt, uid=None, system=None, images=None, max_tokens=MAX_TOKENS_PER_REQUEST,
        model=None, timeout=TIMEOUT):
    """
    Asks the model. images — a list of dicts {url: ...} or {data: b64, media_type: ...}.
    Returns (text, error). error — a string if it failed.
    """
    c = _cfg()
    if not available():
        return "", "The AI layer is not configured: no Railway token in the environment variables."
    if uid is not None:
        ok, why = quota_ok(uid)
        if not ok:
            return "", why

    payload = {
        "projectId": c["project"],
        "environmentId": c["env"],
        "message": prompt,
    }
    if model or c["model"]:
        payload["model"] = model or c["model"]
    if system:
        payload["system"] = system
    if images:
        payload["images"] = images

    body = json.dumps(payload).encode()
    if len(body) > MAX_INPUT_BYTES:
        return "", "Image too large — no more than ~4 MB."

    req = urllib.request.Request(
        API, data=body,
        headers={"Authorization": "Bearer " + c["token"],
                 "Content-Type": "application/json",
                 "Accept": "text/event-stream",
                 "User-Agent": "dsbot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        return "", "AI unavailable (HTTP %s). %s" % (e.code, detail)
    except Exception as e:
        return "", "AI unavailable: %s" % str(e)[:200]

    text = _sse_text(raw)
    if not text.strip():
        return "", "The AI returned an empty answer."
    text = text.strip()
    # rough volume accounting: ~4 characters per token
    est_tokens = max(1, len(text) // 4)
    if uid is not None:
        _quota_add(uid, est_tokens)
    core.log("AI ok:", uid, est_tokens, "tokens")
    return text, ""


def quota_text(uid):
    q = quota_state(uid)
    return ("<b>AI limits for today</b>\n\n"
            "Requests: %d of %d\n"
            "Volume: %d of %d tokens\n"
            % (q["requests"], q["max_requests"], q["tokens"], q["max_tokens"]))
