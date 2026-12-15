"""
Разбор сделки: цифры считает бот, текст объясняет модель.

Принцип: ни одна цифра в разборе не приходит от модели.
Модель получает уже посчитанные значения (вход, выход, плечо, стоп, цель,
ликвидация, риск) и делает только три вещи:
  1) что именно было ошибкой,
  2) какие зоны/уровни смотреть в следующий раз,
  3) что из этого повторяемо, а что — удача.
"""
import os, json, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
import core
try:
    import ai
except Exception:
    ai = None

MAINT = {"default": 0.012, "NVDA": 0.03}   # доля поддерживающей маржи по рынкам


def liquidation_price(side, entry, lev):
    """Ликвидация: 100%/плечо минус поддерживающая маржа."""
    m = MAINT.get("default", 0.012)
    frac = (1.0 / lev) - m
    if frac <= 0:
        return None
    return entry * (1 + frac) if side == "short" else entry * (1 - frac)


def stop_levels(entry, lev, side, atr_pct=0.0):
    """
    Разумные стопы по входу и плечу.
    Ниже — уровень, на котором сделка уже стоит слишком много.
    """
    risk_budget = 0.05                      # регламент: риск на сделку ≤5% маржи позиции
    # Убыток в марже = (движение цены) x плечо x маржа.
    # Чтобы убыток = 5% маржи, движение цены = 5% / плечо.
    stop_price_move = risk_budget / lev     # в долях цены
    out = {}
    if side == "short":
        out["recommended_stop"] = entry * (1 + stop_price_move)
        out["recommended_take"] = entry * (1 - 2 * stop_price_move)
        out["liq"] = liquidation_price("short", entry, lev)
    else:
        out["recommended_stop"] = entry * (1 - stop_price_move)
        out["recommended_take"] = entry * (1 + 2 * stop_price_move)
        out["liq"] = liquidation_price("long", entry, lev)
    out["risk_budget_pct"] = risk_budget * 100
    out["stop_move_pct"] = stop_price_move * 100
    out["entry"] = entry
    out["lev"] = lev
    out["side"] = side
    return out


def compute(trade):
    """trade: {side, entry, exit, lev, margin, pnl, fee, sym}."""
    entry = float(trade["entry"])
    exit_ = float(trade.get("exit") or entry)
    lev = float(trade.get("lev") or 1)
    margin = float(trade.get("margin") or 0)
    pnl = float(trade.get("pnl") or 0)
    fee = float(trade.get("fee") or 0)
    side = trade.get("side") or "long"

    move_pct = ((exit_ - entry) / entry) * (100 if side == "long" else -100)
    lev_out = stop_levels(entry, lev, side)
    liq = lev_out["liq"]
    liq_dist = None
    if liq:
        liq_dist = ((liq - entry) / entry) * (100 if side == "long" else -100)

    # риск в марже, если бы стоп стоял на рекомендованном уровне
    risk_margin = None
    risk_pct_margin = None
    if margin and lev:
        risk_pct_margin = abs(lev_out["recommended_stop"] - entry) / entry * lev * 100
        risk_margin = abs(lev_out["recommended_stop"] - entry) / entry * lev * margin
    # стоп не должен стоять за ликвидацией
    stop_beyond_liq = False
    liq = lev_out["liq"]
    if liq:
        if side == "short":
            stop_beyond_liq = lev_out["recommended_stop"] > liq
        else:
            stop_beyond_liq = lev_out["recommended_stop"] < liq

    # результат в процентах от маржи
    roi = None
    if margin:
        roi = (pnl / margin) * 100

    return {
        "sym": trade.get("sym", ""),
        "side": side,
        "entry": entry,
        "exit": exit_,
        "lev": lev,
        "margin": margin,
        "pnl": pnl,
        "fee": fee,
        "move_pct": move_pct,
        "liq": liq,
        "liq_distance_pct": liq_dist,
        "recommended_stop": lev_out["recommended_stop"],
        "recommended_take": lev_out["recommended_take"],
        "stop_move_pct": lev_out["stop_move_pct"],
        "risk_budget_pct": lev_out["risk_budget_pct"],
        "risk_margin": risk_margin,
        "risk_pct_margin": risk_pct_margin,
        "stop_beyond_liq": stop_beyond_liq,
        "roi_pct": roi,
    }


def numbers_text(c):
    """Цифровая часть разбора — собирает бот, не модель."""
    lines = []
    lines.append("<b>Цифры сделки</b>")
    lines.append("%s %s: вход %.4f → выход %.4f" % (
        c["side"].upper(), c.get("sym", ""), c["entry"], c["exit"]))
    lines.append("Движение: %+.2f%% · плечо %.0fx" % (c["move_pct"], c["lev"]))
    if c["pnl"]:
        lines.append("Результат: %+.2f баллов (комиссия %.2f)" % (c["pnl"], c["fee"]))
    if c["roi_pct"] is not None:
        lines.append("В процентах от маржи: %+.1f%%" % c["roi_pct"])
    if c["liq"]:
        lines.append("Ликвидация при %.0fx: %.4f (%+.1f%% от входа)" % (
            c["lev"], c["liq"], c["liq_distance_pct"]))
    lines.append("Стоп по риск-рамке (%.0f%% депозита): %.4f" % (
        c["risk_budget_pct"], c["recommended_stop"]))
    lines.append("Цель по рамке 2R: %.4f" % c["recommended_take"])
    if c["risk_margin"] is not None:
        lines.append("Убыток при таком стопе: %.2f маржи (%.1f%% от маржи)" % (
            c["risk_margin"], c["risk_pct_margin"]))
    if c.get("stop_beyond_liq"):
        lines.append("⚠️ Стоп по рамке оказался за ликвидацией — при таком плече "
                     "уровень риска надо сузить.")
    return "\n".join(lines)


PROMPT = """Ты — аналитик в проекте «Дом старейшин». Пишешь разбор сделки на русском.

Правила:
- БЕЗ ХОЛОСТЫХ СЛОВ. Коротко, по делу, как в разборе для новичка.
- НИ ОДНОЙ ЦИФРЫ ОТ СЕБЯ. Все числа уже посчитаны и приведены ниже — используй только их.
- Если числа не хватает для вывода — прямо скажи, чего не хватает.
- Не хвали и не моральничай. Разбор — инструмент, а не оценка личности.
- Без обещаний доходности. Без призывов вложить деньги.
- Не выдумывай новости, которых не было в данных.
- Структура ответа (3–4 коротких абзаца, можно списком):
  1) Что произошло по факту: вход, направление, итог.
  2) Где была ошибка или где всё было правильно — по риск-рамке.
  3) Какие уровни смотреть в следующий раз (зоны, а не «держись»).
  4) Что повторяемо, а что было удачей.

Данные сделки:
{d}
"""


def ai_text(c, uid=None):
    """Текстовая часть разбора от модели. Пустая строка, если ИИ недоступен."""
    if ai is None or not ai.available():
        return ""
    d = json.dumps(c, ensure_ascii=False, indent=1)
    txt, err = ai.ask(PROMPT.format(d=d), uid=uid)
    if err:
        core.log("AI review err:", err)
        return ""
    return txt.strip()


def full_review(trade, uid=None):
    """Полный разбор: сначала цифры (бот), потом текст (модель)."""
    c = compute(trade)
    out = [numbers_text(c)]
    t = ai_text(c, uid=uid)
    if t:
        out.append("<b>Разбор</b>\n" + t)
    else:
        out.append("<b>Разбор</b>\n"
                   "ИИ-разбор сейчас недоступен — числовая часть выше полностью достоверна: "
                   "это расчёт по вашей сделке, а не совет.")
    return "\n\n".join(out)
