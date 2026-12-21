"""
Поллинг апдейтов Telegram и диспетчер команд/кнопок.
"""
import os, json, datetime, time, urllib.request, urllib.parse, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, handler, guard, paywall

CFG = core.CFG
TOK = os.environ.get(CFG["bot_token_env"], "")

def api(method, **params):
    if not TOK:
        raise RuntimeError("BOT TOKEN не задан в окружении")
    url = f"https://api.telegram.org/bot{TOK}/{method}"
    data = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=50) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"ok": False, "description": f"HTTP {e.code}: {e.read().decode()[:300]}"}
    except Exception as e:
        return {"ok": False, "description": str(e)[:300]}

def send(chat_id, text, buttons=None):
    markup = None
    if buttons:
        markup = json.dumps({"inline_keyboard": [[b] for b in buttons]}, ensure_ascii=False)
    return api("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
               reply_markup=markup, disable_web_page_preview=False)

def answer(cb_id, text):
    return api("answerCallbackQuery", callback_query_id=cb_id, text=text, show_alert=False)

def handle_update(u):
    try:
        if "pre_checkout_query" in u:
            handle_pre_checkout(u)
            return
        if "message" in u and (u["message"] or {}).get("successful_payment"):
            handle_successful_payment(u)
            return
        if "callback_query" in u:
            cq = u["callback_query"]
            uid = str(cq["from"]["id"])
            out = handler.handle_callback(uid, cq.get("data", ""))
            if out:
                answer(cq["id"], out[:180])
                send(uid, out)
            else:
                # кнопка могла уже отправить своё сообщение — снимаем ожидание
                answer(cq["id"])
            return
        # Данные из Mini App (кнопка «Отправить разбор»): tg.sendData
        if "message" in u and (u["message"] or {}).get("web_app_data"):
            wad = u["message"]["web_app_data"] or {}
            uid = str(u["message"]["from"]["id"])
            data = (wad.get("data") or "").strip()
            ok, why = guard.check("reply_user", data[:400])
            if not ok:
                send(uid, "Не могу выполнить: " + why)
                return
            out = handler.handle(uid, data)
            if out:
                send(uid, out)
            return
        m = u.get("message") or u.get("edited_message")
        if not m:
            return
        uid = str(m["from"]["id"])
        # Видео: приём файла от администратора и привязка к посту.
        if (m.get("video") or {}).get("file_id"):
            handle_video_upload(uid, m)
            return
        text = m.get("text") or ""
        if not text.startswith("/"):
            return
        ok, why = guard.check("reply_user", text[:400])
        if not ok:
            send(uid, "Не могу выполнить: " + why)
            return
        if text.strip().lower() == "/room":
            btns = [{"text": "%s — %d Stars" % (t["title"], t["stars"]),
                     "callback_data": "room_buy:" + t["id"]} for t in paywall.TARIFFS]
            send(uid, paywall.tariffs_text(), buttons=btns)
            return
        out = handler.handle(uid, text)
        if out:
            send(uid, out)
    except Exception as e:
        core.log("ERR update:", e)

# ---------------- Stars: приём оплаты ----------------
def handle_pre_checkout(u):
    """Подтверждаем предоплату в течение 10 секунд."""
    q = u.get("pre_checkout_query") or {}
    ok, why = guard.check("stars_payment", q.get("invoice_payload", ""))
    if not ok:
        api("answerPreCheckoutQuery", pre_checkout_query_id=q.get("id"), ok=False, error_message=why[:200])
        return
    api("answerPreCheckoutQuery", pre_checkout_query_id=q.get("id"), ok=True)

def handle_successful_payment(u):
    """Фиксируем оплату: Stars зачисляются на баланс бота, товар — поддержка канала."""
    sp = u.get("message", {}).get("successful_payment") or {}
    amount = sp.get("total_amount")
    uid = str((u.get("message", {}).get("from") or {}).get("id"))
    try:
        s = core.load_state()
        s.setdefault("stars", {"total": 0, "count": 0, "last": None})
        s["stars"]["total"] = int(s["stars"].get("total", 0)) + int(amount or 0)
        s["stars"]["count"] = int(s["stars"].get("count", 0)) + 1
        s["stars"]["last"] = datetime.datetime.now().isoformat()
        payload = sp.get("invoice_payload") or ""
        if payload.startswith("room:"):
            try:
                rec = paywall.handle_successful_payment(uid, payload, int(amount or 0))
                if rec:
                    tok = paywall.mint_token(uid, rec)
                    left = rec.get("reviews_left")
                    line = ("Разборы: без ограничения." if rec.get("unlimited")
                            else "Осталось разборов: %s." % left)
                    send(uid, ("<b>Оплата получена.</b>\n\n"
                               "Доступ в приватную комнату открыт до %s.\n\n"
                               "%s\n\n"
                               "Токен для тренажёра:\n<code>%s</code>\n\n"
                               "Ссылка на вход: %s\n\n"
                               % (rec.get("until"), line, tok,
                                  handler.site().get("group_invite", "")))
                          + core.LEGAL.get("disclaimer_short", ""))
            except Exception as e:
                core.log("ERR room grant:", e)
            return
        # 25% от оплаты — партнёру, чей реферал оплатил
        partner_uid = s.get("ref_partner", {}).get(uid)
        core.save_state(s)
        if partner_uid:
            try:
                handler.partner_payout(partner_uid, int(amount or 0))
            except Exception as e:
                core.log("ERR partner payout:", e)
        core.log("STARS PAYMENT:", amount, "Stars")
    except Exception as e:
        core.log("ERR stars save:", e)

def _expiry_loop():
    """Раз в 5 минут снимаем истёкший доступ в приватной комнате."""
    while True:
        try:
            paywall.revoke_expired()
        except Exception as e:
            core.log("ERR room expiry:", e)
        time.sleep(300)

def _set_commands():
    """Регистрируем список команд в интерфейсе Telegram."""
    try:
        cmds = [
        "start",
        "help",
        "tools",
        "stats",
        "money",
        "rules",
        "terms",
        "paysupport",
        "club",
        "promo",
        "sim",
        "glossary",
        "room",
        "myroom",
        "roomtoken",
        "partner"
        ]
        api("setMyCommands", commands=json.dumps(cmds, ensure_ascii=False))
        core.log("commands registered:", len(cmds))
    except Exception as e:
        core.log("ERR setMyCommands:", e)


def main():
    _set_commands()
    core.log("Бот запущен. Токен:", (TOK[:10] + "...") if TOK else "НЕТ")
    try:
        import threading
        threading.Thread(target=_expiry_loop, daemon=True).start()
        core.log("ROOM: контроль истечения доступа запущен")
    except Exception as e:
        core.log("ERR room thread:", e)
    s = core.load_state()
    offset = int(s.get("offset", 0))
    core.log("Старт, offset =", offset)
    while True:
        try:
            r = api("getUpdates", offset=offset, timeout=30)
            if not r.get("ok"):
                core.log("getUpdates:", r.get("description"))
                time.sleep(5)
                continue
            for u in r.get("result", []):
                handle_update(u)
                offset = u["update_id"] + 1
                try:
                    st = core.load_state(); st["offset"] = offset; core.save_state(st)
                except Exception as e:
                    core.log("offset save err:", e)
        except Exception as e:
            core.log("ERR:", e)
            time.sleep(5)

if __name__ == "__main__":
    main()

# ---------------- Видео: приём файла и привязка к посту ----------------
def handle_video_upload(uid, m):
    """Админ присылает видео: подписываем его на ближайший неопубликованный пост.

    Порядок: /vid <post_id> <file_id> — точная привязка;
    без /vid — берём первый неопубликованный пост из плана.
    """
    if str(uid) != str(CFG.get("admin_id") or ""):
        send(uid, "Загрузка видео доступна только администратору.")
        return
    vid = (m.get("video") or {})
    file_id = vid.get("file_id")
    caption = (m.get("caption") or "").strip()
    post_id = None
    if caption.startswith("/vid"):
        parts = caption.split()
        if len(parts) >= 2 and parts[1].isdigit():
            post_id = int(parts[1])
    if post_id is None:
        try:
            import autopost
            plan = autopost.load_plan()
            today = core.msk_now().date().isoformat()
            s = core.load_state()
            done = set(s.get("published_ids", []))
            slot = plan.get(today)
            if slot and slot.get("post_id") not in done:
                post_id = int(slot["post_id"])
            else:
                for d in sorted(plan.keys()):
                    if plan[d].get("post_id") not in done:
                        post_id = int(plan[d]["post_id"]); break
        except Exception as e:
            core.log("ERR video plan:", e)
    if not post_id:
        send(uid, "Не нашёл пост для привязки видео. Укажите: /vid <post_id>")
        return
    name = "post_%s_%s.mp4" % (post_id, int(time.time()))
    path = core.download_file(file_id, name)
    if not path:
        send(uid, "Не удалось скачать видео. Попробуйте ещё раз.")
        return
    s = core.load_state()
    s.setdefault("video_map", {})[str(post_id)] = path
    core.save_state(s)
    core.log("VIDEO BOUND:", post_id, path)
    send(uid, "Видео привязано к посту %s. Опубликуется в слоте этого поста." % post_id)
