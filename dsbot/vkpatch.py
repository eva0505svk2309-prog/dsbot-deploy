# -*- coding: utf-8 -*-
"""Pravka zagruzki fotografij v VK dlya soobščestva «Дом старейшин».

Pochemu: staryj kod bral owner_id iz otveta VK API i podstavlyal ego v
vklad photo<owner_id>_<id>. Esli owner_id okazyvalsya položitelnyj,
vklad uhodil bitym — fotografija ne prikreplyalas, a post uxodil pustym.
Log pri etom pisal «foto: da», potomu čto proverjalsya tolko fajl na diske.

Zdes:
  1) osnovnaja shema: photos.getWallUploadServer -> photos.saveWallPhoto;
  2) zapasnoj put: photos.getMessagesUploadServer -> photos.saveMessagesPhoto;
  3) owner_id v vklade vsegda ID soobščestva so znakom minus;
  4) pošagnyj log VK-FOTO: — vidno, gde imenno obryv;
  5) probnaja publikacija s kartinkoj pri pervom starte (marker-fajl),
     čtoby srazu proverit, čto foto realno doeždjat do steny.

Podklyučaetsja v start-komande servisa:
  python -c "import vkpatch, railway_main; railway_main.main()"
"""
import os
import sys
import json
import time
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

MARKER = "/data/vk_test_done"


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


def _short(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)[:240]
    except Exception:
        return str(obj)[:240]


def _upload_photos(token, paths):
    """Zagruzka fotografij na stenu soobščestva. Vernet spisok 'photo<owner>_<id>'."""
    import vkpub
    gid = vkpub._group()
    out = []
    for path in paths or []:
        if not path or not os.path.exists(path):
            _say("net fayla: %s" % path)
            continue
        item = None
        # --- osnovnoj put: stena soobščestva ---
        ok, res = vkpub._call("photos.getWallUploadServer", {"group_id": gid}, timeout=45)
        if ok and isinstance(res, dict) and res.get("upload_url"):
            item = _save(vkpub, path, res.get("upload_url"), gid, "wall")
        else:
            _say("getWallUploadServer: %s" % _short(res))
        # --- zapasnoj put: soobščestvo ---
        if not item:
            ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
            if ok and isinstance(res, dict) and res.get("upload_url"):
                item = _save(vkpub, path, res.get("upload_url"), gid, "messages")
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


def _save(vkpub, path, upload_url, gid, kind):
    """Zalivaet fajl na server VK i sohranjaet fotografiyu."""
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
    ok, res = vkpub._call(method, {"group_id": gid, "photo": updata.get("photo"),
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


def _test_publish():
    """Probnaja publikacija s kartinkoj — odin raz, c marker-fajlom na /data."""
    try:
        if os.path.exists(MARKER):
            return
    except Exception:
        pass
    try:
        import vkpub
    except Exception as e:
        _say("probnyj post ne sobralsya: %s" % str(e)[:150])
        return
    gid = vkpub._group()
    if not gid:
        _say("probnyj post: VK_GROUP_ID ne zadan")
        return
    os.environ["VK_GROUP_ID"] = str(gid)
    covers = os.path.join(BASE, "covers")
    cover = None
    for name in ("vk_banner_channel", "rub_analysis", "elder_banner"):
        for ext in (".jpg", ".png", ".jpeg"):
            p = os.path.join(covers, name + ext)
            if os.path.exists(p):
                cover = p
                break
        if cover:
            break
    text = ("Проверка публикации «Дом старейшин». Канал работает, картинка "
            "крепится к посту. Дальше — разборы сделок и работа с риском.")
    try:
        ok, res = vkpub.post(text, photos=[cover] if cover else None)
        _say("probnyj post: %s %s" % ("OK" if ok else "NE OK", _short(res)))
    except Exception as e:
        _say("probnyj post: isklučenie %s" % str(e)[:200])
    try:
        os.makedirs(os.path.dirname(MARKER), exist_ok=True)
        open(MARKER, "w").write(str(int(time.time())))
    except Exception:
        pass


_install()
_test_publish()
