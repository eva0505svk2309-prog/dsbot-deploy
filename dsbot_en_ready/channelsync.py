"""
Sync of the publication log with the public channel feed.

Why: state.json and plan.json live on the /data volume, while the channel is
the source of truth. If the bot restarted or the volume was recreated, the
autoposter counts already published posts as unpublished and republishes them.

What the module does:
  * reads the public channel feed t.me/s/<username> (no token, no exports);
  * matches texts with posts from posts.json by a stable prefix;
  * fills state.json: published_ids and sent_posts (with the publication date).

The Mira rules are respected: reading a public feed without authorisation, no
mailings.
"""
import os, re, json, html as H, datetime, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
POSTS = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))

CHANNEL = str(CFG.get("channel_username", "")).lstrip("@")
URL = "https://t.me/s/%s" % CHANNEL

# Minimal length of the matching prefix: shorter is too risky.
MIN_PREFIX = 35


def _norm(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = H.unescape(s).lower()
    s = re.sub(r"[^0-9a-z]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _prefixes():
    out = {}
    for p in POSTS:
        n = _norm(p.get("text", ""))
        if len(n) >= MIN_PREFIX:
            out[p["id"]] = n[:MIN_PREFIX]
    return out


def fetch_channel_messages(timeout=60):
    """Returns a list of (msg_id, date, text) from the public channel feed."""
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    page = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
    idx = [(m.start(), int(m.group(1)))
           for m in re.finditer(r'data-post="%s/(\d+)"' % re.escape(CHANNEL), page)]
    rows = []
    for i, (pos, mid) in enumerate(idx):
        end = idx[i + 1][0] if i + 1 < len(idx) else len(page)
        seg = page[pos:end]
        mt = re.search(r'js-message_text[^>]*>(.*?)</div>', seg, re.S)
        if not mt:
            continue
        dt = re.search(r'datetime="([^"]+)"', seg)
        date = dt.group(1)[:10] if dt else ""
        text = _norm(re.sub(r"<[^>]+>", "", mt.group(1)))
        rows.append((mid, date, text))
    return rows


def match():
    """Match posts with channel messages -> {post_id: (msg_id, date)}."""
    prefixes = _prefixes()
    found = {}
    for mid, date, text in fetch_channel_messages():
        for pid, pref in prefixes.items():
            if pref in text and pid not in found:
                found[pid] = (mid, date)
                break
    return found


def apply(core):
    """Fills state.json with the found publications. Returns the list of new ids."""
    try:
        found = match()
    except Exception as ex:
        core.log("CHANNEL SYNC ERR:", str(ex)[:200])
        return []
    s = core.load_state()
    pub = list(s.get("published_ids") or [])
    sent = list(s.get("sent_posts") or [])
    known = {x.get("post_id") for x in sent}
    new = []
    for pid, (mid, date) in sorted(found.items()):
        if pid in pub:
            continue
        pub.append(pid)
        new.append(pid)
        if pid not in known:
            sent.append({"date": date, "post_id": pid, "msg_id": mid, "source": "channel_sync"})
    # clean the log of ids missing from posts.json (technical entries, tests)
    valid = set(p["id"] for p in POSTS)
    # published_ids is not cleaned: the publication mark must survive
    # a desync, otherwise the autoposter will publish the post again.
    junk_sent = [x for x in sent if x.get("post_id") not in valid]
    if junk_sent:
        sent = [x for x in sent if x.get("post_id") in valid]
        s["sent_posts"] = sent
        core.save_state(s)
        core.log("CHANNEL SYNC: cleaned non-existing ids from the send log", [x.get("post_id") for x in junk_sent])
    if new:
        s["published_ids"] = pub
        s["sent_posts"] = sent
        core.save_state(s)
        try:
            core.save_published_ids(core.load_published_ids() | set(new))
        except Exception:
            pass
        core.log("CHANNEL SYNC: restored publications", new)
    core.log("CHANNEL SYNC: found in feed", len(found), "| in log", len(pub))
    return new


if __name__ == "__main__":
    import core
    print(apply(core))
