"""
Голосовое сопровождение постов канала «Дом старейшин».

Текст поста превращается в MP3 (Google Translate TTS, без ключей) и
отправляется в канал отдельным голосовым сообщением сразу после поста.
Кэш: /data/voice_cache/<post_id>.mp3, чтобы не синтезировать дважды.
"""
import os, re, html, json, time, urllib.request, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("DSBOT_VOICE_DIR") or ("/data/voice_cache" if os.path.isdir("/data") else os.path.join(BASE, "voice_cache"))
CHUNK = 190
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

def _plain(text):
    t = text or ""
    t = re.sub(r"<a\s+href=\"([^\"]+)\"[^>]*>(.*?)</a>", lambda m: m.group(2), t, flags=re.S)
    t = re.sub(r"</?(b|i|s|u|code|pre)(\s[^>]*)?>", "", t)
    t = re.sub(r"<br\s*/?>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[^\w\s.,:;!?()\-\u2013\u2014\u00ab\u00bb\u2026%$+\*/]", "", t)
    return re.sub(r"\s+", " ", t).strip()

def _tts(part, tl="ru"):
    q = urllib.parse.quote(part)
    url = "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=%s&q=%s" % (tl, q)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()

def synth(text, out_path, tl="ru"):
    """Синтезирует MP3. Возвращает путь или None."""
    t = _plain(text)
    if not t:
        return None
    data = b""
    for part in re.split(r"(?<=[.!?])\s+", t):
        part = part.strip()
        if not part:
            continue
        if len(part) > CHUNK:
            cur = ""
            for w in part.split():
                if len(cur) + len(w) + 1 > CHUNK:
                    data += _tts(cur, tl); cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                data += _tts(cur, tl)
        else:
            data += _tts(part, tl)
        time.sleep(0.15)
    if not data:
        return None
    try:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        open(out_path, "wb").write(data)
    except Exception:
        return None
    return out_path

def voice_for_post(post_id, text, force=False):
    """Путь к MP3 для поста (с кэшем)."""
    p = os.path.join(CACHE, "post_%s.mp3" % post_id)
    if os.path.exists(p) and os.path.getsize(p) > 1000 and not force:
        return p
    try:
        return synth(text, p)
    except Exception:
        return None