"""
ИИ-слой «Дом старейшин».

Модель: Railway Cloud Agent (Claude) — доступна без отдельного ключа провайдера,
по подписке Railway. Бот сам ходит в Railway Agent REST API и разбирает SSE-поток.

Что делает ИИ: только текстовую часть (объяснение, зоны поддержки, «повторяемо или нет»).
Все цифры (ликвидация, риск в % маржи, стопы по уровням) считает сам бот в review.py.
Так разбор дешевле, точнее и не зависит от того, «выдумала» ли модель цифру.

Квоты: на пользователя в сутки — запросов и токенов. При превышении — отказ.
"""
import os, json, time, urllib.request, urllib.parse, datetime, base64, threading

BASE = os.path.dirname(os.path.abspath(__file__))
import core

API = "https://backboard.railway.com/api/v1/agent"

# --- лимиты ---
MAX_TOKENS_PER_REQUEST = 4000          # потолок ответа за один запрос
MAX_REQ_PER_USER_PER_DAY = 20           # запросов в сутки на пользователя
MAX_TOKENS_PER_USER_PER_DAY = 120000    # токенов в сутки на пользователя
MAX_INPUT_BYTES = 4_500_000             # ~4.5 МБ (лимит тела запроса)
TIMEOUT = 180                           # секунд на запрос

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


# --- квоты ---
def _quota_key(uid, day):
    return "ai_quota_%s_%s" % (day, uid)


def quota_state(uid):
    """Текущее состояние квоты пользователя на сегодня."""
    day = core.msk_now().strftime("%Y-%m-%d")
    s = core.load_state()
    q = s.get(_quota_key(uid, day)) or {"requests": 0, "tokens": 0}
    return {"requests": int(q.get("requests", 0)), "tokens": int(q.get("tokens", 0)),
            "max_requests": MAX_REQ_PER_USER_PER_DAY,
            "max_tokens": MAX_TOKENS_PER_USER_PER_DAY}


def quota_ok(uid):
    q = quota_state(uid)
    if q["requests"] >= q["max_requests"]:
        return False, "Лимит запросов на сегодня исчерпан (%d). Приходите завтра." % q["max_requests"]
    if q["tokens"] >= q["max_tokens"]:
        return False, "Лимит объёма на сегодня исчерпан. Приходите завтра."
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
        # чистим вчерашние квоты, чтобы state не рос бесконечно
        for key in [x for x in list(s.keys()) if x.startswith("ai_quota_") and not x.endswith(day)]:
            try:
                if day not in key:
                    del s[key]
            except Exception:
                pass
        core.save_state(s)


# --- сам запрос ---
def _sse_text(raw):
    """Достаёт текст из SSE-потока Railway Agent.

    Поток содержит и chunk'и (тип chunk), и служебные события (step_finish и т.п.),
    в которых поле text тоже заполнено. Если складывать всё подряд — ответ
    дублируется. Поэтому: собираем только chunk'и, а если пришёл финальный
    полный текст (result.text) — берём его целиком.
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
        # финальное сообщение агента без chunk'ов
        if typ in ("message", "assistant_message", "final") and isinstance(t, str) and t:
            final = t
    if final:
        return final
    return "".join(chunks)


def ask(prompt, uid=None, system=None, images=None, max_tokens=MAX_TOKENS_PER_REQUEST,
        model=None, timeout=TIMEOUT):
    """
    Спрашивает модель. images — список dict {url: ...} или {data: b64, media_type: ...}.
    Возвращает (text, error). error — строка, если не удалось.
    """
    c = _cfg()
    if not available():
        return "", "ИИ-слой не настроен: нет токена Railway в переменных окружения."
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
        return "", "Слишком большое изображение — не больше ~4 МБ."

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
        return "", "ИИ недоступен (HTTP %s). %s" % (e.code, detail)
    except Exception as e:
        return "", "ИИ недоступен: %s" % str(e)[:200]

    text = _sse_text(raw)
    if not text.strip():
        return "", "ИИ вернул пустой ответ."
    text = text.strip()
    # грубый учёт объёма: ~4 символа на токен
    est_tokens = max(1, len(text) // 4)
    if uid is not None:
        _quota_add(uid, est_tokens)
    core.log("AI ok:", uid, est_tokens, "tokens")
    return text, ""


def quota_text(uid):
    q = quota_state(uid)
    return ("<b>Лимиты ИИ на сегодня</b>\n\n"
            "Запросов: %d из %d\n"
            "Объём: %d из %d токенов\n"
            % (q["requests"], q["max_requests"], q["tokens"], q["max_tokens"]))
