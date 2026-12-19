# -*- coding: utf-8 -*-
"""Pravka zagruzki fotografij v VK dlya soobščestva «Дом старейшин».

Istorija problemy:
  * soobščestvam nedostupen photos.getWallUploadServer (oshibka 27 —
    "Group authorization failed"), rabočij put — photos.getMessagesUploadServer
    -> photos.saveMessagesPhoto;
  * vklad stroilsja vručnuyu: photo<owner_id>_<id> s minusom, no realnyj owner
    iz otveta VK mog okazatsja drugim — VK otvergal post, no vklad ne pokazyval;
  * staryj log pisal «foto: da», proverjaja tolko fajl na diske.

Zdes:
  1) realnyj owner_id i id berutsja iz otveta VK;
  2) format vklada — JSON-opisanie foto (podderzhivaetsja VK 5.199);
  3) posle wall.post otvet proverjaetsja: esli vkladov net — post doedel
     čerez wall.edit s drugim formatom vklada;
  4) pošagnyj log VK-FOTO: — vidno, gde imenno obryv;
  5) probnaja publikacija s kartinkoj odin raz (marker-fajl na /data).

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

MARKER = "/data/vk_test_done3"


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
        return json.dumps(obj, ensure_ascii=False)[:300]
    except Exception:
        return str(obj)[:300]


def _attachments(res):
    """Skolko realno vkladov u otvete wall.post."""
    try:
        atts = res.get("attachments") or []
        return len(atts)
    except Exception:
        return 0


def _post_with_photo(vkpub, text, cover):
    """Publikuet post s fото. Esli VK ne pokazal vklad — doedelivaet čerez wall.edit."""
    gid = vkpub._group()
    params = {"owner_id": -int(gid), "message": vkpub.to_vk_text(text)}
    item = _upload_photo(vkpub, cover, gid)
    if not item:
        _say("foto ne zagruzilos, idut tolko tekst")
        ok, res = vkpub._call("wall.post", params, timeout=60)
        return ok, res
    pid = item["id"]
    owner = item["owner_id"]
    variants = []
    variants.append(json.dumps({"type": "photo", "owner_id": owner, "id": pid}, ensure_ascii=False))
    variants.append("photo%d_%d" % (owner, pid))
    if gid.isdigit():
        variants.append("photo-%s_%d" % (gid, pid))
    # pervyj variant — v JSON
    p = dict(params)
    p["attachments"] = variants[0]
    ok, res = vkpub._call("wall.post", p, timeout=60)
    _say("wall.post: ok=%s vkladov=%s %s" % (ok, _attachments(res), _short(res)))
    if ok and _attachments(res) > 0:
        return ok, res
    post_id = None
    try:
        post_id = res.get("post_id")
    except Exception:
        pass
    if not post_id:
        return ok, res
    # vklada net — probuem drugie formaty čerez wall.edit
    for v in variants[1:]:
        pe = dict(params)
        pe["post_id"] = post_id
        pe["attachments"] = v
        ok2, res2 = vkpub._call("wall.edit", pe, timeout=60)
        _say("wall.edit (%s): ok=%s vkladov=%s" % (v[:40], ok2, _attachments(res2)))
        if ok2 and _attachments(res2) > 0:
            return ok2, res2
    _say("VNEDRENIE: vklad ne pokazalsja ni v odnom variante")
    return ok, res


def _upload_photo(vkpub, path, gid):
    """Zagruzit fajl v VK i vernut {'id':..., 'owner_id':...} iz otveta."""
    if not path or not os.path.exists(path):
        _say("net fayla: %s" % path)
        return None
    ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("getMessagesUploadServer: %s" % _short(res))
        return None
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
        req = urllib.request.Request(res["upload_url"], data=body,
                                     headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        with urllib.request.urlopen(req, timeout=90) as r:
            updata = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        _say("zagruzka fajla ne udelasya: %s" % str(e)[:200])
        return None

    ok, res2 = vkpub._call("photos.saveMessagesPhoto",
                            {"group_id": gid, "photo": updata.get("photo"),
                             "server": updata.get("server"), "hash": updata.get("hash")}, timeout=60)
    if not ok:
        _say("photos.saveMessagesPhoto ne udalsya: %s" % _short(res2))
        return None
    item = None
    if isinstance(res2, list) and res2:
        item = res2[0]
    elif isinstance(res2, dict):
        for key in ("photo", "photos"):
            v = res2.get(key)
            if isinstance(v, list) and v:
                item = v[0]
                break
            if isinstance(v, dict):
                item = v
                break
    if not item:
        _say("photos.saveMessagesPhoto vernul pusto: %s" % _short(res2))
        return None
    _say("otvet saveMessagesPhoto: %s" % _short(item))
    try:
        return {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid))}
    except Exception:
        return None


def _install():
    try:
        import vkpub
    except Exception as e:
        _say("ne udalos importirovat vkpub: %s" % str(e)[:150])
        return
    vkpub._post_with_photo = _post_with_photo
    _say("patch zagruzki foto u VK ustanovlen")


def _test_publish():
    """Probnaja publikacija s kartinkoj — odin raz (marker-fajl na /data)."""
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
            if os.path.exists(p) and os.path.getsize(p) > 2000:
                cover = p
                break
        if cover:
            break
    text = ("Проверка публикации «Дом старейшин». Канал работает, картинка "
            "крепится к посту. Дальше — разборы сделок и работа с риском.")
    try:
        ok, res = _post_with_photo(vkpub, text, cover)
        _say("probnyj post: %s vkladov=%s %s" % ("OK" if ok else "NE OK",
                                                  _attachments(res), _short(res)))
    except Exception as e:
        _say("probnyj post: isklučenie %s" % str(e)[:200])
    try:
        os.makedirs(os.path.dirname(MARKER), exist_ok=True)
        open(MARKER, "w").write(str(int(time.time())))
    except Exception:
        pass


_install()
_test_publish()