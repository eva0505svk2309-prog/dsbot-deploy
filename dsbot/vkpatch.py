# -*- coding: utf-8 -*-
"""Diagnostika vkladov v VK + ispravlenie zagruzki fotografij.

Chto vyjasnili logi:
  * soobščestvam nedostupen photos.getWallUploadServer (oshibka 27);
  * rabočij put — photos.getMessagesUploadServer -> photos.saveMessagesPhoto,
    VK vozvraщaet owner_id = -244189077, album_id = -64, access_key;
  * wall.post vozvraщaet tolko post_id, poetomu schitat vklady iz ego otveta
    bessmyslenno — nadobrat ih cherez wall.getById s extended=1;
  * wall.edit s community-tokenom ne proshyol — значит post uzhhe ne pravilsya.

Zdes:
  1) diagnostika: wall.getById po poslednim postam — skolko realno vkladov;
  2) publikacija s klassičeskim vkladom 'photo<owner>_<id>' pervym variantom
     (owner iz otveta VK), zapasnoj — JSON-opisanie foto;
  3) esli posle wall.post vkladov net — probaem wall.edit s access_key
     ('photo<owner>_<id>_<access_key>');
  4) pošagnyj log VK-FOTO:.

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

MARKER = "/data/vk_test_done4"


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
        return json.dumps(obj, ensure_ascii=False)[:600]
    except Exception:
        return str(obj)[:600]


def _atts_of(res):
    """Vklady iz otveta wall.getById/wall.edit."""
    try:
        return res.get("attachments") or []
    except Exception:
        return []


def _diag(vkpub, gid):
    """Smotret poslednie posty soobščestva i skolko u nih vkladov."""
    ok, res = vkpub._call("wall.get", {"owner_id": -int(gid), "count": 6, "extended": 1}, timeout=45)
    if not ok:
        _say("wall.get ne udalsya: %s" % _short(res))
        return
    items = res.get("items", []) if isinstance(res, dict) else []
    for it in items:
        atts = it.get("attachments") or []
        kinds = []
        for a in atts:
            if isinstance(a, dict):
                kinds.append(a.get("type"))
        _say("post %s: vkladov=%d %s | %s" % (it.get("id"), len(atts), kinds,
                                              (it.get("text") or "")[:60]))


def _post_with_photo(vkpub, text, cover):
    """Publikuet post s foto; esli vkladov net — doedelivaet čerez wall.edit."""
    gid = vkpub._group()
    params = {"owner_id": -int(gid), "message": vkpub.to_vk_text(text)}
    item = _upload_photo(vkpub, cover, gid)
    if not item:
        _say("foto ne zagruzilos, idut tolko tekst")
        return vkpub._call("wall.post", params, timeout=60)

    pid = item["id"]
    owner = item["owner_id"]
    akey = item.get("access_key")
    variants = []
    variants.append("photo%d_%d" % (owner, pid))
    if akey:
        variants.append("photo%d_%d_%s" % (owner, pid, akey))
    variants.append(json.dumps({"type": "photo", "owner_id": owner, "id": pid}, ensure_ascii=False))
    if gid.isdigit():
        variants.append("photo-%s_%d" % (gid, pid))

    p = dict(params)
    p["attachments"] = variants[0]
    ok, res = vkpub._call("wall.post", p, timeout=60)
    _say("wall.post vklad=%s: ok=%s %s" % (variants[0], ok, _short(res)))
    post_id = res.get("post_id") if isinstance(res, dict) else None
    if ok and post_id:
        ok2, res2 = vkpub._call("wall.getById",
                                 {"owner_id": -int(gid), "post_id": post_id, "extended": 1}, timeout=45)
        if ok2 and _atts_of(res2):
            _say("post %s: vkladov=%d — KARTINKA PRIKREPLENA" % (post_id, len(_atts_of(res2))))
            return ok, res
        _say("post %s: vkladov=0, probaem wall.edit" % post_id)
        for v in variants[1:]:
            pe = dict(params)
            pe["post_id"] = post_id
            pe["attachments"] = v
            ok2, res2 = vkpub._call("wall.edit", pe, timeout=60)
            _say("wall.edit vklad=%s: ok=%s %s" % (v[:50], ok2, _short(res2)))
            if ok2 and _atts_of(res2):
                _say("wall.edit uspešen, vkladov=%d" % len(_atts_of(res2)))
                return ok2, res2
        _say("VNEDRENIE: vklad ne pokazalsja")
    return ok, res


def _upload_photo(vkpub, path, gid):
    """Zagruzit fajl v VK i vernut {'id','owner_id','access_key'}."""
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
        _say("zagruzka fayla ne udelasya: %s" % str(e)[:200])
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
    _say("otvet saveMessagesPhoto: id=%s owner_id=%s album_id=%s access_key=%s" % (
        item.get("id"), item.get("owner_id"), item.get("album_id"), item.get("access_key")))
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid))}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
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
    try:
        if os.path.exists(MARKER):
            _diag_early()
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
    _diag(vkpub, gid)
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
        _say("probnyj post: ok=%s %s" % (ok, _short(res)))
    except Exception as e:
        _say("probnyj post: isklučenie %s" % str(e)[:200])
    try:
        os.makedirs(os.path.dirname(MARKER), exist_ok=True)
        open(MARKER, "w").write(str(int(time.time())))
    except Exception:
        pass


def _diag_early():
    try:
        import vkpub
        gid = vkpub._group()
        if gid:
            _diag(vkpub, gid)
    except Exception:
        pass


_install()
_test_publish()