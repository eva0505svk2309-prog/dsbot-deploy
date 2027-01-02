"""
Trade simulator: virtual balance of 100,000 points, real quotes,
long/short, leverage up to 5x. The position works out against the market
and shows plus/minus. After closing — a review.
"""
import os, json, datetime, urllib.request, urllib.parse, sys, time
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core
try:
    import review
except Exception:
    review = None

START_BALANCE = 100000.0
MAX_LEV = 5.0

CRYPTO = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT", "XAU": "PAXGUSDT"}
YAHOO  = {"SPY": "SPY", "US100": "^NDX", "EURUSD": "EURUSD=X", "GBPUSD": "GBPUSD=X",
          "XAG": "XAGUSD=X", "BRENTOIL": "BZ=F", "WTI": "CL=F", "US10Y": "^TNX",
          "NVDA": "NVDA", "AAPL": "AAPL", "TSLA": "TSLA", "AMZN": "AMZN", "META": "META",
          "GOOGL": "GOOGL", "MSFT": "MSFT", "AMD": "AMD", "INTC": "INTC", "COIN": "COIN",
          "MSTR": "MSTR", "PLTR": "PLTR", "HOOD": "HOOD", "CRCL": "CRCL", "SNDK": "SNDK"}
ALL = dict(CRYPTO); ALL.update(YAHOO)

def _get(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()

def _crypto_price(pair):
    """Crypto: binance-vision -> coinbase -> okx."""
    try:
        d = json.loads(_get(f"https://data-api.binance.vision/api/v3/ticker/price?symbol={pair}"))
        return float(d["price"])
    except Exception:
        pass
    base = pair[:-4] if pair.endswith("USDT") else pair
    try:
        d = json.loads(_get(f"https://api.coinbase.com/v2/prices/{base}-USD/spot"))
        return float(d["data"]["amount"])
    except Exception:
        pass
    try:
        d = json.loads(_get(f"https://www.okx.com/api/v5/market/ticker?instId={base}-USDT"))
        return float(d["data"][0]["last"])
    except Exception:
        return None

def _yahoo_price(sym):
    try:
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=1d&interval=1d"
        d = json.loads(_get(u))
        m = d["chart"]["result"][0]["meta"]
        return float(m["regularMarketPrice"])
    except Exception:
        return None

def price(sym):
    """Current price. Crypto — exchanges, stocks/Forex — Yahoo."""
    s = sym.upper()
    if s in CRYPTO:
        return _crypto_price(CRYPTO[s])
    if s in YAHOO:
        return _yahoo_price(YAHOO[s])
    return None

def available():
    return ", ".join(sorted(ALL.keys()))

def _acct(uid):
    s = core.load_state()
    sims = s.setdefault("sim", {})
    a = sims.setdefault(str(uid), {"balance": START_BALANCE, "pos": None, "history": []})
    return s, sims, a

def handle(uid, rest):
    parts = (rest or "").split()
    if not parts:
        s, sims, a = _acct(uid)
        if a.get("pos"):
            p = a["pos"]
            cur = price(p["sym"]) or p["entry"]
            pnl = (cur - p["entry"]) * p["size"] * (1 if p["side"] == "long" else -1)
            p["pnl"] = pnl
            return (f"<b>Open position</b>\n\n"
                    f"{p['side'].upper()} {p['sym']} @ {p['entry']:.4f}\n"
                    f"Leverage: {p['lev']:.0f}x · margin: {p['margin']:.0f} points\n"
                    f"Current price: {cur:.4f}\n"
                    f"Open result: {pnl:+.2f} points\n\n"
                    "Close: /sim close")
        return (f"<b>Simulator</b>\n\n"
                f"Virtual balance: <b>{a['balance']:.2f}</b> points\n"
                "Real quotes, long/short, leverage up to 5x.\n\n"
                "Open a position: <code>/sim long BTC 2000 5</code>\n"
                "View the position: <code>/sim</code>\n"
                "Close the position: <code>/sim close</code>")
    cmd = parts[0].lower()
    if cmd == "close":
        s, sims, a = _acct(uid)
        p = a.get("pos")
        if not p:
            return "No open positions."
        cur = price(p["sym"]) or p["entry"]
        pnl = (cur - p["entry"]) * p["size"] * (1 if p["side"] == "long" else -1)
        fee = p["margin"] * 0.00035
        a["balance"] += pnl - fee + p["margin"]
        a.setdefault("history", []).append({
            "sym": p["sym"], "side": p["side"], "entry": p["entry"], "exit": cur,
            "pnl": round(pnl, 2), "fee": round(fee, 2),
            "lev": p["lev"], "margin": p["margin"],
            "closed": datetime.datetime.now().isoformat()})
        a["pos"] = None
        core.save_state(s)
        trade = {"sym": p["sym"], "side": p["side"], "entry": p["entry"], "exit": cur,
                 "pnl": round(pnl, 2), "fee": round(fee, 2), "lev": p["lev"],
                 "margin": p["margin"]}
        verdict = "plus" if pnl > 0 else "minus"
        return (f"<b>Position closed.</b>\n\n"
                f"{p['side'].upper()} {p['sym']}: entry {p['entry']:.4f} -> exit {cur:.4f}\n"
                f"Result: {pnl:+.2f} points ({verdict}), fee {fee:.2f}\n"
                f"Balance: <b>{a['balance']:.2f}</b> points\n\n"
                "<b>Review:</b>\n" + _review_text(trade, p, cur, pnl, uid) + "\n\n"
                + core.LEGAL["no_income_promise"])
    if cmd in ("long", "short"):
        if len(parts) < 2:
            return "Specify the symbol: /sim long BTC 2000 5"
        sym = parts[1].upper()
        margin = float(parts[2]) if len(parts) > 2 else 1000.0
        lev = float(parts[3]) if len(parts) > 3 else 1.0
        if lev > MAX_LEV:
            lev = MAX_LEV
        s, sims, a = _acct(uid)
        if a.get("pos"):
            return "You already have an open position. Close it: /sim close"
        if margin > a["balance"]:
            return f"Not enough points: available {a['balance']:.2f}"
        entry = price(sym)
        if entry is None:
            return f"Could not get a quote for {sym}. Available: " + available()
        size = margin * lev / entry
        a["pos"] = {"sym": sym, "side": cmd, "entry": entry, "size": size,
                    "margin": margin, "lev": lev, "pnl": 0.0,
                    "opened": datetime.datetime.now().isoformat()}
        a["balance"] -= margin
        core.save_state(s)
        return (f"<b>Position opened.</b>\n\n"
                f"{cmd.upper()} {sym} @ {entry:.4f}\n"
                f"Margin: {margin:.0f} points · leverage {lev:.0f}x · size {size:.4f}\n\n"
                "Check: /sim · close: /sim close")
    return "Command not understood. Examples: /sim long BTC 2000 5, /sim close"

def sim_review(p, cur, pnl):
    """Short review of the trade by the risk-management rules."""
    out = []
    lev = p.get("lev", 1)
    if lev > 3:
        out.append(f"leverage {lev:.0f}x is above the working range (up to 3x) — liquidation risk grows faster than awareness.")
    move = abs(cur - p["entry"]) / p["entry"] * 100
    if p["side"] == "long" and pnl < 0:
        out.append("the long was entered without confirmation — the price went against it and no stop was set.")
    if p["side"] == "short" and pnl < 0:
        out.append("a short without a stop — the rise against the position was limited by nothing.")
    if pnl > 0 and lev > 3:
        out.append("the plus was made at high leverage: the result does not carry over to a series of trades.")
    if not out:
        out.append("the trade fits the risk frame: moderate leverage, size in line with the deposit.")
    out.append("Write the stop and the target down before the next trade — then the review will be about specifics.")
    return " ".join(out)

def _review_text(trade, p, cur, pnl, uid=None):
    """
    Review of a closed trade.
    Full path: review.full_review — the bot does the maths, the model explains it.
    If the AI layer is unavailable (no token, quota, error) the verified
    template review stays — not an empty answer.
    """
    if review is not None:
        try:
            return review.full_review(trade, uid=uid)
        except Exception as e:
            core.log("ERR review:", e)
    return sim_review(p, cur, pnl)
