"""
Розыгрыш «Дом старейшин».
Сбор данных ограничен: только публичные Telegram ID участников, для целей розыгрыша.
Выгрузка наружу не предусмотрена (правила Mira).
"""
import os, json, datetime, secrets, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard

CFG = core.CFG
STATE = os.path.join(BASE, "state.json")
DRAW_DATE = "2027-01-07"
START_TS = "2026-12-15T09:00:00"   # МСК
END_TS   = "2027-01-06T23:59:00"   # МСК

def window_state():
    """Окно приёма заявок. Возвращает (открыто, сообщение)."""
    now = core.msk_now()
    start = datetime.datetime.fromisoformat(START_TS).replace(tzinfo=core.MSK)
    end = datetime.datetime.fromisoformat(END_TS).replace(tzinfo=core.MSK)
    if now < start:
        return False, (f"Приём заявок ещё не начался — старт {START_TS.replace('T',' в ')} МСК. "
                       "Следите за анонсом в канале @dom_stareishin.")
    if now > end:
        return False, "Приём заявок завершён. Итоги — 7 января 2027 в 20:00 МСК в канале @dom_stareishin."
    return True, ""

def prize_text():
    return ("<b>Призы розыгрыша «Дом старейшин»</b>\n\n"
            "<b>10 победителей:</b>\n"
            "🥇 1 место — Telegram Premium на 12 месяцев + подарок 💎\n"
            "🥈 2–3 места — Telegram Premium на 6 месяцев + подарок 🏆\n"
            "🎖 4–5 места — Telegram Premium на 3 месяца + подарок 🎁\n"
            "🧸 6–10 места — новогодний подарок Telegram + PDF-чек-лист риск-менеджмента\n"
            "🎁 Отдельно за буст канала — Telegram Premium на 3 месяца + подарок 💝\n\n"
            "🔑 Все 10 победителей — вход в закрытую группу проекта на 1 месяц "
            "(тренажёр сделки, разборы, материалы) по промокоду.\n"
            "<b>Плюс 19 дополнительных подарков</b> — тем, кто участвует и зовёт друзей.\n\n"
            "Номиналы подарков: 🎁 25 · 🌹 25 · 🎂 50 · 💐 50 · 🚀 50 · 🍾 50 · "
            "🏆 100 · 💍 100 · 💎 100 Stars.\n\n"
            "<b>Условия:</b> подписка на @dom_stareishin + кнопка «✅ Участвовать» под конкурсным постом.\n"
            "Бонусный билет: буст канала (голос) — +1. Друг по вашей ссылке — +1.\n\n"
            "Приём заявок: 15 декабря 2026, 09:00 — 6 января 2027, 23:59 (МСК).\n"
            f"Итоги — {DRAW_DATE}, 20:00 МСК, в канале.\n\n"
            + core.LEGAL["disclaimer_short"])

def join(uid):
    """Участие в розыгрыше. Только публичный Telegram ID."""
    ok, why = guard.check("join_giveaway", f"join {uid}")
    if not ok:
        return {"ok": False, "reason": why}
    open_now, msg = window_state()
    if not open_now:
        return {"ok": False, "reason": msg}
    s = core.load_state()
    p = s.setdefault("participants", {})
    k = str(uid)
    if k not in p:
        p[k] = {"tickets": 1, "boosted": False, "joined_at": core.msk_now().isoformat()}
        core.save_state(s)
        return {"ok": True, "new": True, "tickets": 1}
    return {"ok": True, "new": False, "tickets": p[k].get("tickets", 1)}

def add_boost(uid):
    s = core.load_state()
    p = s.setdefault("participants", {}).setdefault(str(uid), {"tickets": 1, "boosted": False})
    if not p.get("boosted"):
        p["boosted"] = True
        p["tickets"] = p.get("tickets", 1) + 1
        core.save_state(s)
        return True
    return False

PROMO_GROUP_CODE = "DOMSTAR"

def place_label(idx):
    return f"{idx} место"

def winner_promo_text(place):
    """Текст для победителя: промокод на вход в закрытую группу."""
    return ("<b>Поздравляем! Вы победитель розыгрыша «Дом старейшин».</b>\n\n"
            "Ваше место: " + place + ".\n\n"
            "Вход в закрытую группу проекта на 1 месяц — промокод "
            "<code>" + PROMO_GROUP_CODE + "</code>.\n"
            "В группе: тренажёр сделки на реальных котировках, разборы ваших сделок, "
            "материалы по риск-менеджменту.\n\n"
            "Промокод вводится в боте @dom_stareishin_ai командой /promo "
            + PROMO_GROUP_CODE + ".\n\n"
            "Условия: подписка на @dom_stareishin. Срок доступа — 1 месяц с момента активации.\n\n"
            + core.LEGAL["no_income_promise"])

def draw(count=10):
    """Розыгрыш победителей. Только публичные Telegram ID, без выгрузки."""
    s = core.load_state()
    parts = s.get("participants", {})
    if not parts:
        return []
    weighted = []
    for uid, d in parts.items():
        weighted.extend([uid] * int(d.get("tickets", 1)))
    secrets.SystemRandom().shuffle(weighted)
    winners = []
    for uid in weighted:
        if uid not in winners:
            winners.append(uid)
        if len(winners) >= count:
            break
    s["winners"] = winners
    core.save_state(s)
    return winners
