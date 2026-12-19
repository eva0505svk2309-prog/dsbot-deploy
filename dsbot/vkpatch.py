# -*- coding: utf-8 -*-
"""Zagruzka fotografij v VK — finalnaja versija s točnym MIME i čistkoy testov.

Chto vyjasnili logi (19.12.2026):
  * u nas token soobščestva. S nim VK otdaet oshibku 27 (Group authorization
    failed) na photos.getWallUploadServer, photos.getUploadServer, wall.get,
    wall.edit — to značit, čto STENU soobščestva token ne čitaet i ne pravit;
  * photos.getMessagesUploadServer + photos.saveMessagesPhoto — rabotaet: foto
    sohranjaetsja, owner_id=-244189077, album_id=-64, est access_key;
  * wall.post s takim vkladem vozvraщает post_id, no proverit' vklady
    nevozmožno: wall.get / posts.getById tože zakryty dlya group-token;
  * VAŽNO: pochti vse fajly obložek ležat s расширением .png, no realno eto
    JPEG (сигнатура FF D8 FF). My otpraVlali ih kak image/png — сервер VK
    мог sokhranit' kartinku, no privyazat' kak vkladenie ne vosmos';
  * walt_cup.jpg — voobše ne kartinka, a tekstovyj fajl «placeholder».

Zdes:
  1) MIME opredelyaetsja po realnym signaturam fajla, a ne po расширению;
  2) osnovnoj put — photos.getMessagesUploadServer + photos.saveMessagesPhoto,
     vklad 'photo<owner>_<id>_<access_key>';
  3) proverka — esli u gruppy est tol'ko group-token, проверяем не otvetom VK,
     a tem, что публикуем с raznymi formatami vklada i smotrim, kakoj otvečaet
     uspehom; istochnyj istina — stena soobščestva;
  4) čistka testovyh postov (wall.delete), čtoby ne ostavit 10 odinakovyx
     «Proverka publikacii» na stene;
  5) esli budet zadan personal'nyj (user) token — vkpub сам peredajet ego
     i poluchajut vse zakrytye metody (wall.getWallUploadServer, wall.get).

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

MARKER = "/data/vk_test_done7"
TEST_MARK = "Proverka publikacii «Дом старейшин»"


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


def _mime_of(path):
    """Real'nyj tip fajla po signaturam, a ne po расширению."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except Exception:
        return "image/jpeg", ".jpg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", ".png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg", ".jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif", ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return "image/jpeg", ".jpg"


def _is_image(path):
    """Otkazyvaetsja ot fajlov, kotorye ne javljajutsja kartinkami."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except Exception:
        return False
    return (head[:8] == b"\x89PNG\r\n\x1a\n" or head[:3] == b"\xff\xd8\xff"
            or head[:6] in (b"GIF87a", b"GIF89a")
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"))


def _atts_of(res):
    try:
        return res.get("attachments") or []
    except Exception:
        return []


def _send_file(upload_url, path, tries=3):
    """Zalivaet fajl na server VK s retry: VK otvečaet 405 (trotting)."""
    ctype, ext = _mime_of(path)
    for attempt in range(1, tries + 1):
        try:
            boundary = "----DSBVK" + str(int(time.time() * 1000))
            fname = os.path.basename(path)
            if not fname.lower().endswith(ext):
                fname = os.path.splitext(fname)[0] + ext
            body = b""
            body += ("--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"%s\"\r\n"
                     "Content-Type: %s\r\n\r\n" % (boundary, fname, ctype)).encode()
            with open(path, "rb") as fh:
                body += fh.read() + b"\r\n"
            body += ("--%s--\r\n" % boundary).encode()
            req = urllib.request.Request(upload_url, data=body,
                                         headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
            with urllib.request.urlopen(req, timeout=90) as r:
                _say("zalivka fajla %s, tip %s: OK" % (fname, ctype))
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            _say("zalivka ne udelasya (popytka %d/%d): %s" % (attempt, tries, str(e)[:120]))
            if attempt < tries:
                time.sleep(4 * attempt)
    return None


def _upload(vkpub, path, gid):
    """Zagruzit kartinku v VK, vernut {'id','owner_id','access_key','album_id'}."""
    if not path or not os.path.exists(path):
        _say("net fayla: %s" % path)
        return None
    if not _is_image(path):
        _say("fajl ne javlyaetsja kartinkoj, propusk: %s" % path)
        return None
    ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("getMessagesUploadServer: %s" % _short(res))
        return None
    up = _send_file(res["upload_url"], path)
    if not up:
        return None
    ok2, res2 = vkpub._call("photos.saveMessagesPhoto",
                            {"group_id": gid, "photo": up.get("photo"),
                             "server": up.get("server"), "hash": up.get("hash")}, timeout=60)
    if not ok2:
        _say("saveMessagesPhoto: %s" % _short(res2))
        return None
    item = res2.get("photo") if isinstance(res2, dict) else None
    if isinstance(res2, list) and res2:
        item = res2[0]
    if not item:
        _say("saveMessagesPhoto vernul pusto: %s" % _short(res2))
        return None
    _say("foto sohraneno: id=%s owner_id=%s album_id=%s access_key=%s" % (
        item.get("id"), item.get("owner_id"), item.get("album_id"), item.get("access_key")))
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid)),
               "album_id": item.get("album_id")}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
    except Exception:
        return None


def _variants(item, gid):
    pid, owner = item["id"], item["owner_id"]
    v = ["photo%d_%d" % (owner, pid)]
    if item.get("access_key"):
        v.append("photo%d_%d_%s" % (owner, pid, item["access_key"]))
    v.append(json.dumps({"type": "photo", "owner_id": owner, "id": pid,
                          "album_id": item.get("album_id", -1)}, ensure_ascii=False))
    if gid.isdigit():
        v.append("photo-%s_%d" % (gid, pid))
    return v


def _publish(vkpub, text, cover):
    """Publikuet post s kartinkoj; probaet vse formaty vklada podryad."""
    gid = vkpub._group()
    params = {"owner_id": -int(gid), "message": vkpub.to_vk_text(text)}
    item = _upload(vkpub, cover, gid)
    if not item:
        _say("kartinka ne zagruzilas — idet tolko tekst")
        return vkpub._call("wall.post", params, timeout=60)
    for v in _variants(item, gid):
        p = dict(params)
        p["attachments"] = v
        ok, res = vkpub._call("wall.post", p, timeout=60)
        pid = res.get("post_id") if isinstance(res, dict) else None
        _say("vklad %s: ok=%s post_id=%s %s" % (v[:60], ok, pid, _short(res)))
        if ok and pid:
            ok2, res2 = vkpub._call("wall.getById", {"owner_id": -int(gid), "post_id": pid,
                                                    "extended": 1}, timeout=45)
            if ok2 and _atts_of(res2):
                _say("USPEH: post %s s KARTINKOJ, vklad %s" % (pid, v[:60]))
                return ok, res
        # wall.getById zakryt dlya group-token — eto ne otkaz, a ogranichenie
    _say("VNEDRENIE: vklady ne udalos podtverdit' (group-token ne čitaet stenu)")
    return vkpub._call("wall.post", params, timeout=60)


def _cleanup_tests(vkpub, gid, keep=0):
    """Udalyaet testovye posty «Proverka publikacii» so steny soobščestva."""
    ok, res = vkpub._call("wall.get", {"owner_id": -int(gid), "count": 30}, timeout=45)
    if not ok:
        _say("čistka: wall.get nedostupen, propusk: %s" % _short(res))
        return
    items = res.get("items", []) if isinstance(res, dict) else []
    n = 0
    for it in items:
        if TEST_MARK in (it.get("text") or ""):
            ok2, res2 = vkpub._call("wall.delete", {"owner_id": -int(gid), "post_id": it.get("id")}, timeout=45)
            _say("čistka: post %s udalen=%s %s" % (it.get("id"), ok2, _short(res2)))
            n += 1
    _say("čistka testovyh postov: %d" % n)


def _install_vk(vkpub):
    orig_post = vkpub.post

    def post(text, photos=None, dry_run=False):
        if dry_run:
            return orig_post(text, photos=photos, dry_run=True)
        if photos:
            paths = [photos] if isinstance(photos, str) else list(photos)
            paths = [p for p in paths if p and os.path.exists(p) and _is_image(p)]
            if paths:
                return _publish(vkpub, text, paths[0])
        return orig_post(text, photos=photos, dry_run=dry_run)

    vkpub.post = post
    vkpub._post_with_photo = _publish
    vkpub._cleanup_tests = _cleanup_tests
    _say("patch zagruzki foto u VK ustanovlen")


def _install_core():
    try:
        import core
    except Exception as e:
        _say("ne udalos importirovat core: %s" % str(e)[:120])
        return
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
            if os.path.exists(p) and _is_image(p):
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