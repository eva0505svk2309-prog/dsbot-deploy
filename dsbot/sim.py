"""
Тренажёр сделки: виртуальный баланс 100 000 баллов, реальные котировки,
лонг/шорт, плечо до 5x. Позиция отрабатывает по рынку, показывает плюс/минус.
После закрытия — разбор.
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

CRYPTO = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT", "XAU": "PAXGUSDT",
          "ZEC": "ZECUSDT", "TRUMP": "TRUMPUSDT", "WLD": "WLDUSDT", "LINK": "LINKUSDT",
          "SUI": "SUIUSDT", "PENGU": "PENGUUSDT", "FIL": "FILUSDT", "ARB": "ARBUSDT",
          "NEAR": "NEARUSDT", "XRP": "XRPUSDT", "ADA": "ADAUSDT", "BNB": "BNBUSDT",
          "DOGE": "DOGEUSDT", "AVAX": "AVAXUSDT", "HBAR": "HBARUSDT"}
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
    """Крипта: binance-vision -> coinbase -> okx."""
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
    """Текущая цена. Крипта — биржи, акции/Форекс — Yahoo."""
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
            return (f"<b>Открытая позиция</b>\n\n"
                    f"{p['side'].upper()} {p['sym']} @ {p['entry']:.4f}\n"
                    f"Плечо: {p['lev']:.0f}x · маржа: {p['margin']:.0f} баллов\n"
                    f"Текущая цена: {cur:.4f}\n"
                    f"Открытый результат: {pnl:+.2f} баллов\n\n"
                    "Закрыть: /sim close")
        return (f"<b>Тренажёр</b>\n\n"
                f"Виртуальный баланс: <b>{a['balance']:.2f}</b> баллов\n"
                "Реальные котировки, лонг/шорт, плечо до 5x.\n\n"
                "Открыть позицию: <code>/sim long BTC 2000 5</code>\n"
                "Посмотреть позицию: <code>/sim</code>\n"
                "Закрыть позицию: <code>/sim close</code>")
    cmd = parts[0].lower()
    if cmd == "close":
        s, sims, a = _acct(uid)
        p = a.get("pos")
        if not p:
            return "Открытых позиций нет."
        cur = price(p["sym"]) or p["entry"]
        pnl = (cur - p["entry"]) * p["size"] * (1 if p["side"] == "long" else -1)
        fee = p["margin"] * 0.00035
        # Возвращаем маржу и добавляем результат сделки.
        a["balance"] += p["margin"] + pnl - fee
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
        verdict = "плюс" if pnl > 0 else "минус"
        return (f"<b>Позиция закрыта.</b>\n\n"
                f"{p['side'].upper()} {p['sym']}: вход {p['entry']:.4f} → выход {cur:.4f}\n"
                f"Результат: {pnl:+.2f} баллов ({verdict}), комиссия {fee:.2f}\n"
                f"Баланс: <b>{a['balance']:.2f}</b> баллов\n\n"
                "<b>Разбор:</b>\n" + _review_text(trade, p, cur, pnl, uid) + "\n\n"
                + core.LEGAL["no_income_promise"])
    if cmd in ("long", "short"):
        if len(parts) < 2:
            return "Укажите символ: /sim long BTC 2000 5"
        sym = parts[1].upper()
        margin = float(parts[2]) if len(parts) > 2 else 1000.0
        lev = float(parts[3]) if len(parts) > 3 else 1.0
        if lev > MAX_LEV:
            lev = MAX_LEV
        s, sims, a = _acct(uid)
        if a.get("pos"):
            return "У вас уже есть открытая позиция. Закройте её: /sim close"
        if margin > a["balance"]:
            return f"Недостаточно баллов: доступно {a['balance']:.2f}"
        entry = price(sym)
        if entry is None:
            return f"Не удалось получить котировку по {sym}. Доступны: " + available()
        size = margin * lev / entry
        a["pos"] = {"sym": sym, "side": cmd, "entry": entry, "size": size,
                    "margin": margin, "lev": lev, "pnl": 0.0,
                    "opened": datetime.datetime.now().isoformat()}
        # Маржа списывается с баланса при открытии и возвращается при закрытии.
        # Раньше стояло "margin * 0.0" — баланс не уменьшался, риск не ограничивался.
        a["balance"] -= margin
        core.save_state(s)
        return (f"<b>Позиция открыта.</b>\n\n"
                f"{cmd.upper()} {sym} @ {entry:.4f}\n"
                f"Маржа: {margin:.0f} баллов · плечо {lev:.0f}x · размер {size:.4f}\n\n"
                "Проверить: /sim · закрыть: /sim close")
    return "Не понимаю команду. Примеры: /sim long BTC 2000 5, /sim close"

def sim_review(p, cur, pnl):
    """Короткий разбор сделки по правилам риск-менеджмента."""
    out = []
    lev = p.get("lev", 1)
    if lev > 3:
        out.append(f"плечо {lev:.0f}x выше рабочего диапазона (до 3x) — риск ликвидации растёт быстрее, чем осознанность.")
    move = abs(cur - p["entry"]) / p["entry"] * 100
    if p["side"] == "long" and pnl < 0:
        out.append("вход в лонг был сделан без подтверждения — цена пошла против, а стоп был не задан.")
    if p["side"] == "short" and pnl < 0:
        out.append("шорт без стопа — рост против позиции не ограничен был ничем.")
    if pnl > 0 and lev > 3:
        out.append("плюс получен на высоком плече: результат не переносится на серию сделок.")
    if not out:
        out.append("сделка в рамках риск-рамки: плечо умеренное, размер соответствует депозиту.")
    out.append("На следующей сделке заранее запишите стоп и цель — тогда разбор будет предметным.")
    return " ".join(out)


def _review_text(trade, p, cur, pnl, uid=None):
    """
    Разбор закрытой сделки.
    Полный путь: review.full_review — цифры считает бот, текст объясняет модель.
    Если ИИ-слой недоступен (нет токена, лимит, ошибка) — остаётся проверенный
    шаблонный разбор, а не пустота.
    """
    if review is not None:
        try:
            return review.full_review(trade, uid=uid)
        except Exception as e:
            core.log("ERR review:", e)
    return sim_review(p, cur, pnl)
