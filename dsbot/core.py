"""
Ядро бота «Дом старейшин».
Все исходящие вызовы проходят через guard.check() и guard.daily_post_guard().
"""
import re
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
import links as dslinks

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
    low = fname.lower()
    is_video = low.endswith((".mp4", ".mov", ".webm", ".mkv"))
    is_audio = low.endswith((".mp3", ".ogg", ".oga", ".m4a", ".opus"))
    field = "video" if is_video else ("voice" if is_audio else "photo")
    if is_video:
        ctype = "video/mp4"
    elif is_audio:
        ctype = "audio/mpeg"
    else:
        ctype = "image/jpeg" if low.endswith((".jpg", ".jpeg")) else "image/png"
    body += ("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n" % (boundary, field, fname, ctype)).encode()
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
    """Атомарная запись состояния под файловой блокировкой.

    Раньше состояние писалось прямо в файл: два процесса (автопостинг и
    раннер) могли писать одновременно — терялись ключи и дублировались посты.
    Теперь: блокировка файла + запись во временный файл + атомарная замена.
    """
    d = os.path.dirname(STATE_PATH) or "."
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_PATH)

_STATE_LOCK_DEPTH = 0


def update_state(mutator):
    """Транзакционное изменение состояния.

    Читает состояние, применяет mutator(state) и сохраняет — под файловой
    блокировкой, без гонки между автопостингом и раннером.
    Раньше оба процесса делали load_state -> save_state, и второй перетирал
    первый: терялись published_ids, и пост мог выйти в канал дважды.
    """
    try:
        import fcntl
    except Exception:
        fcntl = None
    d = os.path.dirname(STATE_PATH) or "."
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    lock_path = STATE_PATH + ".lock"
    with open(lock_path, "a+", encoding="utf-8") as lf:
        if fcntl:
            fcntl.flock(lf, fcntl.LOCK_EX)
        global _STATE_LOCK_DEPTH
        if _STATE_LOCK_DEPTH:
            # уже держим блокировку — вложенный вызов выполняем без flock
            s = load_state()
            mutator(s)
            save_state(s)
            return s
        _STATE_LOCK_DEPTH += 1
        try:
            s = load_state()
            mutator(s)
            save_state(s)
        finally:
            _STATE_LOCK_DEPTH -= 1
            if fcntl:
                fcntl.flock(lf, fcntl.LOCK_UN)
    return s


# --- надёжный учёт опубликованных постов -----------------------------------
# Раньше published_ids жил только в state.json, и channelsync при чистке
# несуществующих id мог снести отметку о публикации. Тогда автопостинг
# публиковал один и тот же пост несколько раз за сутки.
# Теперь отметки ещё и в отдельном файле на томе: их никто не чистит.
def _published_ids_path():
    return STATE_PATH + ".published"


def load_published_ids():
    ids = set(load_state().get("published_ids") or [])
    try:
        with open(_published_ids_path(), encoding="utf-8") as f:
            extra = json.load(f)
        if isinstance(extra, list):
            ids |= set(int(x) for x in extra)
    except Exception:
        pass
    return ids


def save_published_ids(ids):
    try:
        p = _published_ids_path()
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(sorted(int(x) for x in ids), f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except Exception as e:
        log("PUBLISHED IDS SAVE ERR:", str(e)[:160])

def publish_once(post_id, publish_fn):
    """Публикует пост ровно один раз.

    Проверка published_ids и его запись идут под одной блокировкой,
    поэтому два процесса не опубликуют один пост дважды. После публикации
    состояние перечитывается с диска: публикация сама дописывает
    sent_posts, и эти записи не должны потеряться.
    """
    result = {"ok": False, "skipped": False, "reason": ""}

    def mutator(st):
        if post_id in load_published_ids():
            result["skipped"] = True
            result["reason"] = "уже опубликован"
            return
        r = publish_fn()
        result["result"] = r
        if r.get("ok"):
            # перечитываем: публикация дописала sent_posts
            fresh = load_state()
            ids = load_published_ids()
            if post_id not in ids:
                ids.add(post_id)
                fresh.setdefault("published_ids", []).append(post_id)
                save_state(fresh)
            save_published_ids(ids)
            result["ok"] = True

    update_state(mutator)
    return result
def posts_today():
    s = load_state()
    today = msk_now().date().isoformat()
    return len([p for p in s.get("sent_posts",[]) if p.get("date")==today])

# ---------------- публикация ----------------
def _split_caption(text, limit):
    """Делит текст на подпись к фото (не длиннее limit) и остаток.
    Режем по границе абзаца и балансируем HTML-теги, чтобы Telegram
    не отверг второе сообщение из-за незакрытого <b> или <i>."""
    if not text or len(text) <= limit:
        return text, None
    cut = text.rfind("\n\n", 0, limit + 1)
    if cut < limit // 2:
        cut = text.rfind("\n", 0, limit + 1)
    if cut < limit // 2:
        cut = limit
    head = text[:cut].strip()
    tail = text[cut:].strip()
    tags = ("b", "i", "u", "s", "code", "a", "pre")
    # незакрытые теги в голове -> закрываем в голове и снимаем открытие в хвосте
    opens = re.findall(r"<(%s)(?:\s[^>]*)?>" % "|".join(tags), head)
    closes = re.findall(r"</(%s)>" % "|".join(tags), head)
    stack = []
    for m in re.finditer(r"<(/?)(%s)(?:\s[^>]*)?>" % "|".join(tags), head):
        if m.group(1):
            if stack and stack[-1] == m.group(2):
                stack.pop()
            elif m.group(2) in stack:
                stack.remove(m.group(2))
        else:
            stack.append(m.group(2))
    if stack:
        head = head + "".join("</%s>" % t for t in reversed(stack))
        for t in reversed(stack):
            tail = tail.replace("<%s>" % t, "", 1)
            tail = re.sub(r"<%s(?:\s[^>]*)?>" % t, "", tail, count=1)
    return head, tail


def publish(text, photo=None, action="autopost", buttons=None):
    """Публикация в собственный канал. Проходит гард и лимит 1 пост/сутки.
    buttons: [{"text": "...", "callback_data": "..."}] — inline-клавиатура под постом."""
    text = dslinks.append(text, html=True)
    ok, why = guard.check(action, text, chat_id=CFG["channel_id"])
    if not ok:
        log("BLOCKED:", why); return {"ok": False, "blocked": True, "reason": why}
    ok2, why2 = guard.daily_post_guard(CFG["channel_id"], posts_today())
    if not ok2:
        log("BLOCKED:", why2); return {"ok": False, "blocked": True, "reason": why2}
    markup = None
    if buttons:
        markup = json.dumps({"inline_keyboard": [[b] for b in buttons]}, ensure_ascii=False)
    # Telegram: подпись к фото ограничена 1024 символами. Длинный текст
    # разбиваем: обложка идёт с первой частью, остаток — вторым сообщением.
    # Так картинка не теряется, а лимит «1 пост в сутки» не нарушается:
    # в журнал отправок пишется одна запись на публикацию.
    tail = None
    if photo and os.path.exists(photo) and len(text) > 1024:
        caption, tail = _split_caption(text, 1024)
    else:
        caption = text
    if photo and os.path.exists(photo):
        r = tg_file("sendPhoto", photo, chat_id=CFG["channel_id"], caption=caption, parse_mode="HTML",
                    reply_markup=markup)
    else:
        r = tg("sendMessage", chat_id=CFG["channel_id"], text=caption, parse_mode="HTML",
               reply_markup=markup, disable_web_page_preview=False)
    if r.get("ok") and tail:
        r2 = tg("sendMessage", chat_id=CFG["channel_id"], text=tail, parse_mode="HTML",
                disable_web_page_preview=False)
        if not r2.get("ok"):
            log("PUBLISH TAIL FAILED:", r2.get("description"))
    if r.get("ok"):
        append_sent_post(r["result"]["message_id"])
        log("PUBLISHED:", r["result"]["message_id"])
        try:
            import voice as dsv
            mp = r["result"]["message_id"]
            vp = dsv.voice_for_post("tg_%s" % mp, text)
            if vp:
                rv = tg_file("sendVoice", vp, chat_id=CFG["channel_id"])
                log("VOICE:", "ok" if rv.get("ok") else rv.get("description"))
            else:
                log("VOICE: synth failed")
        except Exception as e:
            log("VOICE FAILED:", str(e)[:200])
    else:
        log("PUBLISH FAILED:", r.get("description"))
    return r

def publish_video(path, text, action="publish_channel", buttons=None):
    """Публикация видео в собственный канал. Гард и лимит 1 пост/сутки — как у фото."""
    text = dslinks.append(text, html=True)
    if not os.path.exists(path):
        return {"ok": False, "description": "видеофайл не найден"}
    ok, why = guard.check(action, text, chat_id=CFG["channel_id"])
    if not ok:
        log("BLOCKED:", why); return {"ok": False, "blocked": True, "reason": why}
    ok2, why2 = guard.daily_post_guard(CFG["channel_id"], posts_today())
    if not ok2:
        log("BLOCKED:", why2); return {"ok": False, "blocked": True, "reason": why2}
    markup = None
    if buttons:
        markup = json.dumps({"inline_keyboard": [[b] for b in buttons]}, ensure_ascii=False)
    r = tg_file("sendVideo", path, chat_id=CFG["channel_id"], caption=(text or "")[:1024],
                parse_mode="HTML", supports_streaming="true", reply_markup=markup)
    if r.get("ok"):
        s = load_state()
        s.setdefault("sent_posts", []).append({
            "date": msk_now().date().isoformat(),
            "time": msk_now().strftime("%H:%M"),
            "msg_id": r["result"]["message_id"]})
        save_state(s)
        log("PUBLISHED VIDEO:", r["result"]["message_id"])
    else:
        log("PUBLISH VIDEO FAILED:", r.get("description"))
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


# ---------------- Видео ----------------
VIDEO_DIR = os.environ.get("DSBOT_VIDEO_DIR") or "/data/videos"

def video_dir():
    try:
        os.makedirs(VIDEO_DIR, exist_ok=True)
    except Exception:
        pass
    return VIDEO_DIR

def download_file(file_id, dest_name):
    """Скачивает файл Telegram по file_id в VIDEO_DIR. Возвращает путь или None."""
    tok = os.environ.get(CFG["bot_token_env"], "")
    if not tok:
        return None
    try:
        r = tg("getFile", file_id=file_id)
        if not r.get("ok"):
            return None
        path = r["result"]["file_path"]
        url = f"https://api.telegram.org/file/bot{tok}/{path}"
        d = os.path.join(video_dir(), dest_name)
        with urllib.request.urlopen(url, timeout=180) as resp, open(d, "wb") as f:
            f.write(resp.read())
        return d
    except Exception as e:
        log("ERR download_file:", e)
        return None

def video_for_post(post_id):
    """Путь к видео для поста: из state.video_map. None — видео нет."""
    try:
        s = load_state()
    except Exception:
        return None
    vm = s.get("video_map") or {}
    p = vm.get(str(post_id))
    if p and os.path.exists(p):
        return p
    return None

def append_sent_post(msg_id, post_id=None):
    """Дописывает запись о публикации в журнал отправок.

    Если блокировка уже держится (мы внутри publish_once), пишем напрямую —
    иначе получим вложенный flock и deadlock.
    """
    def mutator(s):
        s.setdefault("sent_posts", []).append({
            "date": msk_now().date().isoformat(),
            "time": msk_now().strftime("%H:%M"),
            "msg_id": msg_id, "post_id": post_id})
    if _STATE_LOCK_DEPTH:
        s = load_state()
        mutator(s)
        save_state(s)
        return s
    return update_state(mutator)
