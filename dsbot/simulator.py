"""
Тренажёр с разбором сделки (симулятор).
Виртуальный баланс, реальные котировки, шорт/лонг, плечо до 5x.
После закрытия — автоматический разбор: ошибки, плечо, стоп, результат.
Данные: только внутри бота, ничего не выгружается наружу.
"""
import os, json, datetime, urllib.request, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core

START_BALANCE = 100000.0
MAX_LEV = 5.0
ASSETS = {
    "BTC": ("bitcoin", "BTC", 1000.0),
    "ETH": ("ethereum", "ETH", 100.0),
    "SOL": ("solana", "SOL", 20.0),
    "TON": ("the-open-network", "TON", 3.0),
    "XRP": ("ripple", "XRP", 1.0),
    "DOGE": ("dogecoin", "DOGE", 0.15),
    "BNB": ("binancecoin", "BNB", 300.0),
    "ADA": ("cardano", "ADA", 0.4),
    "AVAX": ("avalanche-2", "AVAX", 20.0),
    "LINK": ("chainlink", "LINK", 12.0),
    "DOT": ("polkadot", "DOT", 4.0),
    "LTC": ("litecoin", "LTC", 70.0),
    "ATOM": ("cosmos", "ATOM", 5.0),
    "NEAR": ("near", "NEAR", 3.0),
    "ARB": ("arbitrum", "ARB", 0.5),
    "OP": ("optimism", "OP", 0.9),
    "INJ": ("injective-protocol", "INJ", 15.0),
    "SUI": ("sui", "SUI", 1.2),
    "APT": ("aptos", "APT", 5.0),
    "PEPE": ("pepe", "PEPE", 0.000008),
    "WIF": ("dogwifcoin", "WIF", 1.4),
}
_cache = {}

def price(sym):
    """Текущая цена в USD. CoinGecko, при отказе — Yahoo Finance."""
    sym = sym.upper()
    if sym in ASSETS:
        cg_id = ASSETS[sym][0]
    else:
        cg_id = sym.lower()
    key = cg_id
    now = datetime.datetime.now().timestamp()
    if key in _cache and now - _cache[key][0] < 30:
        return _cache[key][1]
    val = None
    try:
        u = f"https://api.coingecko.com/api/v3/simple/price?ids={cg_id}&vs_currencies=usd"
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
        d = json.loads(urllib.request.urlopen(req, timeout=10).read().decode())
        val = d.get(cg_id, {}).get("usd")
    except Exception:
        val = None
    if not val:
        try:
            u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}-USD?interval=1d&range=1"
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            d = json.loads(urllib.request.urlopen(req, timeout=10).read().decode())
            val = d["chart"]["result"][0]["meta"]["regularMarketPrice"]
        except Exception:
            val = None
    if val:
        _cache[key] = (now, float(val))
    return float(val) if val else None

def _acc(uid):
    s = core.load_state()
    accs = s.setdefault("sim", {})
    a = accs.setdefault(str(uid), {"balance": START_BALANCE, "pos": None, "history": [], "logs": []})
    return s, a

def _save(s):
    core.save_state(s)

def balance(uid):
    s, a = _acc(uid)
    a["balance"] = round(a["balance"], 2)
    return {"balance": a["balance"], "start": START_BALANCE,
            "pnl": round(a["balance"] - START_BALANCE, 2)}

def pos(uid):
    s, a = _acc(uid)
    p = a.get("pos")
    if not p:
        return None
    cur = price(p["sym"])
    if cur:
        p["cur"] = cur
        direction = 1 if p["side"] == "long" else -1
        p["pnl"] = round((cur - p["entry"]) * p["size"] * direction, 2)
        p["pnl_pct"] = round((cur - p["entry"]) / p["entry"] * 100 * direction, 2)
        p["equity"] = round(a["balance"] + p["pnl"], 2)
        _save(s)
    return p

def open_pos(uid, sym, side, margin, lev):
    """margin — доля свободного баланса в % (по умолчанию 10)."""
    s, a = _acc(uid)
    if a.get("pos"):
        return {"ok": False, "reason": "Позиция уже открыта. Сначала закройте её: /sim close"}
    sym = sym.upper()
    if sym not in ASSETS:
        return {"ok": False, "reason": f"Актив {sym} не поддерживается. Доступные: {', '.join(sorted(ASSETS))}"}
    if side not in ("long", "short"):
        return {"ok": False, "reason": "Сторона: long или short."}
    lev = max(1.0, min(float(lev), MAX_LEV))
    px = price(sym)
    if not px:
        return {"ok": False, "reason": "Котировка недоступна, попробуйте позже."}
    bal = a["balance"]
    m = bal * (margin / 100.0)
    size = (m * lev) / px
    a["pos"] = {"sym": sym, "side": side, "entry": px, "size": round(size, 8),
                "margin": round(m, 2), "lev": lev, "pnl": 0.0,
                "opened": datetime.datetime.now().isoformat()}
    a["logs"].append(f"{datetime.datetime.now():%d.%m %H:%M} — открыта {side.upper()} {sym} x{lev:.0f}, маржа {m:.0f} баллов")
    _save(s)
    return {"ok": True, "pos": a["pos"], "balance": round(bal, 2)}

def close_pos(uid, reason="manual"):
    s, a = _acc(uid)
    p = a.get("pos")
    if not p:
        return {"ok": False, "reason": "Открытых позиций нет."}
    cur = price(p["sym"]) or p["entry"]
    direction = 1 if p["side"] == "long" else -1
    pnl = round((cur - p["entry"]) * p["size"] * direction, 2)
    a["balance"] = round(a["balance"] + pnl, 2)
    a["pos"] = None
    trade = {"sym": p["sym"], "side": p["side"], "entry": p["entry"], "exit": cur,
             "size": p["size"], "lev": p["lev"], "margin": p["margin"],
             "pnl": pnl, "pnl_pct": round((cur - p["entry"]) / p["entry"] * 100 * direction, 2),
             "reason": reason, "closed": datetime.datetime.now().isoformat(),
             "review": review(p, cur, pnl, reason)}
    a["history"].append(trade)
    a["logs"].append(f"{datetime.datetime.now():%d.%m %H:%M} — закрыта {p['side'].upper()} {p['sym']}, результат {pnl:+.0f} баллов")
    _save(s)
    return {"ok": True, "trade": trade, "balance": a["balance"]}

def review(p, cur, pnl, reason):
    """Разбор сделки: где ошибся, почему проиграл, подобрал ли плечо."""
    errs = []
    notes = []
    direction = 1 if p["side"] == "long" else -1
    pct = round((cur - p["entry"]) / p["entry"] * 100 * direction, 2)
    risk_pct = abs(pct)
    lev = p["lev"]
    if pnl < 0:
        if lev >= 4:
            errs.append(f"Плечо x{lev:.0f} при убытке {risk_pct:.1f}% — усилило просадку. На обучении максимум x3.")
        if reason == "manual":
            errs.append("Закрыли вручную в минус. Правило: выход по правилам, а не по панике.")
    elif pnl > 0:
        if lev >= 4:
            notes.append(f"Плечо x{lev:.0f} — рискованно: прибыль на 1–2% случайна. Плечо — множитель риска, а не дохода.")
        else:
            notes.append("Плечо в рамках риск-менеджмента. Дисциплина важнее результата.")
    else:
        notes.append("Цена не пошла в вашу сторону — решение было принято по правилам, до нуля.")
    if risk_pct > 25:
        errs.append(f"Движение {pct:.1f}% — это не разбор сделки, а лотерея. Плечо до x5 на x100000 баллов.")
    if p["margin"] > 0.15 * START_BALANCE:
        errs.append(f"Маржа {p['margin']:.0f} баллов — больше 15% баланса на одну идею.")
    if not errs:
        errs.append("Явных нарушений рамки не найдено.")
    if pnl > 0 and lev >= 4:
        verdict = "Плюс. Но выигрыш на высоком плече — не система."
    elif pnl > 0:
        verdict = "Плюс, сделка в рамке."
    elif pnl == 0:
        verdict = "Пока в ноль: цена не пошла. Решение принималось по правилам — это уже результат."
    else:
        verdict = "Минус. Главное — выйти по правилам, а не по эмоции."
    return {"errors": errs, "notes": notes, "verdict": verdict}

def stats(uid):
    s, a = _acc(uid)
    h = a.get("history", [])
    wins = [t for t in h if t["pnl"] > 0]
    losses = [t for t in h if t["pnl"] < 0]
    flats = [t for t in h if t["pnl"] == 0]
    tot = round(sum(t["pnl"] for t in h), 2)
    return {"balance": round(a["balance"], 2), "trades": len(h), "wins": len(wins),
            "losses": len(losses),
            "flats": len(flats),
            "winrate": round(len(wins) / len(h) * 100, 1) if h else 0.0,
            "pnl": tot,
            "avg_win": round(sum(t["pnl"] for t in wins) / len(wins), 2) if wins else 0,
            "avg_loss": round(sum(t["pnl"] for t in losses) / len(losses), 2) if losses else 0}
