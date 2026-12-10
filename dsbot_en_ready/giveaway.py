"""
Giveaway for the Elders' House (English channel).
Data collection is limited: only public Telegram IDs of participants, for the giveaway only.
No external export is provided for (Mira rules).
"""
import os, json, datetime, secrets, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard

CFG = core.CFG
STATE = os.path.join(BASE, "state.json")
DRAW_DATE = "2027-01-07"
START_TS = "2026-12-15T09:00:00"   # MSK
END_TS   = "2027-01-06T23:59:00"   # MSK

def window_state():
    """Application window. Returns (open, message)."""
    now = core.msk_now()
    start = datetime.datetime.fromisoformat(START_TS).replace(tzinfo=core.MSK)
    end = datetime.datetime.fromisoformat(END_TS).replace(tzinfo=core.MSK)
    if now < start:
        return False, ("Applications have not opened yet — they start on 15 December 2026 at 09:00 MSK. "
                       "Watch the announcement in @dom_stareishin_en.")
    if now > end:
        return False, "Applications are closed. The draw is on 7 January 2027 at 20:00 MSK in @dom_stareishin_en."
    return True, ""

def prize_text():
    return ("<b>Giveaway prizes — Elders' House</b>\n\n"
            "<b>10 winners:</b>\n"
            "\U0001F947 1st place — Telegram Premium for 12 months + gift \U0001F48E\n"
            "\U0001F948 2nd–3rd — Telegram Premium for 6 months + gift \U0001F3C6\n"
            "\U0001F396 4th–5th — Telegram Premium for 3 months + gift \U0001F381\n"
            "\U0001F9F8 6th–10th — a New Year Telegram gift + the risk-management checklist PDF\n"
            "\U0001F381 Separately for boosting the channel — Telegram Premium for 3 months + gift \U0001F49D\n\n"
            "\U0001F511 All 10 winners get a 1-month pass to the project's private group "
            "(trade simulator, post-mortems, materials) via a promo code.\n"
            "<b>Plus 19 extra gifts</b> for those who take part and invite friends.\n\n"
            "Gift values: \U0001F381 25 · \U0001F339 25 · \U0001F382 50 · \U0001F490 50 · \U0001F680 50 · \U0001F37E 50 · "
            "\U0001F3C6 100 · \U0001F48D 100 · \U0001F48E 100 Stars.\n\n"
            "<b>Conditions:</b> subscribe to @dom_stareishin_en + press the \u2705 Join button under the giveaway post.\n"
            "Bonus ticket: boost the channel (voice) — +1. A friend via your link — +1.\n\n"
            "Applications: 15 December 2026, 09:00 — 6 January 2027, 23:59 (MSK).\n"
            f"Draw — {DRAW_DATE}, 20:00 MSK, in the channel.\n\n"
            + core.LEGAL["disclaimer_short"])

def join(uid):
    """Giveaway entry. Only the public Telegram ID."""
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
    return f"{idx} place"

def winner_promo_text(place):
    """Text for the winner: promo code for the private group."""
    return ("<b>Congratulations! You won the Elders' House giveaway.</b>\n\n"
            "Your place: " + place + ".\n\n"
            "A 1-month pass to the project's private group — promo code "
            "<code>" + PROMO_GROUP_CODE + "</code>.\n"
            "Inside: a trade simulator on real quotes, post-mortems of your trades, "
            "and risk-management materials.\n\n"
            "Enter the code in @dom_stareishin_en_ai with the command /promo "
            + PROMO_GROUP_CODE + ".\n\n"
            "Condition: subscription to @dom_stareishin_en. The pass lasts 1 month from activation.\n\n"
            + core.LEGAL["no_income_promise"])

def draw(count=10):
    """Pick winners. Public Telegram IDs only, no export."""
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
