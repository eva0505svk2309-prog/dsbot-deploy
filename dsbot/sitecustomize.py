# -*- coding: utf-8 -*-
"""sitecustomize: avtomaticheski pravit zagruzku fotografij v VK.

VK: soobščestva ne mogut zakryvat fotki na stenu odnomu iz staryh metodov
(photos.getMessagesUploadServer / photos.saveMessagesPhoto) — vozvraщaetsja
oshibka 27 (group auth failed), i fotografija molča ne prikreplyaetsja,
a post uxodit pustym. Log pri etom pisal "foto: da", potomu čto proverjalsja
tolko fajl, a ne vklad.

Zdes:
  1) schemа wall: photos.getWallUploadServer -> photos.saveWallPhoto;
  2) zapasnoj put: photos.getMessagesUploadServer -> photos.saveMessagesPhoto;
  3) owner_id v vklade vsegda s znakom minus (ID soobščestva);
  4) pošagnyj log VK-FOTO: — видno, gde imenno obryv.
"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)


def _say(msg):
    try:
        import core
        core.log("VK-FOTO:", msg)
    except Exception:
        try:
            sys.stdout.write("[VK-FOTO] %s\n" % msg)
            sys.stdout.flush()
        except Exception:
            pass


def _upload_photos(token, paths):
    """Zagruzka fotog na stenu soobščestva. Vernet spisok 'photo<owner>_<id>'."""
    import json
    import time
    import urllib.request

    vk = sys.modules.get("vkpub")
    gid = vk._group()
    out = []
    for path in paths or []:
        if not path or not os.path.exists(path):
            _say("net fayla: %s" % path)
            continue
        item = None
        # --- osnovnoj put: stena ---
        ok, res = vk._call("photos.getWallUploadServer", {"group_id": gid}, timeout=45)
        if ok and isinstance(res, dict) and res.get("upload_url"):
            item = _save(vk, path, res.get("upload_url"), gid, "wall")
        else:
            _say("getWallUploadServer: %s" % _short(res))
        # --- zapasnoj put: soobščestvo ---
        if not item:
            ok, res = vk._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
            if ok and isinstance(res, dict) and res.get("upload_url"):
                item = _save(vk, path, res.get("upload_url"), gid, "messages")
            else:
                _say("getMessagesUploadServer: %s" % _short(res))
        if not item:
            continue
        pid = item.get("id")
        if pid is None:
            _say("net id u otvete: %s" % _short(item))
            continue
        owner = -int(gid) if str(gid).isdigit() else gid
        out.append("photo%s_%s" % (owner, pid))
        _say("foto sohraneno: photo%s_%s (%s)" % (owner, pid, os.path.basename(path)))
    return out


def _short(obj):
    try:
        import json
        return json.dumps(obj, ensure_ascii=False)[:220]
    except Exception:
        return str(obj)[:220]


def _save(vk, path, upload_url, gid, kind):
    """Zalivaet fajl na server VK i sohranjaet fotografiyu."""
    import json
    import time
    import urllib.request

    try:
        boundary = "----DSBVK" + str(int(time.time()))
        fname = os.path.basename(path)
        ctype = "image/jpeg" if fname.lower().endswith((".jpg", ".jpeg")) else "image/png"
        body = b""
        body += ("--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"%s\"\r\n"
                 "Content-Type: %s\r\n\r\n" % (boundary, fname, ctype)).encode()
        with open(path, "rb") as fh:
            body += fh.read() + b"\r\n"
        body += ("--%s--\r\n" % boundary).encode()
        req = urllib.request.Request(upload_url, data=body,
                                     headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        with urllib.request.urlopen(req, timeout=90) as r:
            updata = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        _say("zagruzka fayla ne udelasya (%s): %s" % (kind, str(e)[:200]))
        return None

    method = "photos.saveWallPhoto" if kind == "wall" else "photos.saveMessagesPhoto"
    ok, res = vk._call(method, {"group_id": gid, "photo": updata.get("photo"),
                               "server": updata.get("server"), "hash": updata.get("hash")}, timeout=60)
    if not ok:
        _say("%s ne udalsya: %s" % (method, _short(res)))
        return None
    item = None
    if isinstance(res, list) and res:
        item = res[0]
    elif isinstance(res, dict):
        for key in ("photo", "photos"):
            v = res.get(key)
            if isinstance(v, list) and v:
                item = v[0]
                break
            if isinstance(v, dict):
                item = v
                break
    if not item:
        _say("%s vernul pusto: %s" % (method, _short(res)))
    return item


def _install():
    try:
        import vkpub
    except Exception as e:
        _say("ne udalos importirovat vkpub: %s" % str(e)[:150])
        return
    vkpub._upload_photos = _upload_photos
    _say("patch zagruzki foto u VK ustanovlen")


try:
    _install()
except Exception:
    pass