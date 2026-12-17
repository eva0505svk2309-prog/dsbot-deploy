"""
Событийный мониторинг рынков Walt (слой 2 поверх трекера).

Что ловим:
  * листинги и делистинги на крупных биржах (OKX, Binance) — по всем 146 рынкам Walt;
  * новости по каждому рынку Walt (Google News RSS, ru/en);
  * арбитражный разрыв "контракт Walt vs спот" — сигнал на、薄 рынках;
  * резкие объёмные всплески на тонких рынках.

Источники только публичные RSS/JSON. Без выгрузки персональных данных,
без рассылок по чужим чатам — только чтение и запись в свой журнал.

Формат события:
  {kind, ts, sym, title, link, source, strength}
kind: listing | delisting | news | gap | volume_spike | pause
"""
import os, re, json, time, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- все рынки Walt
# sym -> (запрос новостей, спот-символ на бирже или None)
WALT_UNIVERSE = {
    # --- крипта
    "BTC": ("Bitcoin BTC", "BTCUSDT"), "ETH": ("Ethereum ETH", "ETHUSDT"),
    "SOL": ("Solana SOL", "SOLUSDT"), "XRP": ("XRP Ripple", "XRPUSDT"),
    "DOGE": ("Dogecoin DOGE", "DOGEUSDT"), "TRUMP": ("TRUMP meme token", "TRUMPUSDT"),
    "ZEC": ("Zcash ZEC", "ZECUSDT"), "WLD": ("Worldcoin WLD", "WLDUSDT"),
    "LINK": ("Chainlink LINK", "LINKUSDT"), "SUI": ("Sui SUI", "SUIUSDT"),
    "PENGU": ("Pudgy Penguins PENGU", "PENGUUSDT"), "FIL": ("Filecoin FIL", "FILUSDT"),
    "ARB": ("Arbitrum ARB", "ARBUSDT"), "NEAR": ("NEAR Protocol", "NEARUSDT"),
    "HYPE": ("Hyperliquid HYPE", "HYPEUSDT"), "AVAX": ("Avalanche AVAX", "AVAXUSDT"),
    "ADA": ("Cardano ADA", "ADAUSDT"), "BNB": ("BNB", "BNBUSDT"),
    "TON": ("Toncoin TON", "TONUSDT"), "GRAM": ("Toncoin TON", "TONUSDT"),
    "1000NOT": ("Notcoin NOT", "NOTUSDT"), "1000BONK": ("Bonk BONK", "1000BONKUSDT"),
    "1000PEPE": ("Pepe PEPE", "1000PEPEUSDT"), "FARTCOIN": ("Fartcoin FARTCOIN", "FARTCOINUSDT"),
    "USELESS": ("Useless coin USELESS", "USELESSUSDT"), "TAO": ("Bittensor TAO", "TAOUSDT"),
    "CRV": ("Curve CRV", "CRVUSDT"), "INJ": ("Injective INJ", "INJUSDT"),
    "SEI": ("Sei SEI", "SEIUSDT"), "AAVE": ("Aave AAVE", "AAVEUSDT"),
    "UNI": ("Uniswap UNI", "UNIUSDT"), "LDO": ("Lido DAO LDO", "LDOUSDT"),
    "OP": ("Optimism OP", "OPUSDT"), "APT": ("Aptos APT", "APTUSDT"),
    "ALGO": ("Algorand ALGO", "ALGOUSDT"), "XLM": ("Stellar XLM", "XLMUSDT"),
    "HBAR": ("Hedera HBAR", "HBARUSDT"), "DOT": ("Polkadot DOT", "DOTUSDT"),
    "TRX": ("TRON TRX", "TRXUSDT"), "JUP": ("Jupiter JUP", "JUPUSDT"),
    "ONDO": ("Ondo ONDO", "ONDOUSDT"), "VIRTUAL": ("Virtuals VIRTUAL", "VIRTUALUSDT"),
    "ENA": ("Ethena ENA", "ENAUSDT"), "LIT": ("Lighter LIT", "LITUSDT"),
    "XMR": ("Monero XMR", "XMRUSDT"), "BCH": ("Bitcoin Cash BCH", "BCHUSDT"),
    "ZRO": ("LayerZero ZRO", "ZROUSDT"), "PUMP": ("Pump.fun PUMP", "PUMPUSDT"),
    "MEGA": ("MEGA crypto", None), "FOLKS": ("Folks Finance", None),
    "PURRDAT": ("Purr DAT", None), "EVAA": ("EVAA", None), "NIGHT": ("Midnight NIGHT", None),
    "PRL": ("Parallel PRL", None), "WIF": ("dogwifhat WIF", "WIFUSDT"),
    "BE": ("Bean BE", "BEUSDT"), "CHIP": ("CHIP token", None),
    "RIVER": ("River RIVER", None), "ASTER": ("Aster ASTER", "ASTERUSDT"),
    "MON": ("Monad MON", "MONUSDT"), "MOG": ("Mog Coin", None),
    "PIPP": ("Pip", None), "TRUMP": ("TRUMP meme token", "TRUMPUSDT"),
    "XPL": ("XPL", None), "SOXS": ("SOXS semiconductor ETF", None),
    "SOXL": ("SOXL semiconductor ETF", None), "TQQQ": ("TQQQ Nasdaq ETF", None),
    "PAXG": ("PAX Gold PAXG", "PAXGUSDT"),
    # --- металлы, нефть, газ
    "XAU": ("золото цена", None), "XAG": ("серебро цена", None),
    "XPT": ("платина цена", None), "XPD": ("палладий цена", None),
    "BRENTOIL": ("Brent нефть цена", None), "WTI": ("WTI нефть цена", None),
    "NATGAS": ("природный газ цена", None),
    # --- индексы и облигации
    "SPY": ("S&P 500 индекс", None), "US100": ("Nasdaq 100 индекс", None),
    "US10Y": ("доходность 10 лет США", None),
    # --- акции США
    "NVDA": ("NVIDIA NVDA акции", None), "AMD": ("AMD акции", None),
    "INTC": ("Intel INTC", None), "MU": ("Micron MU акции", None),
    "MRVL": ("Marvell MRVL", None), "AVGO": ("Broadcom AVGO", None),
    "TSM": ("TSMC TSM", None), "SMIC": ("SMIC акции", None),
    "AAPL": ("Apple AAPL", None), "TSLA": ("Tesla TSLA", None),
    "GOOGL": ("Alphabet GOOGL", None), "AMZN": ("Amazon AMZN", None),
    "META": ("Meta META", None), "MSFT": ("Microsoft MSFT", None),
    "NFLX": ("Netflix NFLX", None), "PLTR": ("Palantir PLTR", None),
    "COIN": ("Coinbase COIN", None), "HOOD": ("Robinhood HOOD", None),
    "MSTR": ("Strategy MSTR", None), "ORCL": ("Oracle ORCL", None),
    "IBM": ("IBM акции", None), "NOW": ("ServiceNow NOW", None),
    "BABA": ("Alibaba BABA", None), "DELL": ("Dell DELL", None),
    "SNDK": ("SanDisk SNDK", None), "DRAM": ("DRAM память акции", None),
    "H100": ("NVIDIA H100", None), "CRCL": ("Circle CRCL", None),
    "RKLB": ("Rocket Lab RKLB", None), "AAOI": ("AAOI акции", None),
    "GME": ("GameStop GME", None), "MRNA": ("Moderna MRNA", None),
    "BIO": ("Biogen BIO", None), "SPCX": ("SpaceX SPCX", None),
    "OPENAI": ("OpenAI", None), "MINIMAX": ("MiniMax AI", None),
    "VARIATIONAL": ("Variational", None), "ZHIPU": ("Zhipu AI", None),
    "KIOXIA": ("Kioxia KIOXIA", None),
    "SAMSUNGUSD": ("Samsung акции", None), "HYUNDAIUSD": ("Hyundai акции", None),
    "XIAOMI": ("Xiaomi акции", None), "TENCENT": ("Tencent акции", None),
    # --- валюты
    "EURUSD": ("EUR USD курс", None), "GBPUSD": ("GBP USD курс", None),
    "USDJPY": ("USD JPY курс", None), "USDKRW": ("USD KRW курс", None),
    "USDCHF": ("USD CHF курс", None), "USDCAD": ("USD CAD курс", None),
}

# тикеры, где контракт Walt = N единиц спота -> множитель для сверки с спотом
MULTIPLIER = {"1000NOT": 1000, "1000BONK": 1000, "1000PEPE": 1000}

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36",
      "Accept": "*/*", "Accept-Language": "ru,en;q=0.8"}

RSS = "https://news.google.com/rss/search?q=%s&hl=%s&gl=%s&ceid=%s"


def _get(url, timeout=20, params=None, headers=None):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _json(url, timeout=20, params=None, headers=None):
    try:
        return json.loads(_get(url, timeout, params, headers))
    except Exception:
        return None


def msk(ts=None):
    tz = datetime.timezone(datetime.timedelta(hours=3))
    return datetime.datetime.fromtimestamp(ts, tz) if ts else datetime.datetime.now(tz)


def _msk(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone(datetime.timedelta(hours=3)))


# ------------------------------------------------------- 1. OKX: листинги/делистинги
OKX_ANN = "https://www.okx.com/api/v5/support/announcements"
OKX_INSTR = "https://www.okx.com/api/v5/public/instruments"

# заголовки, по которым понимаем тип события
RE_LISTING = re.compile(r"(will (list|support|launch|introduce)|lists?|listings?|add(?:s|ing)? (?:the )?"
                         r"(?:trading of )?[A-Z]{2,12}(?:[/-][A-Z]{2,12})?\b|"
                         r"newly (?:listed|supported)|(?:opens?|launches?) trading)", re.I)
RE_DELIST = re.compile(r"(delist|will (?:be )?(?:remove|delist)|suspend(?:s|ed)? trading|"
                        r"removes? .{0,30}trading|cease(?:s|d)? trading)", re.I)
RE_PAUSE = re.compile(r"(suspends? (?:deposits?|withdrawals?)|deposit.{0,20}pause|"
                       r"maintenance|network upgrade)", re.I)


def fetch_okx_announcements(hours=36):
    """Листинги OKX.

    Прежний эндпоинт /api/v5/support/announcements отдаёт 404 (HTML), поэтому
    берём официальный публичный список инструментов: у новых пар есть listTime.
    Фильтр по времени отсекает всё, что старше окна.
    """
    out = []
    try:
        data = _json(OKX_INSTR, timeout=25, params={"instType": "SPOT"})
    except Exception:
        return out
    if not data:
        return out
    cutoff = time.time() - hours * 3600
    for x in data.get("data", []) or []:
        try:
            t = int(x.get("listTime") or 0) / 1000
        except Exception:
            continue
        if not t or t < cutoff:
            continue
        inst = (x.get("instId") or "").upper()
        if not inst:
            continue
        base = (x.get("baseCcy") or inst.split("-")[0]).upper()
        quote = (x.get("quoteCcy") or "").upper()
        state = (x.get("state") or "").lower()
        if quote not in ("USDT", "USDC", "USD"):
            continue
        kind = "listing"
        if state in ("preopen", "pre-open"):
            kind = "listing"
        out.append({"kind": kind,
                    "title": "OKX: листинг %s (%s)" % (inst, base),
                    "ts": t, "sym": base,
                    "link": "https://www.okx.com/trade-spot/%s-%s" % (base.lower(), quote.lower()),
                    "source": "OKX"})
    return out


# ------------------------------------------------- 2. Binance: анонсы листингов
BN_ANN = ("https://www.binance.com/bapi/composite/v1/public/cms/article/list/query")


def fetch_binance_announcements(hours=36):
    out = []
    d = _json(BN_ANN, timeout=20, params={"type": "1", "pageNo": "1", "pageSize": "50"})
    if not d:
        return out
    cutoff = time.time() - hours * 3600
    for a in (d.get("data") or {}).get("catalogs", []) or []:
        for art in a.get("articles", []) or []:
            t = art.get("releaseDate") or 0
            try:
                t = int(t)
            except Exception:
                t = 0
            if not t:
                continue
            # releaseDate приходит в миллисекундах — приводим к секундам один раз
            if t > 10 ** 11:
                t = t / 1000.0
            if t < cutoff:
                continue
            title = (art.get("title") or "").strip()
            if not title:
                continue
            kind = None
            if re.search(r"delist|will (?:be )?remove", title, re.I):
                kind = "delisting"
            elif re.search(r"will list|new listing|listing|launch", title, re.I):
                kind = "listing"
            if kind:
                out.append({"kind": kind, "title": title, "ts": t,
                            "link": art.get("code", "") and
                            "https://www.binance.com/en/support/announcement/" + art["code"],
                            "source": "Binance"})
    return out


# --------------------------------- 3. новости по каждому рынку Walt (RSS)
def _parse_pubdate(pub):
    """Дата RSS в разных форматах: 'GMT' не понимается %z, поэтому через email.utils."""
    pub = (pub or "").strip()
    if not pub:
        return None
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S GMT",
                "%a, %d %b %Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.datetime.strptime(pub, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except Exception:
            continue
    try:
        import email.utils as _eu
        dt = _eu.parsedate_to_datetime(pub)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.timestamp()
    except Exception:
        pass
    return None


def fetch_news(sym, query, hours=12, lang="ru"):
    hl, gl, ceid = ("ru", "RU", "RU:ru") if lang == "ru" else ("en-US", "US", "US:en")
    cutoff = time.time() - hours * 3600
    out = []
    try:
        raw = _get(RSS % (urllib.parse.quote(query), hl, gl, ceid), timeout=18)
        root = ET.fromstring(raw)
    except Exception:
        return out
    for item in root.iter("item"):
        title = item.findtext("title") or ""
        title = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", title, flags=re.S)
        title = re.sub(r"<[^>]+>", "", title).strip()
        link = (item.findtext("link") or "").strip()
        pub = item.findtext("pubDate") or ""
        src = re.sub(r"<[^>]+>", "", item.findtext("source") or "").strip()
        t = _parse_pubdate(pub)
        if not t:
            continue
        if t < cutoff:
            continue
        out.append({"kind": "news", "title": title, "link": link, "ts": t,
                    "source": src or "Google News", "sym": sym})
    return out


# ----------------------------- 4. арбитражный разрыв контракт Walt vs спот
def spot_price(symbol):
    """Спот-цена по OKX (или Gate). None если нет."""
    for ex, url, params in (
        ("okx", "https://www.okx.com/api/v5/market/ticker",
         {"instId": symbol.replace("USDT", "-USDT")}),
        ("gate", "https://api.gateio.ws/api/v4/spot/tickers",
         {"currency_pair": symbol.replace("USDT", "_USDT")}),
    ):
        try:
            d = _json(url, timeout=12, params=params)
            if ex == "okx" and d and d.get("data"):
                return float(d["data"][0]["last"]), ex
            if ex == "gate" and isinstance(d, list) and d:
                return float(d[0]["last"]), ex
        except Exception:
            continue
    return None, None


def check_basis_gap(walt_price, walt_sym, threshold=0.15):
    """walt_price — цена контракта Walt. Возвращает событие разрыва или None."""
    spot_sym = WALT_UNIVERSE.get(walt_sym, (None, None))[1]
    if not spot_sym:
        return None
    mult = MULTIPLIER.get(walt_sym, 1)
    res = spot_price(spot_sym)
    if not res:
        return None
    spot, ex = res
    fair = spot * mult
    if fair <= 0:
        return None
    gap = (walt_price - fair) / fair
    if abs(gap) < threshold:
        return None
    return {"kind": "gap", "ts": time.time(), "sym": walt_sym,
            "title": ("контракт Walt %s на %.0f%% %s спота ($%.6f против $%.6f)"
                      % (walt_sym, gap * 100,
                         "выше" if gap > 0 else "ниже", walt_price, fair)),
            "source": "спот " + ex, "strength": min(1.0, abs(gap)),
            "spot": spot, "fair": fair, "gap_pct": gap * 100}


# -------------------------------------------------------- 5. сбор событий
LISTING_WORDS = re.compile(r"(листинг|listing|запуск торгов|начало торгов|"
                           r"will list|starts? trading|trading (?:begins|starts))", re.I)


def collect(hours=12, lang="ru", include_news=True, news_syms=None):
    events = []
    events += fetch_okx_announcements(hours=max(hours, 24))
    events += fetch_binance_announcements(hours=max(hours, 24))
    if include_news:
        pairs = [(k, v[0]) for k, v in WALT_UNIVERSE.items() if v[1]]
        if news_syms:
            pairs = [(k, WALT_UNIVERSE[k][0]) for k in news_syms if k in WALT_UNIVERSE]
        for sym, q in pairs:
            events += fetch_news(sym, q, hours=hours, lang=lang)
    events.sort(key=lambda e: e.get("ts", 0), reverse=True)
    return events


def enrich_with_listing(events, hours=48):
    """Помечает события, где в заголовке новости есть признак листинга."""
    for e in events:
        if e.get("kind") == "news" and LISTING_WORDS.search(e.get("title", "")):
            e["kind"] = "listing_hint"
    return events


def format_event(e):
    ts = _msk(e.get("ts") or time.time()).strftime("%d.%m %H:%M")
    kinds = {"listing": "ЛИСТИНГ", "delisting": "ДЕЛИСТИНГ",
             "pause": "ПАУЗА ВВОДА/ВЫВОДА", "listing_hint": "НОВОСТЬ О ЛИСТИНГЕ",
             "news": "НОВОСТЬ", "gap": "РАЗРЫВ ЦЕНЫ", "volume_spike": "ВСПЛЕСК ОБЪЁМА"}
    k = kinds.get(e.get("kind"), "СОБЫТИЕ")
    sym = e.get("sym")
    head = f"{ts} · {k}"
    if sym:
        head += f" · {sym}"
    return f"{head} · {e.get('title','')}"


if __name__ == "__main__":
    import sys
    h = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    evs = collect(hours=h, include_news=True)
    evs = enrich_with_listing(evs)
    print("событий:", len(evs))
    for e in evs[:80]:
        print(format_event(e))
