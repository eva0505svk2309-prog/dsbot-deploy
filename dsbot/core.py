"""
Ядро бота «Дом старейшин».
Все исходящие вызовы проходят через guard.check() и guard.daily_post_guard().
"""
import os, json, time, urllib.request, urllib.parse, datetime, sys


try:
    from zoneinfo import ZoneInfo
    MSK = ZoneInfo("Europe/Moscow")
except Exception:
    MSK = datetime.timezone(datetime.timedelta(hours=3))

def msk_now():
    return datetime.datetime.now(MSK)

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import guard

CFG = json.load(open(os.path.join(BASE,"config.json"), encoding="utf-8"))
LEGAL = json.load(open(os.path.join(BASE,"legal.json"), encoding="utf-8"))

def log(*a):
    msg = " ".join(str(x) for x in a)
    print(f"[{msk_now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)

# ---------------- Telegram API ----------------
def tg(method, **params):
    tok = os.environ.get(CFG["bot_token_env"], "")
    if not tok:
        raise RuntimeError("BOT TOKEN не задан в окружении")
    url = f"https://api.telegram.org/bot{tok}/{method}"
    data = urllib.parse.urlencode({k:v for k,v in params.items() if v is not None}).encode()
    req = urllib.request.Request(url, data=data, headers={"User-Agent":"Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"ok": False, "description": f"HTTP {e.code}: {e.read().decode()[:300]}"}
    except Exception as e:
        return {"ok": False, "description": str(e)[:300]}

def tg_file(method, path, **params):
    tok = os.environ.get(CFG["bot_token_env"], "")
    url = f"https://api.telegram.org/bot{tok}/{method}"
    boundary = "----DSB" + str(int(time.time()))
    fields = {k:str(v) for k,v in params.items() if v is not None}
    body = b""
    for k,v in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    fname = os.path.basename(path)
    ctype = "image/jpeg" if fname.lower().endswith((".jpg",".jpeg")) else "image/png"
    body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{fname}\"\r\nContent-Type: {ctype}\r\n\r\n".encode()
    body += open(path,"rb").read() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"ok": False, "description": f"HTTP {e.code}: {e.read().decode()[:300]}"}
    except Exception as e:
        return {"ok": False, "description": str(e)[:300]}

# ---------------- состояние ----------------
STATE_PATH = os.environ.get("DSBOT_STATE_PATH") or os.path.join(BASE,"state.json")
def load_state():
    """Загружает состояние. Если путь окружения ещё не создан (новый том),
    первый раз берёт состояние из репозитория и копирует его на том."""
    try:
        return json.load(open(STATE_PATH, encoding="utf-8"))
    except Exception:
        pass
    seed = os.path.join(BASE, "state.json")
    if os.path.exists(seed):
        try:
            s = json.load(open(seed, encoding="utf-8"))
        except Exception:
            s = None
        if s is not None:
            try:
                os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
                json.dump(s, open(STATE_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            except Exception:
                pass
            return s
    return {"participants":{}, "winners":[], "boost_winners":[], "posted":[], "sent_posts":[]}

def save_state(s):
    json.dump(s, open(STATE_PATH,"w",encoding="utf-8"), ensure_ascii=False, indent=1)

def posts_today():
    s = load_state()
    today = msk_now().date().isoformat()
    return len([p for p in s.get("sent_posts",[]) if p.get("date")==today])

# ---------------- публикация ----------------
def publish(text, photo=None, action="autopost", buttons=None):
    """Публикация в собственный канал. Проходит гард и лимит 1 пост/сутки.
    buttons: [{"text": "...", "callback_data": "..."}] — inline-клавиатура под постом."""
    ok, why = guard.check(action, text, chat_id=CFG["channel_id"])
    if not ok:
        log("BLOCKED:", why); return {"ok": False, "blocked": True, "reason": why}
    ok2, why2 = guard.daily_post_guard(CFG["channel_id"], posts_today())
    if not ok2:
        log("BLOCKED:", why2); return {"ok": False, "blocked": True, "reason": why2}
    markup = None
    if buttons:
        markup = json.dumps({"inline_keyboard": [[b] for b in buttons]}, ensure_ascii=False)
    # Telegram: подпись к фото ограничена 1024 символами. Если текст длиннее,
    # публикуем текст целиком без обложки — текст важнее картинки, а лимит
    # «1 пост в сутки» при этом не нарушается.
    if photo and os.path.exists(photo) and len(text) <= 1024:
        r = tg_file("sendPhoto", photo, chat_id=CFG["channel_id"], caption=text, parse_mode="HTML",
                    reply_markup=markup)
    else:
        r = tg("sendMessage", chat_id=CFG["channel_id"], text=text, parse_mode="HTML",
               reply_markup=markup, disable_web_page_preview=False)
    if r.get("ok"):
        s = load_state()
        s.setdefault("sent_posts",[]).append({
            "date": msk_now().date().isoformat(),
            "time": msk_now().strftime("%H:%M"),
            "msg_id": r["result"]["message_id"]})
        save_state(s)
        log("PUBLISHED:", r["result"]["message_id"])
    else:
        log("PUBLISH FAILED:", r.get("description"))
    return r

def set_description(desc):
    r = tg("setChatDescription", chat_id=CFG["channel_id"], description=desc)
    log("DESCRIPTION:", r.get("ok"), r.get("description",""))
    return r

def pin(msg_id):
    r = tg("pinChatMessage", chat_id=CFG["channel_id"], message_id=msg_id, disable_notification=True)
    log("PIN:", r.get("ok"), r.get("description",""))
    return r


# ---------------- Stars: счёт на поддержку ----------------
STARS_AMOUNT = 25

def send_stars_invoice(chat_id, amount=None, title=None, description=None, payload="support"):
    """Отправляет счёт на оплату в Telegram Stars (цифровые товары, provider_token пустой).
    Кнопка «Оплатить» открывает платёжный интерфейс Telegram."""
    amount = int(amount or STARS_AMOUNT)
    title = title or ("Поддержка «Дом старейшин»")
    description = description or ("Поддержать канал «Дом старейшин»: материалы бесплатны, "
                                  "ваша помощь оплачивает разборы и инструменты проекта.")
    return tg("sendInvoice", chat_id=chat_id, title=title[:32], description=description[:255],
              payload=str(payload)[:128], provider_token="", currency="XTR",
              prices=json.dumps([{"label": "Поддержка канала", "amount": amount}]))
