# -*- coding: utf-8 -*-
"""Zagruzka fotografij v VK + čin gonski zapisi sostoyaniya.

Chto vyjasnili logi (19.12.2026):
  * u nas token soobščestva; s nim nedostupny photos.getWallUploadServer,
    photos.getUploadServer, wall.get, wall.edit (oshibka 27);
  * photos.getMessagesUploadServer + photos.saveMessagesPhoto — rabotaet, no foto
    kladyatsja v al'bom -64 (bez al'boma), i wall.post takoe vkladenie ignoriruet:
    post vyhodit s tekstom, kartinki net;
  * zalivka fayla inogda otvečaet 405 Not Allowed — eto trotting VK, nado
    povtorjat' s pauzoj;
  * parallel'naja zapis state.json iz dvuh processov (avtoposting + events)
    padaet s oshibkoj '/data/state.json.tmp' — oba processa pishut v odin
    vremennyj fajl.

Zdes:
  1) zalivka s retry (3 popytki, pauza) na 405 i drugih oshibkah;
  2) vklad stroitsja iz realnogo otveta VK (owner_id + id + access_key);
  3) proverka rezul'tata čerez wall.getById / posts.getById;
  4) avtoposting VK idet čerez novyj put, a ne čerez staruyu zagruzku;
  5) state.json pishetsja v unikal'nyj vremennyj fajl processa — bez gonki;
  6) pošagnyj log VK-FOTO:.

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

MARKER = "/data/vk_test_done6"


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
        return json.dumps(obj, ensure_ascii=False)[:400]
    except Exception:
        return str(obj)[:400]


def _atts_of(res):
    try:
        return res.get("attachments") or []
    except Exception:
        return []


def _send_file(upload_url, path, tries=3):
    """Zalivaet fajl na server VK s retry: VK otvečaet 405 (trotting)."""
    for attempt in range(1, tries + 1):
        try:
            boundary = "----DSBVK" + str(int(time.time() * 1000))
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
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            _say("zalivka fayla ne udelasya (popytka %d/%d): %s" % (attempt, tries, str(e)[:120]))
            if attempt < tries:
                time.sleep(4 * attempt)
    return None


def _try_path_a(vkpub, path, gid):
    """PUT A: al'bom soobščestva — photos.getUploadServer + photos.save."""
    ok, res = vkpub._call("photos.getUploadServer", {"album_id": -int(gid)}, timeout=45)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("PUT A: photos.getUploadServer net: %s" % _short(res))
        return None
    up = _send_file(res["upload_url"], path)
    if not up:
        return None
    ok2, res2 = vkpub._call("photos.save", {"group_id": gid, "photo": up.get("photo"),
                                            "server": up.get("server"), "hash": up.get("hash")}, timeout=60)
    if not ok2:
        _say("PUT A: photos.save net: %s" % _short(res2))
        return None
    item = res2.get("photo") if isinstance(res2, dict) else None
    if isinstance(res2, list) and res2:
        item = res2[0]
    if not item:
        _say("PUT A: photos.save vernul pusto: %s" % _short(res2))
        return None
    _say("PUT A: sohraneno id=%s owner_id=%s album_id=%s" % (
        item.get("id"), item.get("owner_id"), item.get("album_id")))
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid))}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
    except Exception:
        return None


def _try_path_b(vkpub, path, gid):
    """PUT B: soobščenija — photos.getMessagesUploadServer + photos.saveMessagesPhoto."""
    ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("PUT B: getMessagesUploadServer net: %s" % _short(res))
        return None
    up = _send_file(res["upload_url"], path)
    if not up:
        return None
    ok2, res2 = vkpub._call("photos.saveMessagesPhoto",
                            {"group_id": gid, "photo": up.get("photo"),
                             "server": up.get("server"), "hash": up.get("hash")}, timeout=60)
    if not ok2:
        _say("PUT B: saveMessagesPhoto net: %s" % _short(res2))
        return None
    item = res2.get("photo") if isinstance(res2, dict) else None
    if isinstance(res2, list) and res2:
        item = res2[0]
    if not item:
        _say("PUT B: saveMessagesPhoto vernul pusto: %s" % _short(res2))
        return None
    _say("PUT B: sohraneno id=%s owner_id=%s album_id=%s access_key=%s" % (
        item.get("id"), item.get("owner_id"), item.get("album_id"), item.get("access_key")))
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid)),
               "album_id": item.get("album_id")}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
    except Exception:
        return None


def _attachment_variants(item, gid):
    pid = item["id"]
    owner = item["owner_id"]
    variants = []
    variants.append("photo%d_%d" % (owner, pid))
    if item.get("access_key"):
        variants.append("photo%d_%d_%s" % (owner, pid, item["access_key"]))
    variants.append(json.dumps({"type": "photo", "owner_id": owner, "id": pid,
                                "album_id": item.get("album_id", -1)}, ensure_ascii=False))
    if gid.isdigit():
        variants.append("photo-%s_%d" % (gid, pid))
    return variants


def _verify(vkpub, gid, post_id):
    """Proverjaet, est li u poste realno vklady."""
    for meth in ("wall.getById", "posts.getById"):
        ok, res = vkpub._call(meth, {"owner_id": -int(gid), "post_id": post_id, "extended": 1}, timeout=45)
        if ok and _atts_of(res):
            _say("PROVERKA %s: vkladov=%d — kartinka EST" % (meth, len(_atts_of(res))))
            return True
        _say("PROVERKA %s: net vkladov %s" % (meth, _short(res)))
    return False


def _publish(vkpub, text, cover):
    """Publikuet post s foto: put A, zatem put B, vse varianty vklada."""
    gid = vkpub._group()
    params = {"owner_id": -int(gid), "message": vkpub.to_vk_text(text)}
    for name, fn in (("A", _try_path_a), ("B", _try_path_b)):
        item = fn(vkpub, cover, gid)
        if not item:
            continue
        for v in _attachment_variants(item, gid):
            p = dict(params)
            p["attachments"] = v
            ok, res = vkpub._call("wall.post", p, timeout=60)
            post_id = res.get("post_id") if isinstance(res, dict) else None
            _say("PUT %s, vklad %s: ok=%s post_id=%s %s" % (name, v[:60], ok, post_id, _short(res)))
            if not ok or not post_id:
                continue
            if _verify(vkpub, gid, post_id):
                _say("USPEH: post %s s KARTINKOJ, put %s" % (post_id, name))
                return ok, res
        _say("PUT %s: ni odin vklad ne pokazalsja" % name)
    _say("VNEDRENIE: kartinka ne prikrylas")
    return vkpub._call("wall.post", params, timeout=60)


def _install_vk(vkpub):
    """Perekryvaet zakruzku foto tak, čtoby oba puti i proverka ušli v post."""
    orig_post = vkpub.post

    def post(text, photos=None, dry_run=False):
        if dry_run:
            return orig_post(text, photos=photos, dry_run=True)
        if photos:
            paths = [photos] if isinstance(photos, str) else list(photos)
            paths = [p for p in paths if p and os.path.exists(p)]
            if paths:
                return _publish(vkpub, text, paths[0])
        return orig_post(text, photos=photos, dry_run=dry_run)

    vkpub.post = post
    vkpub._post_with_photo = _publish
    _say("patch zagruzki foto u VK ustanovlen")


def _install_core():
    """Ustranyaet gonku za state.json: u kazhdogo processa svoj vremennyj fajl."""
    try:
        import core
    except Exception as e:
        _say("ne udalos importirovat core: %s" % str(e)[:120])
        return
    orig_save = core.save_state

    def save_state(s):
        path = core.STATE_PATH
        d = os.path.dirname(path) or "."
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
        tmp = "%s.tmp.%d" % (path, os.getpid())
        last = None
        for attempt in range(1, 4):
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(s, f, ensure_ascii=False, indent=1)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, path)
                return
            except Exception as e:
                last = e
                time.sleep(0.4 * attempt)
        _say("state.json ne zapisalsja: %s" % str(last)[:150])

    core.save_state = save_state
    _say("patch zapisi state.json (bez gonki) ustanovlen")


def _test_publish():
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
        ok, res = _publish(vkpub, text, cover)
        _say("probnyj post: ok=%s %s" % (ok, _short(res)))
    except Exception as e:
        _say("probnyj post: isklučenie %s" % str(e)[:200])
    try:
        os.makedirs(os.path.dirname(MARKER), exist_ok=True)
        open(MARKER, "w").write(str(int(time.time())))
    except Exception:
        pass


_install_core()
try:
    import vkpub as _vk
    _install_vk(_vk)
except Exception as e:
    _say("ne udalos importirovat vkpub: %s" % str(e)[:150])
_test_publish()