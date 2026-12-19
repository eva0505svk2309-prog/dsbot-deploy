# -*- coding: utf-8 -*-
"""Zagruzka fotografij v VK — final: podderzhka personal'nogo tokena i čistka.

Kornevaja problema (vyyavleno 19.12.2026):
  * VK_TOKEN u nas — token soobščestva. S takim tokenom VK otdaet oshibku 27
    (Group authorization failed) na vse metody, kotorye NUZHNY dlja steny:
      photos.getWallUploadServer, photos.getUploadServer, wall.get, wall.edit,
      wall.getById;
  * edinstvennyj dostupnyj put — photos.getMessagesUploadServer +
    photos.saveMessagesPhoto: foto sohranjaetsja (owner_id=-244189077,
    album_id=-64, est access_key), wall.post prinimaet vklad 'photo<owner>_<id>'
    i vozvraщает post_id BEZ oshibki;
  * no proverit' rezul'tat group-token ne možet: wall.getById zakryt.
  * VMESTO TOGO sluchajno byli fajly obložek s扩展ением .png, realno JPEG —
    teper tip opredelyaetsja po signaturam fajla.

VJOD: esli zadan VK_USER_TOKEN (personal'nyj kljuch pol'zovatelya so pravami
photos, wall, groups) — ispol'zuetsja on: otkryvaetsja wall.getWallUploadServer
(zakladka v al'bom soobščestva), wall.get, wall.edit. V etom sluchae kartinka
krepitsya cherez klassičeskij put i verificruetsya.

Esli VK_USER_TOKEN ne zadan — rabotaem na group-token (zaglushka), no ТOGДА
nadezhnyj proverki net, i čistka testovyh postov tože nevozmožna.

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

MARKER = "/data/vk_test_done8"
TEST_MARK = "Proverka publikacii"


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


def _user_token():
    return os.environ.get("VK_USER_TOKEN", "").strip()


def _call_with(method, params, token, timeout=45):
    """Odin vycall VK API s ukazannym tokenom."""
    import urllib.parse
    p = {"access_token": token, "v": "5.199"}
    p.update({k: v for k, v in params.items() if v is not None})
    url = "https://api.vk.com/method/" + method + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return False, {"error_code": -1, "error_msg": str(e)[:200]}
    if "error" in data:
        return False, data["error"]
    return True, data.get("response")


def _send_file(upload_url, path, tries=3):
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
                _say("zalivka %s (%s): OK" % (fname, ctype))
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            _say("zalivka ne udelasya (%d/%d): %s" % (attempt, tries, str(e)[:110]))
            if attempt < tries:
                time.sleep(4 * attempt)
    return None


def _upload_user(vkpub, path, gid):
    """Zagruzka čerez personal'nyj token: al'bom soobščestva + photos.save."""
    tok = _user_token()
    ok, res = _call_with("photos.getWallUploadServer", {"group_id": gid}, tok)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("USER-PUT: getWallUploadServer net: %s" % _short(res))
        return None
    up = _send_file(res["upload_url"], path)
    if not up:
        return None
    ok2, res2 = _call_with("photos.saveWallPhoto",
                            {"group_id": gid, "photo": up.get("photo"),
                             "server": up.get("server"), "hash": up.get("hash")}, tok)
    if not ok2:
        _say("USER-PUT: saveWallPhoto net: %s" % _short(res2))
        return None
    item = res2.get("photo") if isinstance(res2, dict) else None
    if isinstance(res2, list) and res2:
        item = res2[0]
    if not item:
        _say("USER-PUT: saveWallPhoto vernul pusto: %s" % _short(res2))
        return None
    _say("USER-PUT: foto sohraneno id=%s owner_id=%s album_id=%s" % (
        item.get("id"), item.get("owner_id"), item.get("album_id")))
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid))}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
    except Exception:
        return None


def _upload_group(vkpub, path, gid):
    """Zagruzka tokenom soobščestva: soobščenija + saveMessagesPhoto."""
    ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("GROUP-PUT: getMessagesUploadServer net: %s" % _short(res))
        return None
    up = _send_file(res["upload_url"], path)
    if not up:
        return None
    ok2, res2 = vkpub._call("photos.saveMessagesPhoto",
                            {"group_id": gid, "photo": up.get("photo"),
                             "server": up.get("server"), "hash": up.get("hash")}, timeout=60)
    if not ok2:
        _say("GROUP-PUT: saveMessagesPhoto net: %s" % _short(res2))
        return None
    item = res2.get("photo") if isinstance(res2, dict) else None
    if isinstance(res2, list) and res2:
        item = res2[0]
    if not item:
        _say("GROUP-PUT: saveMessagesPhoto vernul pusto: %s" % _short(res2))
        return None
    _say("GROUP-PUT: foto sohraneno id=%s owner_id=%s album_id=%s access_key=%s" % (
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


def _verify_user(gid, post_id):
    """Proverka personal'nym tokenom: skolko realno vkladov u poste."""
    tok = _user_token()
    ok, res = _call_with("wall.getById", {"owner_id": -int(gid), "post_id": post_id,
                                          "extended": 1}, tok)
    if ok and _atts_of(res):
        _say("PROVERKA (user-token): vkladov=%d — KARTINKA EST" % len(_atts_of(res)))
        return True
    _say("PROVERKA (user-token): net vkladov %s" % _short(res))
    return False


def _publish(vkpub, text, cover):
    """Publikuet post s kartinkoj. Esli est personal'nyj token — probuem snachala
    klassičeskij put cherez nego, inače gruppovoj."""
    gid = vkpub._group()
    params = {"owner_id": -int(gid), "message": vkpub.to_vk_text(text)}
    paths = []
    if _user_token():
        paths.append(("USER", lambda: _upload_user(vkpub, cover, gid)))
    paths.append(("GROUP", lambda: _upload_group(vkpub, cover, gid)))
    for name, fn in paths:
        item = fn()
        if not item:
            continue
        for v in _variants(item, gid):
            p = dict(params)
            p["attachments"] = v
            if name == "USER":
                ok, res = _call_with("wall.post", p, _user_token(), timeout=60)
            else:
                ok, res = vkpub._call("wall.post", p, timeout=60)
            pid = res.get("post_id") if isinstance(res, dict) else None
            _say("%s, vklad %s: ok=%s post_id=%s %s" % (name, v[:55], ok, pid, _short(res)))
            if not ok or not pid:
                continue
            if _user_token() and _verify_user(gid, pid):
                _say("USPEH: post %s s KARTINKOJ (put %s)" % (pid, name))
                return ok, res
        _say("%s: vklad ne podtveržden" % name)
    _say("VNEDRENIE: kartinka ne prikrylas")
    return vkpub._call("wall.post", params, timeout=60)


def _cleanup_tests(gid):
    """Udalyaet testovye posty so steny (nuzhen personal'nyj token)."""
    tok = _user_token()
    if not tok:
        _say("čistka: VK_USER_TOKEN ne zadan — čistka nedostupna")
        return 0
    ok, res = _call_with("wall.get", {"owner_id": -int(gid), "count": 40}, tok)
    if not ok:
        _say("čistka: wall.get net %s" % _short(res))
        return 0
    items = res.get("items", []) if isinstance(res, dict) else []
    n = 0
    for it in items:
        if TEST_MARK in (it.get("text") or ""):
            ok2, res2 = _call_with("wall.delete",
                                    {"owner_id": -int(gid), "post_id": it.get("id")}, tok)
            _say("čistka: post %s udalen=%s" % (it.get("id"), ok2))
            n += 1
    _say("čistka testovyh postov: %d" % n)
    return n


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
    _say("patch zagruzki foto u VK ustanovlen (personal'nyj token: %s)" % (
        "est" if _user_token() else "net"))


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