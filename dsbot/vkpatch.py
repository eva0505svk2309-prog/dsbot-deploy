# -*- coding: utf-8 -*-
"""Avtopriem personal'nogo tokena VK čerez OAuth-kod + vydača kartinok.

Zadača: kartinki ne prikrepilis', potomu čto u nas token soobščestva (group
token). Metod photos.getWallUploadServer dostupen tol'ko kl'iču pol'zovatelya
(VK API, dev.vk.ru/ru/api/access-token/user-token). Kl'ič soobščestva vozvraščaet
oshibku 27 «Group authorization failed» — eto ogranichenie prav, ne kod.

SХЕМА (odlika, 19.12.2026):
  1) Pol'zovatel' sozdaet Standalone-prilozhenie v servise avtorizacii VK ID
     (id.vk.com / bid.vk.com) i priсылаet mne ID prilozheniya i secret key.
  2) Ya sozdaju URL avtorizacii:
     https://oauth.vk.com/authorize?client_id=<APP_ID>
        &redirect_uri=https://bot.domstareishin.ru/oauth/vk
        &scope=photos,wall,offline,groups&response_type=code&v=5.199
  3) Pol'zovatel' otkryvaet ssylku, zhmyvaet «Razrešit'» — VK otdast kod
     na /oauth/vk?code=... .
  4) Etaš server menyaet kod na token (scope s offline — token ne istekaet)
     i sohranyaet ego v /data/vk_user_token.json. Dalee avtoposting sam
     podstanovit token.
  5) Esli token ne poluchen sразу — /oauth/vk pokazyvaet stranicu s
     instrukciej i ssylkoj.

DOPOLNITEL'NO: /cover/<imya> otdaet oblozhku s servera — na etu ssylku
mozhno postat' v VK-oblozhku, chtoby VK sam narisoval previews.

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


def _say(msg):
    try:
        import core
        core.log("VK-OAUTH:", msg)
    except Exception:
        try:
            sys.stdout.write("[VK-OAUTH] %s\n" % msg)
            sys.stdout.flush()
        except Exception:
            pass


def _short(obj):
    try:
        return json.dumps(obj, ensure_ascii=False)[:300]
    except Exception:
        return str(obj)[:300]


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
        _say("token sohranen v %s" % TOKEN_FILE)
        return True
    except Exception as e:
        _say("token sohranit ne udalosya: %s" % str(e)[:150])
        return False


def _read_token():
    """Token iz faila ( prioritet) ili iz okruzheniya."""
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
    """Menyaet OAuth-kod na token pol'zovatelya s pravom offline."""
    app_id, secret = _app_id(), _app_secret()
    if not app_id or not secret:
        return None, "VK_APP_ID/VK_APP_SECRET ne zadany"
    params = {
        "client_id": app_id,
        "client_secret": secret,
        "code": code,
        "redirect_uri": REDIRECT,
        "grant_type": "authorization_code",
    }
    url = "https://oauth.vk.com/access_token?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=45) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return None, str(e)[:200]
    if "access_token" in data:
        return data["access_token"], "ok"
    return None, _short(data)


def _auth_url():
    app_id = _app_id()
    if not app_id:
        return None
    q = {
        "client_id": app_id,
        "redirect_uri": REDIRECT,
        "scope": "photos,wall,offline,groups",
        "response_type": "code",
        "v": "5.199",
    }
    return "https://oauth.vk.com/authorize?" + urllib.parse.urlencode(q)


def handle_oauth(query):
    """Obrabatyvaet /oauth/vk?code=... . vozvraщает (status, text_html)."""
    code = ""
    for part in query.split("&"):
        if part.startswith("code="):
            code = urllib.parse.unquote(part[5:])
    if not code:
        url = _auth_url()
        msg = "Нужен код авторизации. Откройте эту ссылку и подтвердите доступ: "
        return 400, ("<html><body style='font-family:sans-serif;padding:24px'>"
                     "<h3>VK-OAUTH</h3><p>%s</p>"
                     "<p><a href='%s'>Разрешить доступ</a></p>"
                     "<p>Если ссылки нет — пришлите ID приложения и секретный ключ.</p>"
                     "</body></html>" % (msg, url or "#"))
    token, err = _exchange_code(code)
    if not token:
        _say("obmen koda ne udalsya: %s" % err)
        return 400, ("<html><body style='font-family:sans-serif;padding:24px'>"
                     "<h3>Не получилось обменять код на токен</h3><p>%s</p>"
                     "<p>Пришлите ID приложения и секретный ключ.</p></body></html>" % err)
    _store_token(token)
    return 200, ("<html><body style='font-family:sans-serif;padding:24px'>"
                 "<h3>Готово — токен получен и сохранён</h3>"
                 "<p>Картинки теперь будут прикрепляться к постам, а тестовые посты "
                 "я удалю. Можно закрыть страницу.</p></body></html>")


def cover_path(name):
    """Bezopasnoe imya fajla oblozhki."""
    name = (name or "").strip()
    if not name:
        return None
    base = os.path.basename(name)
    for ext in ("", ".png", ".jpg", ".jpeg"):
        p = os.path.join(COVER_DIR, base + ext)
        if os.path.exists(p) and os.path.getsize(p) > 1000:
            return p
    return None


def cover_url(name):
    return "https://bot.domstareishin.ru/cover/" + urllib.parse.quote(name)


def _install():
    """Vstraivaet /oauth/vk i /cover/<name> v HTTP-obrabotчик sloja."""
    try:
        import railway_main
    except Exception as e:
        _say("ne udalos importirovat railway_main: %s" % str(e)[:150])
        return
    # 1) peredacha sohranennogo tokena v okruzhenie
    _read_token()
    # 2) obrabotchik zaprosa: oboryaem metod do_PATCH otryadom
    handler_cls = getattr(railway_main, "_HANDLER_CLASS", None)
    if handler_cls is None:
        _say("HTTP-obrabotchik ne najden v railway_main — OAuth-url budet rabotat' tol'ko cherez obratnuyu svyaz'")
        return
    orig_get = handler_cls.do_GET

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/")
        if path == "/oauth/vk":
            query = self.path.split("?")[1] if "?" in self.path else ""
            status, html = handle_oauth(query)
            try:
                self._send(status, html.encode("utf-8"))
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
                ctype = "image/png" if p.lower().endswith(".png") else "image/jpeg"
                try:
                    self._send(200, data, ctype)
                except TypeError:
                    self._send(200, data)
            except Exception as e:
                _say("otdača obložki ne udalasya: %s" % str(e)[:120])
            return
        return orig_get(self)

    handler_cls.do_GET = do_GET
    _say("OAuth-prpriem i /cover podključeny (app_id zadan: %s)" % ("da" if _app_id() else "net"))


try:
    import vkpub as _vk
    _install()
except Exception as e:
    _say("ne udalos podklyučit: %s" % str(e)[:150])