"""
EN-channel enrichment: link block, position chart, voice-over.

Hooked in railway_main.py: it wraps core.publish and autopost.run_once,
so the rest of the EN bot stays untouched.

  * every post ends with the standard link block (links.py);
  * review posts get their own position chart (chartgen, fetched from the
    RU folder of the same repo at runtime);
  * every post is followed by a voice-over (voice.py, Edge TTS).
"""
import os, sys, json, time, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import core
import links as dslinks

try:
    import voice as dsv
except Exception:
    dsv = None

_RAW = "https://raw.githubusercontent.com/eva0505svk2309-prog/dsbot-deploy/main/dsbot/chartgen.py"
_chartgen = None


def _get_chartgen():
    """chartgen.py lives in the RU folder of the repo; the EN container has
    only its own folder, so we fetch it once and cache it locally."""
    global _chartgen
    if _chartgen is not None:
        return _chartgen
    local = os.path.join(BASE, "chartgen.py")
    if not os.path.exists(local):
        try:
            with urllib.request.urlopen(_RAW, timeout=30) as r:
                data = r.read().decode("utf-8")
            with open(local, "w", encoding="utf-8") as f:
                f.write(data)
        except Exception as e:
            core.log("CHARTGEN fetch failed:", str(e)[:150])
            return None
    try:
        import chartgen
        _chartgen = chartgen
    except Exception as e:
        core.log("CHARTGEN import failed:", str(e)[:150])
        _chartgen = None
    return _chartgen


def chart_for(post_id, sym, entry=None, stop=None, target=None):
    """Position chart for a review post. None if data is unavailable."""
    cg = _get_chartgen()
    if cg is None:
        return None
    out_dir = os.path.join(BASE, "charts")
    path = os.path.join(out_dir, "post_%s.png" % post_id)
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path
    try:
        r = cg.review_chart(sym, entry=entry, stop=stop, target=target,
                             out_dir=out_dir, name="post_%s.png" % post_id)
        if r and os.path.exists(r):
            core.log("CHART: ready", post_id, sym)
            return r
        core.log("CHART: no data for", sym)
    except Exception as e:
        core.log("CHART ERR:", str(e)[:200])
    return None


def _publish_original(text, photo=None, action="autopost", buttons=None):
    return _orig_publish(text, photo=photo, action=action, buttons=buttons)


def install():
    """Patch core.publish and autopost.run_once."""
    global _orig_publish
    if getattr(core, "_enrich_installed", False):
        return
    _orig_publish = core.publish

    def publish(text, photo=None, action="autopost", buttons=None):
        text = dslinks.append(text, html=True)
        r = _orig_publish(text, photo=photo, action=action, buttons=buttons)
        if r.get("ok"):
            try:
                msg_id = (r.get("result") or {}).get("message_id")
                if dsv is not None:
                    vp = dsv.voice_for_post("tg_%s" % msg_id, text)
                    if vp:
                        rv = core.tg_file("sendVoice", vp, chat_id=core.CFG["channel_id"])
                        core.log("VOICE:", "ok" if rv.get("ok") else rv.get("description"))
                    else:
                        core.log("VOICE: synth failed")
            except Exception as e:
                core.log("VOICE FAILED:", str(e)[:200])
        return r

    core.publish = publish
    core._enrich_installed = True
    core.log("ENRICH: link block + voice installed")
