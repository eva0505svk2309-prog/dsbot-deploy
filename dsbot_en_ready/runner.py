"""
Telegram update polling and the command/button dispatcher (English channel).
"""
import os, json, json, datetime, time, urllib.request, urllib.parse, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, handler, guard, paywall

CFG = core.CFG
TOK = os.environ.get(CFG["bot_token_env"], "")

def api(method, **params):
    if not TOK:
        raise RuntimeError("BOT TOKEN is not set")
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


def _site():
    """Читает site.json — единый источник ссылок проекта."""
    try:
        return json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "site.json"), encoding="utf-8"))
    except Exception:
        return {}

def send(chat_id, text, buttons=None):
    markup = None
    if buttons:
        markup = json.dumps({"inline_keyboard": [[b] for b in buttons]}, ensure_ascii=False)
    return api("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
               reply_markup=markup, disable_web_page_preview=False)

def answer(cb_id, text):
    return api("answerCallbackQuery", callback_query_id=cb_id, text=text, show_alert=True)

def handle_video_upload(uid, m):
    """The admin sends a video: we bind it to the nearest unpublished post.

    Order: /vid <post_id> - exact binding; without /vid - the first
    unpublished post from the plan.
    """
    if str(uid) != str(CFG.get("admin_id") or ""):
        send(uid, "Video upload is available to the administrator only.")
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
        send(uid, "No post found for the video. Specify: /vid <post_id>")
        return
    name = "post_%s_%s.mp4" % (post_id, int(time.time()))
    path = core.download_file(file_id, name)
    if not path:
        send(uid, "Could not download the video. Please try again.")
        return
    s = core.load_state()
    s.setdefault("video_map", {})[str(post_id)] = path
    core.save_state(s)
    core.log("VIDEO BOUND:", post_id, path)
    send(uid, "Video bound to post %s. It will be published in that post's slot." % post_id)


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
        m = u.get("message") or u.get("edited_message")
        if not m:
            return
        uid = str(m["from"]["id"])
        # Video: file from the administrator, bound to a post.
        if (m.get("video") or {}).get("file_id"):
            handle_video_upload(uid, m)
            return
        text = m.get("text") or ""
        if not text.startswith("/"):
            return
        ok, why = guard.check("reply_user", text[:400])
        if not ok:
            send(uid, "Cannot do that: " + why)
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

def _room_grant_on_payment(u, sp, amount):
    payload = sp.get("invoice_payload") or ""
    if not payload.startswith("room:"):
        return False
    uid = str((u.get("message", {}).get("from") or {}).get("id"))
    rec = paywall.handle_successful_payment(uid, payload, int(amount or 0))
    if rec:
        tok = paywall.mint_token(uid, rec)
        left = rec.get("reviews_left")
        line = ("Reviews: unlimited." if rec.get("unlimited")
                else "Reviews left: %s." % left)
        send(uid, ("<b>Payment received.</b>\n\n"
                   "Private room access is open until %s.\n\n"
                   "%s\n\n"
                   "Token for the simulator:\n<code>%s</code>\n\n"
                   "Entry link: %s\n\n"
                   % (rec.get("until"), line, tok, _site().get("group_invite", "")))
              + core.LEGAL.get("disclaimer_short", ""))
    return True

def handle_successful_payment(u):
    """Фиксируем оплату: Stars зачисляются на баланс бота, товар — поддержка канала."""
    sp = u.get("message", {}).get("successful_payment") or {}
    amount = sp.get("total_amount")
    try:
        if _room_grant_on_payment(u, sp, amount):
            return
        s = core.load_state()
        s.setdefault("stars", {"total": 0, "count": 0, "last": None})
        s["stars"]["total"] = int(s["stars"].get("total", 0)) + int(amount or 0)
        s["stars"]["count"] = int(s["stars"].get("count", 0)) + 1
        s["stars"]["last"] = datetime.datetime.now().isoformat()
        # 25% от оплаты — партнёру, чей реферал оплатил
        uid = str((u.get("message", {}).get("from") or {}).get("id"))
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
    core.log("Bot started. Token:", (TOK[:10] + "...") if TOK else "NONE")
    s = core.load_state()
    offset = int(s.get("offset", 0))
    core.log("Start, offset =", offset)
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
