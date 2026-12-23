"""
Голосовое сопровождение постов канала «Дом старейшин».

Приоритет синтеза: Edge TTS (нейросетевой голос, без ключей) -> Google
Translate TTS (запасной вариант, если Edge недоступен). MP3 уходит в канал
отдельным голосовым сообщением сразу после поста.

Кэш: /data/voice_cache/<post_id>.mp3, чтобы не синтезировать дважды.
"""
import os, re, html, json, time, asyncio, urllib.request, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("DSBOT_VOICE_DIR") or ("/data/voice_cache" if os.path.isdir("/data") else os.path.join(BASE, "voice_cache"))
CHUNK = 420
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

# Голоса по очереди: если первый не отвечает, берём следующий.
# Те же голоса и тот же темп, что в озвучке ролика (tts3.py):
# ru-RU-SvetlanaNeural, rate -8%, без сдвига тона. Роботное звучание давал
# разрыв фраз и повышенный pitch — здесь этого нет.
# Тёплый женский голос для «Дом старейшин»: темп ниже обычного, тон чуть
# ниже — так подача звучит спокойно и «по-человечески», без роботного
# разрыва фраз. Запасные голоса остаются на случай недоступности Edge.
VOICES = [
    ("ru-RU-SvetlanaNeural", "-12%", "-2Hz"),
    ("ru-RU-DashaNeural", "-12%", "-2Hz"),
    ("ru-RU-DariyaNeural", "-12%", "-2Hz"),
]

# Версия кэша: меняем её, когда меняем голос/темп — старые mp3
# пересобираются автоматически при следующей публикации.
VOICE_VERSION = "v3"
ENGINE = os.environ.get("DSBOT_TTS_ENGINE", "edge")   # edge | google


def _plain(text):
    t = text or ""
    t = re.sub(r"<a\s+href=\"([^\"]+)\"[^>]*>(.*?)</a>", lambda m: m.group(2), t, flags=re.S)
    t = re.sub(r"</?(b|i|s|u|code|pre)(\s[^>]*)?>", "", t)
    t = re.sub(r"<br\s*/?>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[^\w\s.,:;!?()\-\u2013\u2014\u00ab\u00bb\u2026%$+\*/]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _tts(part, tl="ru"):
    """Старый Google Translate TTS — запасной движок."""
    q = urllib.parse.quote(part)
    url = "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=%s&q=%s" % (tl, q)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()


def _chunks(text, limit=CHUNK):
    """Режем ТОЛЬКО по границе предложения.

    Раньше длинное предложение делилось по словам — это рвало интонацию
    и давало роботное звучание. Edge TTS спокойно читает длинный фрагмент,
    поэтому режем по точкам/знакам препинания и не дробим фразу внутри.
    """
    out = []
    for part in re.split(r"(?<=[.!?…])\s+", text):
        part = part.strip()
        if not part:
            continue
        if len(part) <= limit:
            out.append(part)
            continue
        # предложение длиннее лимита — режем по запятой/двоеточию, но не по слову
        words = part.split()
        cur = ""
        for w in words:
            if len(cur) + len(w) + 1 > limit and re.search(r"[,;:—-]$", cur):
                out.append(cur.strip())
                cur = w
            else:
                cur = (cur + " " + w).strip()
        if cur:
            out.append(cur)
    return out


def _edge_synth(text, out_path):
    """Edge TTS: нейросетевой русский голос. Возвращает путь или None."""
    try:
        import edge_tts
    except Exception:
        return None
    parts = _chunks(text)

    async def _run():
        last = None
        for voice, rate, pitch in VOICES:
            data = b""
            ok = True
            for part in parts:
                try:
                    comm = edge_tts.Communicate(part, voice, rate=rate, pitch=pitch)
                    buf = b""
                    async for ch in comm.stream():
                        if ch.get("type") == "audio":
                            buf += ch.get("data", b"")
                except Exception as e:
                    ok = False
                    last = e
                    break
                data += buf
            if ok and len(data) > 2000:
                try:
                    os.makedirs(os.path.dirname(out_path), exist_ok=True)
                    with open(out_path, "wb") as f:
                        f.write(data)
                    return out_path
                except Exception:
                    return None
        if last:
            raise last
        return None

    try:
        return asyncio.run(_run())
    except Exception:
        return None


def _google_synth(text, out_path):
    data = b""
    for part in _chunks(text):
        try:
            data += _tts(part)
        except Exception:
            continue
        time.sleep(0.15)
    if len(data) < 2000:
        return None
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(data)
    except Exception:
        return None
    return out_path


def synth(text, out_path, tl="ru"):
    """Синтезирует MP3. Возвращает путь или None."""
    t = _plain(text)
    if not t:
        return None
    if ENGINE != "google":
        p = _edge_synth(t, out_path)
        if p:
            return p
    return _google_synth(t, out_path)


def voice_for_post(post_id, text, force=False):
    """Путь к MP3 для поста (с кэшем)."""
    p = os.path.join(CACHE, "post_%s_%s.mp3" % (post_id, VOICE_VERSION))
    if os.path.exists(p) and os.path.getsize(p) > 1000 and not force:
        return p
    try:
        return synth(text, p)
    except Exception:
        return None