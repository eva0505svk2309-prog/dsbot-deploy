"""
Link block at the end of every "House of Elders" post (EN channel).

Four clickable links: Walt referral, Mira referral, project channel, private
room. Change the link here and it changes everywhere.
"""
import os, json

BASE = os.path.dirname(os.path.abspath(__file__))

WALT_REF_URL = "https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"
MIRA_REF_URL = "https://partner.mira.tg/stanislav"
CHANNEL_URL = "https://t.me/dom_stareishin_en"
ROOM_URL = "https://t.me/+IdkSAYo9A_RiZTAy"

def _site():
    p = os.path.join(BASE, "site.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}

def _url(name, default):
    return _site().get(name) or default

def links():
    """List of (label, url) in fixed order."""
    return [
        ("Trade in Walt with an AI assistant", WALT_REF_URL),
        ("Mira Pro — bonus on sign-up", MIRA_REF_URL),
        ("Channel «House of Elders»", _url("channel", CHANNEL_URL)),
        ("Project private room", _url("group_invite", ROOM_URL)),
    ]

def block(html=True):
    if html:
        out = ['<a href="%s">%s</a>' % (u, l) for l, u in links()]
        return "<b>Useful links</b>\n" + "\n".join(out)
    return "Useful links:\n" + "\n".join("%s — %s" % (l, u) for l, u in links())

def vk_block():
    return "<b>Useful links</b>\n" + "\n".join("[|%s|%s]" % (l, u) for l, u in links())

def append(text, html=True):
    """Append the link block unless it is already there."""
    t = text or ""
    if "Useful links" in t:
        return t
    return (t + "\n\n" + block(html)).strip()
