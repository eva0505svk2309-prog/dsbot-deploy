"""
Приватная комната проекта «Дом старейшин» — тарифный продукт.

Продаётся доступ в закрытую группу проекта (материалы, тренажёр, разборы),
а НЕ доступ к ИИ-ассистенту Mira — это запрещено Terms Mira, раздел 12.
Оплата — Telegram Stars (цифровой товар, provider_token пустой).

Хранится в state['room']:
  room[uid] = {"until": ISO, "tariff": "start|review|halfday|day|week", "granted": bool}
"""
import os, json, datetime, time

BASE = os.path.dirname(os.path.abspath(__file__))
import core

# billing_mode: "direct" — счёт на баланс бота; "referral" — покупка у Mira по ссылке
CFG_ROOM = {"billing_mode": "direct", "currency": "XTR"}

TARIFFS = [
    {"id": "start",   "stars": 150,  "hours": 2,  "title": "Старт",    "title_en": "Start",     "label": "Разбор одной сделки, разбор на 2 часа"},
    {"id": "review",  "stars": 350,  "hours": 6,  "title": "Разбор",   "title_en": "Review",    "label": "Полный разбор, 6 часов доступа"},
    {"id": "halfday", "stars": 600,  "hours": 12, "title": "Полдня",   "title_en": "Half-day",  "label": "Полдня в закрытой группе, 12 часов"},
    {"id": "day",     "stars": 900,  "hours": 24, "title": "День",     "title_en": "Day",       "label": "Сутки доступа и все материалы"},
    {"id": "week",    "stars": 2000, "hours": 168, "title": "Неделя",   "title_en": "Week",      "label": "Неделя доступа: тренажёр, разборы, материалы"},
]

def _now():
    return core.msk_now()

def tariffs_text(lang="en"):
    if lang == "en":
        lines = ["<b>Private room — Dom Stareishin</b>", "",
                 "Inside: the simulator with live quotes, a review of every trade, "
                 "and materials not published in the open channel.", "",
                 "<b>Tariffs</b>"]
        for t in TARIFFS:
            lines.append(f"• {t.get('title_en', t['title'])} — {t['stars']} Stars / {t['hours']} h")
        lines += ["", "Pay with Telegram Stars — the button below opens the payment sheet.",
                  "Access is granted automatically after payment and removed when it expires.",
                  "", core.LEGAL.get("disclaimer_short", "")]
        return "\n".join(lines)
    lines = ["<b>Приватная комната «Дом старейшин»</b>", "",
             "Внутри: тренажёр с реальными котировками, разбор каждой сделки "
             "и материалы, которых нет в открытом канале.", "", "<b>Тарифы</b>"]
    for t in TARIFFS:
        lines.append(f"• {t['title']} — {t['stars']} Stars / {t['hours']} ч — {t['label']}")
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
                    "granted_at": _now().isoformat(), "granted": True})
        room[str(uid)] = rec
        # доступ в закрытую группу — тем же ключом, что ждёт /joinclub
        club = st.setdefault("club", {})
        # помечаем, что запись выдана оплатой комнаты (чтобы revoke мог её снять)
        club[str(uid)] = ("room:Доступ в закрытую группу проекта: тариф «%s»" % t["title"])
        st.setdefault("room_revenue", {"total": 0, "count": 0})
        st["room_revenue"]["total"] = int(st["room_revenue"].get("total", 0)) + t["stars"]
        st["room_revenue"]["count"] = int(st["room_revenue"].get("count", 0)) + 1

    # транзакционно: без блокировки два параллельных платежа теряли друг друга
    core.update_state(mutator)
    core.log("ROOM GRANT:", uid, tariff_id, "until", rec.get("until"))
    return rec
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
def status_text(uid, lang="en"):
    rec = access(uid)
    if lang == "en":
        if not rec:
            return ("<b>Private room — access</b>\n\nNo active access.\n\n"
                    "Send /room to see the tariffs.")
        t = tariff_by_id(rec.get("tariff", "")) or {}
        return ("<b>Private room — access</b>\n\n"
                f"Tariff: {t.get('title_en', t.get('title'))}\n"
                f"Valid until: {rec.get('until')}\n\n"
                + core.LEGAL.get("disclaimer_short", ""))
    if not rec:
        return ("<b>Приватная комната — доступ</b>\n\n"
                "Активного доступа нет.\n\nОтправьте /room — там тарифы.")
    t = tariff_by_id(rec.get("tariff", "")) or {}
    return ("<b>Приватная комната — доступ</b>\n\n"
            f"Тариф: {t.get('title', rec.get('tariff'))}\n"
            f"Действует до: {rec.get('until')}\n\n"
            + core.LEGAL.get("disclaimer_short", ""))

def send_invoice(uid, tariff_id, lang="en"):
    """Выставляет счёт на оплату тарифа."""
    t = tariff_by_id(tariff_id)
    if not t:
        return {"ok": False, "description": "unknown tariff"}
    if lang == "en":
        title = f"Room {t.get('title_en', t['title'])}"
        desc = f"Private room access, {t['hours']} h. Materials and simulator of the Dom Stareishin project."
        label = f"Room {t.get('title_en', t['title'])}"
    else:
        title = f"Room {t['title']}"
        desc = f"Private room access for {t['hours']} h: simulator, trade reviews, materials."
        label = f"Room {t['title']}"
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
