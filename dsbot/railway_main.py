"""Railway-tochka vhoda dlya bota «Дом старейшин».

Zapuskayet dva protsessa v odnom konteynere:
  * avtoposting (publikatsiya postov v svoj kanal);
  * runner (polling obnovleniy Telegram, komandy i knopki).

Token beretsya iz peremennoj okruzheniya (DSBOT_TOKEN / DSBOT_EN_TOKEN),
a ne iz fayla v repozitorii.
"""
import os, sys, threading, time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

TOKEN_ENV = os.environ.get("DSBOT_TOKEN_ENV", "DSBOT_TOKEN")
tok = os.environ.get(TOKEN_ENV, "").strip()
if not tok:
    p = os.path.join(BASE, ".token")
    if os.path.exists(p):
        tok = open(p).read().strip()
if not tok:
    raise SystemExit("BOT TOKEN ne zadan (peremenaya %s)" % TOKEN_ENV)
os.environ[TOKEN_ENV] = tok

import core, runner, autopost
import cover_map as cm
import vkautopost
import events_watch


def _autopost():
    try:
        autopost.loop(cm.MAP)
    except Exception as e:
        core.log("ERR autopost:", e)
        time.sleep(10)


def _vkautopost():
    """Автопостинг в сообщество ВК. Работает, только если задан VK_TOKEN."""
    try:
        vkautopost.loop(cm.MAP)
    except Exception as e:
        core.log("ERR vkautopost:", e)
        time.sleep(30)


def _events():
    """Наблюдение за листингами, новостями и арбитражными разрывами по рынкам Walt."""
    try:
        events_watch.loop(900)
    except Exception as e:
        core.log("ERR events_watch:", e)
        time.sleep(15)


def main():
    th = threading.Thread(target=_http_server, daemon=True)
    th.start()
    core.log("Railway: start, BASE =", BASE)
    t = threading.Thread(target=_autopost, daemon=True)
    t.start()
    te = threading.Thread(target=_events, daemon=True)
    te.start()
    tv = threading.Thread(target=_vkautopost, daemon=True)
    tv.start()
    runner.main()


# ---------------- HTTP: health-check + webhook ----------------
import http.server, socketserver, urllib.request, urllib.parse, json as _json


def _make_handler():
    import runner as _runner
    import paywall as _paywall

    class H(http.server.BaseHTTPRequestHandler):
        def _send(self, code, body=b"", ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except Exception:
                pass

        def do_GET(self):
            # /api/room/check?token=... -> состояние доступа по подписанному токену
            if self.path.split("?")[0].rstrip("/") == "/api/room/check":
                key = self.headers.get("X-Room-Key") or ""
                if not _paywall.room_secret_set() or key != _paywall.ROOM_SECRET:
                    self._send(403, _json.dumps({"ok": False, "reason": "forbidden"}).encode())
                    return
                qs = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
                tok = (qs.get("token") or [""])[0]
                uid = (qs.get("uid") or [""])[0]
                if tok:
                    info = _paywall.room_info_from_token(tok)
                elif uid:
                    info = _paywall.room_check_by_uid(uid)
                else:
                    info = {"ok": False, "reason": "no_uid"}
                self._send(200 if info.get("ok") else 403,
                           _json.dumps(info, ensure_ascii=False).encode())
                return
            if self.path.rstrip("/") in ("/health", ""):
                self._send(200, _json.dumps({"ok": True, "bot": "dom_stareishin"}).encode())
            else:
                self._send(404, b'{"ok": false}')

        def do_POST(self):
            path = self.path.split("?")[0].rstrip("/")
            if path == "/api/room/use":
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    t = _json.loads(raw.decode() or "{}")
                except Exception:
                    t = {}
                key = self.headers.get("X-Room-Key") or ""
                if not _paywall.room_secret_set() or key != _paywall.ROOM_SECRET:
                    self._send(403, _json.dumps({"ok": False, "reason": "forbidden"}).encode())
                    return
                r = _paywall.use_review_by_uid(str(t.get("uid") or ""))
                self._send(200 if r.get("ok") else 403, _json.dumps(r, ensure_ascii=False).encode())
                return
            if not path.startswith("/webhook"):
                self._send(404, b'{"ok": false}')
                return
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            try:
                upd = _json.loads(raw.decode())
            except Exception:
                self._send(400, b'{"ok": false}')
                return
            try:
                _runner.handle_update(upd)
            except Exception as e:
                core.log("ERR webhook:", e)
            self._send(200, b'{"ok": true}')

        def log_message(self, *a):
            pass

    return H


def _http_server():
    port = int(os.environ.get("PORT") or 8080)
    try:
        srv = socketserver.ThreadingTCPServer(("0.0.0.0", port), _make_handler())
        srv.daemon_threads = True
        core.log("HTTP: health/webhook on :%d" % port)
        srv.serve_forever()
    except Exception as e:
        core.log("ERR http server:", e)


if __name__ == "__main__":
    main()