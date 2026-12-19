"""
Voice-over for every post of the EN channel "House of Elders".

Edge TTS (neural voice, no API keys) with Google Translate TTS as a fallback.
The MP3 is sent to the channel as a separate voice message right after the post.
Cache: /data/voice_cache/<post_id>.mp3
"""
import os, re, html, time, asyncio, urllib.request, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("DSBOT_VOICE_DIR") or ("/data/voice_cache" if os.path.isdir("/data") else os.path.join(BASE, "voice_cache"))
CHUNK = 190
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

VOICES = [
    ("en-US-AnaNeural", "+0%", "-2%"),
    ("en-US-GuyNeural", "+0%", "-2%"),
    ("en-US-AriaNeural", "+0%", "-2%"),
]
ENGINE = os.environ.get("DSBOT_TTS_ENGINE", "edge")


def _plain(text):
    t = text or ""
    t = re.sub(r"<a\s+href=\"([^\"]+)\"[^>]*>(.*?)</a>", lambda m: m.group(2), t, flags=re.S)
    t = re.sub(r"</?(b|i|s|u|code|pre)(\s[^>]*)?>", "", t)
    t = re.sub(r"<br\s*/?>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[^\w\s.,:;!?()\-\u2013\u2014\u00ab\u00bb\u2026%$+\*/]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _chunks(text, limit=CHUNK):
    out = []
    for part in re.split(r"(?<=[.!?])\s+", text):
        part = part.strip()
        if not part:
            continue
        if len(part) <= limit:
            out.append(part)
            continue
        cur = ""
        for w in part.split():
            if len(cur) + len(w) + 1 > limit:
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        if cur:
            out.append(cur)
    return out


def _edge_synth(text, out_path):
    try:
        import edge_tts
    except Exception:
        return None
    parts = _chunks(text)

    async def _run():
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
                except Exception:
                    ok = False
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
        return None

    try:
        return asyncio.run(_run())
    except Exception:
        return None


def _google_synth(text, out_path):
    data = b""
    for part in _chunks(text):
        q = urllib.parse.quote(part)
        url = "https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&tl=en&q=%s" % q
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=45) as r:
                data += r.read()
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


def synth(text, out_path, tl="en"):
    t = _plain(text)
    if not t:
        return None
    if ENGINE != "google":
        p = _edge_synth(t, out_path)
        if p:
            return p
    return _google_synth(t, out_path)


def voice_for_post(post_id, text, force=False):
    p = os.path.join(CACHE, "post_%s.mp3" % post_id)
    if os.path.exists(p) and os.path.getsize(p) > 1000 and not force:
        return p
    try:
        return synth(text, p)
    except Exception:
        return None