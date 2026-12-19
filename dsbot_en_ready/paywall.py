"""
Приватная комната проекта «Дом старейшин» — тарифный продукт.

Продаётся доступ в закрытую группу проекта (материалы, тренажёр, разборы),
а НЕ доступ к ИИ-ассистенту Mira — это запрещено Terms Mira, раздел 12.
Оплата — Telegram Stars (цифровой товар, provider_token пустой).

Хранится в state['room']:
  room[uid] = {"until": ISO, "tariff": "start|review|halfday|day|week", "granted": bool}
"""
import os, json, datetime, time, hmac, hashlib, base64

BASE = os.path.dirname(os.path.abspath(__file__))
import core

# Секрет подписи токена доступа. Один и тот же у бота и у ds-site.
ROOM_SECRET = os.environ.get("ROOM_SECRET", "").strip()

# billing_mode: "direct" — счёт на баланс бота; "referral" — покупка у Mira по ссылке
CFG_ROOM = {"billing_mode": "direct", "currency": "XTR"}

TARIFFS = [
    {"id": "start",   "stars": 150,  "hours": 2,   "reviews": 3,   "per_day": 2,  "title": "Старт",    "title_en": "Start",     "label": "3 разбора сделки, доступ на 2 часа", "label_en": "3 trade reviews, 2 h of access"},
    {"id": "review",  "stars": 350,  "hours": 6,   "reviews": 8,   "per_day": 3,  "title": "Разбор",   "title_en": "Review",    "label": "8 разборов, доступ на 6 часов", "label_en": "8 reviews, 6 h of access"},
    {"id": "halfday", "stars": 600,  "hours": 12,  "reviews": 16,  "per_day": 5,  "title": "Полдня",   "title_en": "Half-day",  "label": "16 разборов, доступ на 12 часов", "label_en": "16 reviews, 12 h of access"},
    {"id": "day",     "stars": 900,  "hours": 24,  "reviews": 30,  "per_day": 8,  "title": "День",     "title_en": "Day",       "label": "30 разборов за сутки, до 8 в сутки", "label_en": "30 reviews over 24 h, up to 8 per day"},
    {"id": "week",    "stars": 2000, "hours": 168, "reviews": 80,  "per_day": 15, "title": "Неделя",   "title_en": "Week",      "label": "80 разборов за неделю, до 15 в сутки, все материалы", "label_en": "80 reviews over a week, up to 15 per day, all materials"},
]


def _secret():
    return ROOM_SECRET or "dom-stareishin-dev-secret"

def mint_token(uid, rec):
    """Подписанный токен доступа: ds-site проверяет подпись и срок."""
    t = tariff_by_id(rec.get("tariff", "")) or {}
    payload = {
        "uid": str(uid),
        "tid": rec.get("tariff"),
        "until": rec.get("until"),
        "granted_at": rec.get("granted_at"),
        "reviews": int(t.get("reviews", 0)),
        "unlimited": bool(t.get("unlimited", False)),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    body = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    sig = hmac.new(_secret().encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return body + "." + sig

def verify_token(tok):
    """Проверка токена. Возвращает payload или None."""
    try:
        body, sig = str(tok).split(".", 1)
    except Exception:
        return None
    exp = hmac.new(_secret().encode(), body.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(exp, sig):
        return None
    try:
        raw = base64.urlsafe_b64decode(body + "=" * ((-len(body)) % 4))
        p = json.loads(raw.decode())
    except Exception:
        return None
    until = p.get("until")
    if until:
        try:
            if _now() > datetime.datetime.fromisoformat(until):
                return None
        except Exception:
            return None
    return p

def room_secret_set():
    return bool(ROOM_SECRET)

def _now():
    return core.msk_now()

def tariffs_text(lang="ru"):
    if lang == "en":
        lines = ["<b>Private room — Dom Stareishin</b>", "",
                 "Inside: the simulator with live quotes, a review of every trade, "
                 "and materials not published in the open channel.", "",
                 "<b>Tariffs</b>"]
        for t in TARIFFS:
            lines.append(f"• {t.get('title_en', t['title'])} — {t['stars']} Stars / {t.get('label_en', t['label'])}")
        lines += ["", "Pay with Telegram Stars — the button below opens the payment sheet.",
                  "Access is granted automatically after payment and removed when it expires.",
                  "", core.LEGAL.get("disclaimer_short", "")]
        return "\n".join(lines)
    lines = ["<b>Приватная комната «Дом старейшин»</b>", "",
             "Внутри: тренажёр с реальными котировками, разбор каждой сделки "
             "и материалы, которых нет в открытом канале.", "", "<b>Тарифы</b>"]
    for t in TARIFFS:
        lines.append(f"• {t['title']} — {t['stars']} Stars / {t['label']}")
    lines += ["", "Оплата — Telegram Stars, кнопка ниже откроет платёжный лист.",
              "Доступ выдаётся автоматически после оплаты и снимается по истечении.",
              "", core.LEGAL.get("disclaimer_short", "")]
    return "\n".join(lines)

def tariff_by_id(tid):
    return next((t for t in TARIFFS if t["id"] == tid), None)

def access(uid):
    """Текущий доступ пользователя (или None)."""
    s = core.load_state()
    rec = s.get("room", {}).get(str(uid))
    if not rec:
        return None
    until = rec.get("until")
    if until:
        try:
            if _now() > datetime.datetime.fromisoformat(until):
                return None
        except Exception:
            return None
    return rec

def grant(uid, tariff_id, hours=None):
    t = tariff_by_id(tariff_id)
    if not t:
        return None
    hours = hours or t["hours"]
    rec = {}

    def mutator(st):
        room = st.setdefault("room", {})
        old = room.get(str(uid)) or {}
        # продление: если доступ ещё живой — добавляем срок, иначе — от текущего момента
        base = _now()
        if old.get("until"):
            try:
                ob = datetime.datetime.fromisoformat(old["until"])
                if ob > base:
                    base = ob
            except Exception:
                pass
        until = base + datetime.timedelta(hours=hours)
        rec.update({"tariff": tariff_id, "stars": t["stars"], "until": until.isoformat(),
                    "granted_at": _now().isoformat(), "granted": True,
                    "reviews_left": int(t.get("reviews", 0)),
                    "unlimited": bool(t.get("unlimited", False)),
                    "per_day": int(t.get("per_day", 0)),
                    "reviews_used": int(old.get("reviews_used", 0))})
        room[str(uid)] = rec
        # доступ в закрытую группу — тем же ключом, что ждёт /joinclub
        club = st.setdefault("club", {})
        # помечаем, что запись выдана оплатой комнаты (чтобы revoke мог её снять)
        club[str(uid)] = ("room:Project closed group access: tariff \u00ab%s\u00bb" % t.get("title_en", t["title"]))
        st.setdefault("room_revenue", {"total": 0, "count": 0})
        st["room_revenue"]["total"] = int(st["room_revenue"].get("total", 0)) + t["stars"]
        st["room_revenue"]["count"] = int(st["room_revenue"].get("count", 0)) + 1

    # транзакционно: без блокировки два параллельных платежа теряли друг друга
    core.update_state(mutator)
    core.log("ROOM GRANT:", uid, tariff_id, "until", rec.get("until"))
    return rec

def grant_promo_access(uid, grants_text):
    """Промокод = полный доступ в комнату без ограничения числа разборов."""
    def mutator(st):
        room = st.setdefault("room", {})
        club = st.setdefault("club", {})
        rec = room.get(str(uid)) or {}
        until = rec.get("until")
        base = _now()
        if until:
            try:
                ob = datetime.datetime.fromisoformat(until)
                if ob > base:
                    base = ob
            except Exception:
                pass
        until = base + datetime.timedelta(hours=24 * 31)
        room[str(uid)] = {"tariff": "promo", "stars": 0, "until": until.isoformat(),
                          "granted_at": _now().isoformat(), "granted": True,
                          "reviews_left": 0, "unlimited": True, "per_day": 10,
                          "reviews_used": int(rec.get("reviews_used", 0)),
                          "grants": grants_text}
        club[str(uid)] = grants_text
    core.update_state(mutator)
    return access(uid)

def room_info(uid):
    """Текущее состояние доступа: тариф, срок, остаток разборов."""
    rec = access(uid)
    if not rec:
        return {"ok": False, "reason": "no_access"}
    t = tariff_by_id(rec.get("tariff", "")) or {}
    unlimited = bool(rec.get("unlimited", t.get("unlimited", False)))
    return {"ok": True, "tariff": rec.get("tariff"), "until": rec.get("until"),
            "unlimited": unlimited, "per_day": int(rec.get("per_day", t.get("per_day", 0)) or 0),
            "reviews_left": (None if unlimited else int(rec.get("reviews_left", 0))),
            "reviews_used": int(rec.get("reviews_used", 0)),
            "token": mint_token(uid, rec)}

def use_review(uid):
    """Списать один ИИ-разбор. False — доступ не позволяет."""
    res = {"ok": False}
    def mutator(st):
        room = st.get("room", {})
        rec = room.get(str(uid))
        if not rec:
            res["reason"] = "no_access"; return
        until = rec.get("until")
        if until:
            try:
                if _now() > datetime.datetime.fromisoformat(until):
                    res["reason"] = "expired"; return
            except Exception:
                res["reason"] = "expired"; return
        unlimited = bool(rec.get("unlimited"))
        left = int(rec.get("reviews_left", 0))
        if not unlimited and left <= 0:
            res["reason"] = "no_reviews"; return
        t = tariff_by_id(rec.get("tariff", "")) or {}
        per_day = int(rec.get("per_day", t.get("per_day", 0)) or 0)
        if per_day > 0:
            day = _now().strftime("%Y-%m-%d")
            daily = rec.setdefault("daily", {})
            if int(daily.get(day, 0)) >= per_day:
                res["reason"] = "daily_limit"; return
            daily[day] = int(daily.get(day, 0)) + 1
        if not unlimited:
            rec["reviews_left"] = left - 1
        rec["reviews_used"] = int(rec.get("reviews_used", 0)) + 1
        res.update({"ok": True, "unlimited": unlimited,
                    "reviews_left": (None if unlimited else rec["reviews_left"]),
                    "reviews_used": rec["reviews_used"], "per_day": per_day})
    core.update_state(mutator)
    return res


def room_info_from_token(tok):
    """Проверка токена и живой записи в state. ds-site спрашивает бота."""
    p = verify_token(tok)
    if not p:
        return {"ok": False, "reason": "bad_token"}
    uid = str(p.get("uid") or "")
    rec = access(uid)
    if not rec:
        return {"ok": False, "reason": "no_access"}
    t = tariff_by_id(rec.get("tariff", "")) or {}
    unlimited = bool(rec.get("unlimited", t.get("unlimited", False)))
    return {"ok": True, "uid": uid, "tariff": rec.get("tariff"), "until": rec.get("until"),
            "unlimited": unlimited, "per_day": int(rec.get("per_day", t.get("per_day", 0)) or 0),
            "reviews_left": (None if unlimited else int(rec.get("reviews_left", 0))),
            "reviews_used": int(rec.get("reviews_used", 0))}


def room_check_by_uid(uid):
    """Проверка доступа по uid для сервер-to-server запроса ds-site."""
    rec = access(str(uid))
    if not rec:
        return {"ok": False, "reason": "no_access"}
    t = tariff_by_id(rec.get("tariff", "")) or {}
    unlimited = bool(rec.get("unlimited", t.get("unlimited", False)))
    return {"ok": True, "uid": str(uid), "tariff": rec.get("tariff"), "until": rec.get("until"),
            "unlimited": unlimited,
            "per_day": int(rec.get("per_day", t.get("per_day", 0)) or 0),
            "reviews_left": (None if unlimited else int(rec.get("reviews_left", 0))),
            "reviews_used": int(rec.get("reviews_used", 0))}

def use_review_by_uid(uid):
    return use_review(str(uid))

def revoke_expired():
    """Снимает истёкший доступ. Вызывается фоновым циклом."""
    changed = False

    def mutator(st):
        nonlocal changed
        room = st.get("room", {})
        for uid, rec in list(room.items()):
            until = rec.get("until")
            if not until:
                continue
            try:
                if _now() > datetime.datetime.fromisoformat(until):
                    rec["granted"] = False
                    rec["revoked_at"] = _now().isoformat()
                    changed = True
            except Exception:
                continue
        if changed:
            # снимаем и запись в club, если её выдал оплаченный тариф
            club = st.get("club", {})
            for uid, rec in list(room.items()):
                if rec.get("granted") is False:
                    val = club.get(str(uid))
                    if isinstance(val, str) and val.startswith("room:"):
                        club.pop(str(uid), None)

    core.update_state(mutator)
    if changed:
        core.log("ROOM: истёкшие доступы сняты")
    return changed
def status_text(uid, lang="ru"):
    rec = access(uid)
    if lang == "en":
        if not rec:
            return ("<b>Private room — access</b>\n\nNo active access.\n\n"
                    "Send /room to see the tariffs.")
        t = tariff_by_id(rec.get("tariff", "")) or {}
        return ("<b>Private room — access</b>\n\n"
                f"Tariff: {t.get('title', rec.get('tariff'))}\n"
                f"Valid until: {rec.get('until')}\n\n"
                + core.LEGAL.get("disclaimer_short", ""))
    if not rec:
        return ("<b>Private room — access</b>\n\n"
                "No active access.\n\nSend /room to see the tariffs.")
    t = tariff_by_id(rec.get("tariff", "")) or {}
    left = rec.get("reviews_left")
    per_day = rec.get("per_day", 0)
    line = ("Reviews: unlimited." if rec.get("unlimited")
            else f"Reviews left: {left} of {t.get('reviews', left)}.")
    return ("<b>Private room — access</b>\n\n"
            f"Tariff: {t.get('title_en', t.get('title', rec.get('tariff')))}\n"
            f"Valid until: {rec.get('until')}\n"
            f"{line}\n"
            + (f"Not more than {per_day} reviews per day.\n" if per_day else "")
            + "\nToken for the simulator — command /roomtoken.\n\n"
            + core.LEGAL.get("disclaimer_short", ""))

def send_invoice(uid, tariff_id, lang="ru"):
    """Выставляет счёт на оплату тарифа."""
    t = tariff_by_id(tariff_id)
    if not t:
        return {"ok": False, "description": "unknown tariff"}
    if lang == "en":
        title = f"Room {t['title']}"
        desc = f"Private room access, {t['hours']} h. Materials and simulator of the Dom Stareishin project."
        label = f"Room {t['title']}"
    else:
        title = f"Room: {t.get('title_en', t['title'])}"
        desc = f"Доступ в приватную комнату «Дом старейшин» на {t['hours']} ч: тренажёр, разборы, материалы."
        label = f"Комната {t['title']}"
    return core.tg("sendInvoice", chat_id=uid, title=title[:32], description=desc[:255],
                    payload=f"room:{t['id']}"[:128], provider_token="", currency="XTR",
                    prices=json.dumps([{"label": label[:32], "amount": t["stars"]}]))

def handle_successful_payment(uid, payload, amount):
    """Вызывается из runner при successful_payment. payload вида room:start."""
    if not str(payload).startswith("room:"):
        return None
    tid = str(payload).split(":", 1)[1]
    rec = grant(uid, tid)
    return rec
