"""
Trade review: the bot does the maths, the model explains it.

Principle: not a single number in the review comes from the model.
The model receives already-computed values (entry, exit, leverage, stop, target,
liquidation, risk) and does only three things:
  1) what exactly was the mistake,
  2) which zones/levels to watch next time,
  3) what is repeatable and what was luck.
"""
import os, json, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
import core
try:
    import ai
except Exception:
    ai = None

MAINT = {"default": 0.012, "NVDA": 0.03}   # maintenance margin share per market


def liquidation_price(side, entry, lev):
    """Liquidation: 100%/leverage minus the maintenance margin."""
    m = MAINT.get("default", 0.012)
    frac = (1.0 / lev) - m
    if frac <= 0:
        return None
    return entry * (1 + frac) if side == "short" else entry * (1 - frac)


def stop_levels(entry, lev, side, atr_pct=0.0):
    """
    Sensible stops from entry and leverage.
    Below is the level where the trade already costs too much.
    """
    risk_budget = 0.05                      # rule: risk per trade <=5% of the position margin
    # Loss in margin = (price move) x leverage x margin.
    # For a 5% margin loss, price move = 5% / leverage.
    stop_price_move = risk_budget / lev     # as a fraction of price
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

    # risk in margin if the stop stood at the recommended level
    risk_margin = None
    risk_pct_margin = None
    if margin and lev:
        risk_pct_margin = abs(lev_out["recommended_stop"] - entry) / entry * lev * 100
        risk_margin = abs(lev_out["recommended_stop"] - entry) / entry * lev * margin
    # the stop must not sit beyond liquidation
    stop_beyond_liq = False
    liq = lev_out["liq"]
    if liq:
        if side == "short":
            stop_beyond_liq = lev_out["recommended_stop"] > liq
        else:
            stop_beyond_liq = lev_out["recommended_stop"] < liq

    # result as a percentage of margin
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
    """The numeric part of the review — built by the bot, not by the model."""
    lines = []
    lines.append("<b>Trade numbers</b>")
    lines.append("%s %s: entry %.4f -> exit %.4f" % (
        c["side"].upper(), c.get("sym", ""), c["entry"], c["exit"]))
    lines.append("Move: %+.2f%% · leverage %.0fx" % (c["move_pct"], c["lev"]))
    if c["pnl"]:
        lines.append("Result: %+.2f points (fee %.2f)" % (c["pnl"], c["fee"]))
    if c["roi_pct"] is not None:
        lines.append("In percent of margin: %+.1f%%" % c["roi_pct"])
    if c["liq"]:
        lines.append("Liquidation at %.0fx: %.4f (%+.1f%% from entry)" % (
            c["lev"], c["liq"], c["liq_distance_pct"]))
    lines.append("Stop by risk frame (%.0f%% of the deposit): %.4f" % (
        c["risk_budget_pct"], c["recommended_stop"]))
    lines.append("Target by the 2R frame: %.4f" % c["recommended_take"])
    if c["risk_margin"] is not None:
        lines.append("Loss at such a stop: %.2f margin (%.1f%% of margin)" % (
            c["risk_margin"], c["risk_pct_margin"]))
    if c.get("stop_beyond_liq"):
        lines.append("⚠️ The stop from the frame ended up beyond liquidation — at this "
                     "leverage the risk level has to be narrowed.")
    return "\n".join(lines)


PROMPT = """You are an analyst in the "House of Elders" project. You write the trade review in English.

Rules:
- NO EMPTY PHRASES. Short and to the point, like a review written for a beginner.
- NOT A SINGLE NUMBER FROM YOURSELF. All the numbers are already computed and given below — use only those.
- If the data is not enough for a conclusion — say plainly what is missing.
- Do not praise and do not moralise. A review is a tool, not an assessment of a person.
- No promises of returns. No calls to put money in.
- Do not invent news that was not in the data.
- Structure of the answer (3-4 short paragraphs, lists are fine):
  1) What actually happened: entry, direction, outcome.
  2) Where the mistake was, or where everything was right — by the risk frame.
  3) Which levels to watch next time (zones, not "hold on").
  4) What is repeatable and what was luck.

Trade data:
{d}
"""


def ai_text(c, uid=None):
    """The text part of the review from the model. Empty string if the AI is unavailable."""
    if ai is None or not ai.available():
        return ""
    d = json.dumps(c, ensure_ascii=False, indent=1)
    txt, err = ai.ask(PROMPT.format(d=d), uid=uid)
    if err:
        core.log("AI review err:", err)
        return ""
    return txt.strip()


def full_review(trade, uid=None):
    """Full review: first the numbers (bot), then the text (model)."""
    c = compute(trade)
    out = [numbers_text(c)]
    t = ai_text(c, uid=uid)
    if t:
        out.append("<b>Review</b>\n" + t)
    else:
        out.append("<b>Review</b>\n"
                   "The AI review is unavailable right now — the numeric part above is fully "
                   "reliable: it is a calculation on your trade, not advice.")
    return "\n\n".join(out)
