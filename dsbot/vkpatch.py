# -*- coding: utf-8 -*-
"""VK: zagruzka kartinok na stenu + OAuth-prpriem personal'nogo tokena.

SITUACIJA (19.12.2026)
  VK_TOKEN u nas — kl'ič soobščestva. S takim kl'ičom VK otdaet oshibku 27
  («Group authorization failed») na vse metody, kotorye NUZHNY dlja steny:
    photos.getWallUploadServer, photos.getUploadServer, photos.save,
    photos.get, photos.getAlbums, wall.get, wall.edit, wall.getById.
  Edinstvennyj dostupnyj put s gruppovym kl'ičom —
    photos.getMessagesUploadServer + photos.saveMessagesPhoto:
  foto sohranjaetsja (owner_id=-<gid>, album_id=-64, est access_key), no
  wall.post takoe vkladenie ignoriruet — post vyhodit tol'ko s tekstom.
  Eto ogranichenie prav KL'ičA, ne kod.

RESHENIE
  1) Pol'zovatel' sozdast Standalone-prilozhenie v servise avtorizacii VK ID
     i prišlet mne ID prilozheniya + secret key.
  2) My formiruem URL avtorizacii s scope=photos,wall,offline,groups
     (offline → token ne istekaet).
  3) Pol'zovatel' otkryvaet ssylku i zhmyvaet «Razrešit'» → VK otdast kod
     na /oauth/vk?code=... → server menyaet kod na token, sohranyaet ego
     v /data/vk_user_token.json i podstanovit v okruzhenie.
  4) S takim tokenom rabotaet polnyj klassičeskij put:
     photos.getWallUploadServer → upload → photos.saveWallPhoto → wall.post
     s vkladem 'photo<owner>_<id>'.
  5) Esli personal'nogo tokena ešče net — avtoposting idet čerez zapasnoj
     put: v tekst posta vstaetsja ssylka na /cover/<imja>, VK sam risuet
     preview kartinki. Rabotaet s lyubym kl'ičom.

  + /cover/<imja> — razdaet oblozhku s servera (dlja ssylok v postah).
  + /oauth/vk — priem OAuth-koda.
  + state.json pishetsja v unikal'nyj vremennyj fajl processa (bez gonki).

Podklyučaetsja v start-komande servisa:
  python -c "import vkpatch, railway_main; railway_main.main()"
"""
import os
import sys
import json
import time
import urllib.request
import urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

TOKEN_FILE = "/data/vk_user_token.json"
COVER_DIR = os.path.join(BASE, "covers")
REDIRECT = "https://bot.domstareishin.ru/oauth/vk"
PUBLIC_BASE = "https://bot.domstareishin.ru"
TEST_MARK = "Proverka publikacii"


def _say(msg):
    try:
        import core
        core.log("VK:", msg)
    except Exception:
        try:
            sys.stdout.write("[VK] %s\n" % msg)
            sys.stdout.flush()
        except Exception:
            pass


def _short(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)[:350]
    except Exception:
        return str(obj)[:350]


# ---------------------------------------------------------------- token


def _app_id():
    return os.environ.get("VK_APP_ID", "").strip()


def _app_secret():
    return os.environ.get("VK_APP_SECRET", "").strip()


def _store_token(token):
    try:
        os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            json.dump({"token": token, "at": int(time.time())}, f)
        os.environ["VK_USER_TOKEN"] = token
        _say("personal'nyj token sohranen")
        return True
    except Exception as e:
        _say("token sohranit ne udalosya: %s" % str(e)[:140])
        return False


def user_token():
    """Personal'nyj token: iz faila ( prioritet) ili iz okruzheniya."""
    try:
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE, encoding="utf-8") as f:
                t = (json.load(f) or {}).get("token")
            if t:
                os.environ["VK_USER_TOKEN"] = t
                return t
    except Exception:
        pass
    return os.environ.get("VK_USER_TOKEN", "").strip()


def _exchange_code(code):
    app_id, secret = _app_id(), _app_secret()
    if not app_id or not secret:
        return None, "VK_APP_ID/VK_APP_SECRET ne zadany"
    params = {"client_id": app_id, "client_secret": secret, "code": code,
              "redirect_uri": REDIRECT, "grant_type": "authorization_code"}
    url = "https://oauth.vk.com/access_token?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=45) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return None, str(e)[:200]
    if "access_token" in data:
        return data["access_token"], "ok"
    return None, _short(data)


def auth_url():
    app_id = _app_id()
    if not app_id:
        return None
    q = {"client_id": app_id, "redirect_uri": REDIRECT,
         "scope": "photos,wall,offline,groups", "response_type": "code", "v": "5.199"}
    return "https://oauth.vk.com/authorize?" + urllib.parse.urlencode(q)


def handle_oauth(query):
    """Obrabatyvaet /oauth/vk?code=... . vozvraщает (status, html)."""
    code = ""
    for part in query.split("&"):
        if part.startswith("code="):
            code = urllib.parse.unquote(part[5:])
    if not code:
        url = auth_url()
        link = ("<a href='%s'>Разрешить доступ ВКонтакте</a>" % url) if url else \
               "ссылка появится после создания приложения"
        return 400, ("<html><body style='font-family:sans-serif;padding:24px'>"
                     "<h3>VK OAuth</h3><p>Нужен код авторизации. Откройте ссылку "
                     "и подтвердите доступ:</p><p>%s</p>"
                     "<p>Если ссылки нет — пришлите ID приложения и секретный ключ.</p>"
                     "</body></html>" % link)
    token, err = _exchange_code(code)
    if not token:
        _say("obmen koda ne udalsya: %s" % err)
        return 400, ("<html><body style='font-family:sans-serif;padding:24px'>"
                     "<h3>Не получилось обменять код на токен</h3><p>%s</p>"
                     "<p>Пришлите ID приложения и секретный ключ.</p></body></html>" % err)
    _store_token(token)
    return 200, ("<html><body style='font-family:sans-serif;padding:24px'>"
                 "<h3>Готово — токен получен и сохранён</h3>"
                 "<p>Картинки теперь прикрепляются к постам, тестовые посты "
                 "я удалю. Можно закрыть страницу.</p></body></html>")


# ---------------------------------------------------------------- obrazy


def mime_of(path):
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


def is_image(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except Exception:
        return False
    return (head[:8] == b"\x89PNG\r\n\x1a\n" or head[:3] == b"\xff\xd8\xff"
            or head[:6] in (b"GIF87a", b"GIF89a")
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"))


def cover_path(name):
    name = (name or "").strip()
    if not name:
        return None
    base = os.path.basename(name)
    for ext in ("", ".png", ".jpg", ".jpeg"):
        p = os.path.join(COVER_DIR, base + ext)
        if os.path.exists(p) and os.path.getsize(p) > 1000 and is_image(p):
            return p
    return None


def cover_url(name):
    return PUBLIC_BASE + "/cover/" + urllib.parse.quote(os.path.basename(name))


# ---------------------------------------------------------------- VK API


def call_with(method, params, token, timeout=45):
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


def send_file(upload_url, path, tries=3):
    """Zalivaet fajl na server VK s retry: VK otvečaet 405 (trotting)."""
    ctype, ext = mime_of(path)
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
            req = urllib.request.Request(
                upload_url, data=body,
                headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
            with urllib.request.urlopen(req, timeout=90) as r:
                _say("zalivka %s (%s): OK" % (fname, ctype))
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            _say("zalivka ne udelasya (%d/%d): %s" % (attempt, tries, str(e)[:110]))
            if attempt < tries:
                time.sleep(4 * attempt)
    return None


def upload_wall(vkpub, path, gid):
    """Polnyj put s personal'nym tokenom: zagruzka v al'bom soobščestva."""
    tok = user_token()
    if not tok:
        return None
    ok, res = call_with("photos.getWallUploadServer", {"group_id": gid}, tok)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("getWallUploadServer: %s" % _short(res))
        return None
    up = send_file(res["upload_url"], path)
    if not up:
        return None
    ok2, res2 = call_with("photos.saveWallPhoto",
                           {"group_id": gid, "photo": up.get("photo"),
                            "server": up.get("server"), "hash": up.get("hash")}, tok)
    if not ok2:
        _say("saveWallPhoto: %s" % _short(res2))
        return None
    item = res2.get("photo") if isinstance(res2, dict) else None
    if isinstance(res2, list) and res2:
        item = res2[0]
    if not item:
        _say("saveWallPhoto vernul pusto: %s" % _short(res2))
        return None
    _say("kartinka sohranena na stenu: id=%s owner_id=%s" % (
        item.get("id"), item.get("owner_id")))
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid))}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
    except Exception:
        return None


def upload_messages(vkpub, path, gid):
    """Zapasnoj put s gruppovym kl'ičom: soobščenija + saveMessagesPhoto."""
    ok, res = vkpub._call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
    if not ok or not isinstance(res, dict) or not res.get("upload_url"):
        _say("getMessagesUploadServer: %s" % _short(res))
        return None
    up = send_file(res["upload_url"], path)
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
    try:
        out = {"id": int(item["id"]), "owner_id": int(item.get("owner_id", gid)),
               "album_id": item.get("album_id")}
        if item.get("access_key"):
            out["access_key"] = item["access_key"]
        return out
    except Exception:
        return None


def variants(item, gid):
    pid, owner = item["id"], item["owner_id"]
    v = ["photo%d_%d" % (owner, pid)]
    if item.get("access_key"):
        v.append("photo%d_%d_%s" % (owner, pid, item["access_key"]))
    v.append(json.dumps({"type": "photo", "owner_id": owner, "id": pid,
                          "album_id": item.get("album_id", -1)}, ensure_ascii=False))
    if gid.isdigit():
        v.append("photo-%s_%d" % (gid, pid))
    return v


def atts_of(res):
    try:
        return res.get("attachments") or []
    except Exception:
        return []


def verify(gid, post_id):
    """Proverka personal'nym tokenom: real'no li est vklady."""
    tok = user_token()
    if not tok:
        return False
    ok, res = call_with("wall.getById", {"owner_id": -int(gid), "post_id": post_id,
                                         "extended": 1}, tok)
    if ok and atts_of(res):
        _say("PROVERKA: vkladov=%d — KARTINKA EST" % len(atts_of(res)))
        return True
    _say("PROVERKA: net vkladov %s" % _short(res))
    return False


def publish(vkpub, text, cover=None):
    """Publikuet post s kartinkoj. Esli personal'nogo tokena net — tekst + ssylka
    na oblozhku (VK sam risuet preview)."""
    gid = vkpub._group()
    params = {"owner_id": -int(gid), "message": vkpub.to_vk_text(text)}

    if cover and os.path.exists(cover) and is_image(cover):
        item = None
        if user_token():
            item = upload_wall(vkpub, cover, gid)
        if item:
            for v in variants(item, gid):
                p = dict(params)
                p["attachments"] = v
                ok, res = call_with("wall.post", p, user_token(), timeout=60)
                pid = res.get("post_id") if isinstance(res, dict) else None
                _say("vklad %s: ok=%s post_id=%s %s" % (v[:55], ok, pid, _short(res)))
                if ok and pid and verify(gid, pid):
                    _say("USPEH: post %s s KARTINKOJ" % pid)
                    return ok, res
            _say("vklad ne podtveržden")
        else:
            # zapasnoj put: ssylka na oblozhku v tekst posta
            url = cover_url(os.path.basename(cover))
            body = text + "\n\n" + url
            p = dict(params)
            p["message"] = vkpub.to_vk_text(body)
            ok, res = vkpub._call("wall.post", p, timeout=60)
            _say("zapasnoj put (ssylka na oblozhku %s): ok=%s %s" % (url, ok, _short(res)))
            if ok:
                return ok, res
            return vkpub._call("wall.post", params, timeout=60)
    return vkpub._call("wall.post", params, timeout=60)


def cleanup_tests(gid):
    """Udalyaet testovye posty «Proverka publikacii» (nuzhen personal'nyj token)."""
    tok = user_token()
    if not tok:
        _say("čistka: personal'nogo tokena net — nedostupno")
        return 0
    ok, res = call_with("wall.get", {"owner_id": -int(gid), "count": 50}, tok)
    if not ok:
        _say("čistka: wall.get net %s" % _short(res))
        return 0
    items = res.get("items", []) if isinstance(res, dict) else []
    n = 0
    for it in items:
        if TEST_MARK in (it.get("text") or ""):
            ok2, _ = call_with("wall.delete",
                               {"owner_id": -int(gid), "post_id": it.get("id")}, tok)
            _say("čistka: post %s udalen=%s" % (it.get("id"), ok2))
            n += 1
    _say("čistka testovyh postov: %d" % n)
    return n


# ---------------------------------------------------------------- ustanovka


def install_vk(vkpub):
    orig_post = vkpub.post

    def post(text, photos=None, dry_run=False):
        if dry_run:
            return orig_post(text, photos=photos, dry_run=True)
        if photos:
            paths = [photos] if isinstance(photos, str) else list(photos)
            paths = [p for p in paths if p and os.path.exists(p) and is_image(p)]
            if paths:
                return publish(vkpub, text, paths[0])
        return orig_post(text, photos=photos, dry_run=dry_run)

    vkpub.post = post
    vkpub._post_with_photo = publish
    vkpub._cleanup_tests = cleanup_tests
    _say("zagruzka foto u VK ustanovlena (personal'nyj token: %s)" % (
        "est" if user_token() else "net"))


def install_core():
    """Bez gonki za state.json: u kazhdogo processa svoj vremennyj fajl."""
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
        _say("state.json ne zapisalsja: %s" % str(last)[:140])

    core.save_state = save_state
    _say("zapis state.json bez gonki ustanovlen")


def install_http():
    """Dobavlyaet /oauth/vk i /cover/<imja> v HTTP-obrabotчик sloja."""
    try:
        import railway_main
    except Exception as e:
        _say("ne udalos importirovat railway_main: %s" % str(e)[:140])
        return
    orig_make = railway_main._make_handler

    def make_handler():
        H = orig_make()

        class HH(H):
            def do_GET(self):
                path = self.path.split("?")[0].rstrip("/")
                if path == "/oauth/vk":
                    query = self.path.split("?", 1)[1] if "?" in self.path else ""
                    status, html = handle_oauth(query)
                    try:
                        self._send(status, html.encode("utf-8"), "text/html; charset=utf-8")
                    except Exception:
                        pass
                    return
                if path.startswith("/cover/"):
                    name = urllib.parse.unquote(path[len("/cover/"):])
                    p = cover_path(name)
                    if not p:
                        try:
                            self._send(404, b"no cover")
                        except Exception:
                            pass
                        return
                    try:
                        with open(p, "rb") as fh:
                            data = fh.read()
                        ctype, _ = mime_of(p)
                        self._send(200, data, ctype)
                    except Exception as e:
                        _say("otdača obložki ne udalasya: %s" % str(e)[:120])
                    return
                return H.do_GET(self)

        return HH

    railway_main._make_handler = make_handler
    _say("OAuth-prpriem i /cover podključeny (VK_APP_ID zadan: %s)" % (
        "da" if _app_id() else "net"))


def start_cleanup():
    """Odnaždy posle starta — čistka testovyh postov, esli est personal'nyj token."""
    try:
        import vkpub
        gid = vkpub._group()
        if gid and user_token():
            cleanup_tests(gid)
    except Exception as e:
        _say("start-cleanup: %s" % str(e)[:140])


install_core()
try:
    import vkpub as _vk
    install_vk(_vk)
except Exception as e:
    _say("ne udalos importirovat vkpub: %s" % str(e)[:140])
install_http()
try:
    import threading
    threading.Timer(25, start_cleanup).start()
except Exception:
    pass