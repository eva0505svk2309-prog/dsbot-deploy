# -*- coding: utf-8 -*-
"""Pravka zagruzki fotografij v VK dlya soobščestva «Дом старейшин».

Istorija problemy:
  * staraja shema brala owner_id iz otveta VK API i podstavlyala ego v
    vklad photo<owner_id>_<id>; pri položitelnom owner_id vklad uhodil bitym;
  * metod photos.getWallUploadServer soobščestvam nedostupen (oshibka 27 —
    "Group authorization failed"), poetomu edinstvennyj rabočij put —
    photos.getMessagesUploadServer -> photos.saveMessagesPhoto;
  * foto zagružalos, no owner_id v vklade prisvoivalsja vručnuyu (s minusom),
    a realnyj owner iz otveta VK mog byt drugim — VK tогда otvergal vklad
    i post vyxodil bez kartinki.

Zdes:
  1) vklad stroitsja iz realnogo otveta VK: owner_id i id berutsja kak est;
  2) esli owner_id v otvete otlichaetsja, probuemy vklady v oboih napravlenijax
     (so znakom minus i so znakom plus) — VK prinimaet tot, kotoryj veren;
  3) zapasnoj format vklada — JSON-obekt tipa photo (podderzhivaetsja VK 5.199);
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

MARKER = "/data/vk_test_done2"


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


def _upload_photos(token, paths):
    """Zagruzka fotografij na stenu soobščestva.

    Vernet spisok vkladov gotovyh k wall.post. Pervyj variant — klassičeskaja
    stroka 'photo<owner>_<id>'; zapasnoj — JSON-opisanie foto.
    """
    import vkpub
    gid = vkpub._group()
    out = []
    for path in paths or []:
        if not path or not os.path.exists(path):
            _say("net fayla: %s" % path)
            continue
        item = None
        # --- soobščestvu dostupen tolko put čerez soobščenija ---
        ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
        if ok and isinstance(res, dict) and res.get("upload_url"):
            item = _save(vkpub, path, res.get("upload_url"), gid)
        else:
            _say("getMessagesUploadServer: %s" % _short(res))
        if not item:
            continue
        pid = item.get("id")
        owner = item.get("owner_id")
        if pid is None or owner is None:
            _say("net id/owner_id u otvete: %s" % _short(item))
            continue
        try:
            owner = int(owner)
        except Exception:
            owner = int(gid)
        gid_int = int(gid) if str(gid).isdigit() else 0
        # realnyj owner iz VK + variant so znakom minus (stena soobščestva)
        cands = []
        for o in (owner, -abs(owner), -gid_int if gid_int else owner, abs(owner)):
            if o and o not in [c[0] for c in cands]:
                cands.append((o, pid))
        atts = ["photo%d_%d" % (o, i) for o, i in cands]
        # zapasnoj variant: JSON-opisanie foto
        atts.append(json.dumps({"type": "photo", "owner_id": owner, "id": pid, "album_id": -1},
                               ensure_ascii=False))
        _say("foto sohraneno: id=%s owner_id=%s -> vklady %s" % (pid, owner, atts[:2]))
        out.extend(atts)
    return out


def _save(vkpub, path, upload_url, gid):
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
        _say("zagruzka fayla ne udelasya: %s" % str(e)[:200])
        return None

    ok, res = vkpub._call("photos.saveMessagesPhoto",
                           {"group_id": gid, "photo": updata.get("photo"),
                            "server": updata.get("server"), "hash": updata.get("hash")}, timeout=60)
    if not ok:
        _say("photos.saveMessagesPhoto ne udalsya: %s" % _short(res))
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
        _say("photos.saveMessagesPhoto vernul pusto: %s" % _short(res))
    else:
        _say("otvet saveMessagesPhoto: %s" % _short(item))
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