"""
Графики разборов для ВК и Telegram — без внешних зависимостей.

На Railway стоит только стандартная библиотека Python, поэтому PNG рисуется
вручную: zlib + struct. Это надёжнее, чем тянуть matplotlib в контейнер.

Что умеет:
  * candles(high/low/open/close) с сеткой и осями;
  * горизонтальные уровни (вход / стоп / цель / ликвидация) цветными линиями;
  * подпись легенды отдельным блоком в тексте поста (цифры в подписи графика
    не рисуются — шрифтов нет, но уровни видны по цветам).

Источник котировок: Yahoo Finance chart API (1h). Для крипты — BTC-USD, ETH-USD.
Резервный источник: Coinbase Exchange candles.
"""
import os, json, struct, zlib, time, urllib.request, urllib.parse, datetime

W, H = 1200, 700
BG      = (13, 20, 48)
GRID    = (38, 51, 107)
GOLD    = (212, 175, 55)
UP      = (72, 199, 116)
DOWN    = (235, 85, 85)
TEXT    = (200, 204, 230)

YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1h"

# карта тикеров проекта -> символ Yahoo
SYMBOLS = {
    "BTC": "BTC-USD", "ETH": "ETH-USD", "SOL": "SOL-USD", "XRP": "XRP-USD",
    "DOGE": "DOGE-USD", "ZEC": "ZEC-USD", "TON": "TON-USD", "GRAM": "GRAM-USD",
    "TRUMP": "TRUMP-USD", "WLD": "WLD-USD", "LINK": "LINK-USD", "SUI": "SUI-USD",
    "PENGU": "PENGU-USD", "FIL": "FIL-USD", "ARB": "ARB-USD", "NEAR": "NEAR-USD",
    "ALGO": "ALGO-USD", "AVAX": "AVAX-USD", "ADA": "ADA-USD", "BNB": "BNB-USD",
    "SPY": "SPY", "NVDA": "NVDA", "US100": "^NDX", "XAU": "GC=F", "XAG": "SI=F",
    "AAPL": "AAPL", "TSLA": "TSLA", "META": "META", "AMZN": "AMZN", "GOOGL": "GOOGL",
    "BTC-USD": "BTC-USD", "XMR": "XMR-USD", "OP": "OP-USD", "HBAR": "HBAR-USD",
    "TAO": "TAO-USD", "APT": "APT-USD", "UNI": "UNI-USD", "ATOM": "ATOM-USD",
    "ANT": "ANT", "ANT-USD": "ANT", "EURUSD": "EURUSD=X", "1000NOT": "NOT-USD", "1000PEPE": "PEPE-USD",
}


def _get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def fetch_candles(sym, hours=120, from_ts=None, to_ts=None, interval="1h"):
    """Свечи по тикеру. Если задан from_ts/to_ts (epoch, UTC) — берётся
    точный временной отрезок (например, от открытия до закрытия сделки)."""
    ys = SYMBOLS.get(sym.upper(), sym.upper())
    if from_ts is not None or to_ts is not None:
        p1 = (from_ts - 3600 * 6) if from_ts else None
        p2 = (to_ts + 3600 * 6) if to_ts else None
        url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=%s&period2=%s&interval=%s"
               % (urllib.parse.quote(ys), p1 or 0, p2 or 0, interval))
        try:
            raw = _get(url)
            j = json.loads(raw.decode("utf-8", "replace"))
            res = j["chart"]["result"][0]
            ts = res.get("timestamp") or []
            q = res.get("indicators", {}).get("quote", [{}])[0]
            o, h, l, c = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", [])
            out = []
            for i, t in enumerate(ts):
                try:
                    oo, hh, ll, cc = float(o[i]), float(h[i]), float(l[i]), float(c[i])
                except (TypeError, IndexError, ValueError):
                    continue
                if not (oo and hh and ll and cc):
                    continue
                if from_ts and t < from_ts:
                    continue
                if to_ts and t > to_ts:
                    continue
                out.append([int(t), oo, hh, ll, cc])
            if out:
                return out
        except Exception:
            pass
        return []

    """Часовые свечи по тикеру проекта. Возвращает [[t,o,h,l,c], ...]."""
    ys = SYMBOLS.get(sym.upper(), sym.upper())
    try:
        raw = _get(YAHOO.format(sym=urllib.parse.quote(ys)))
        j = json.loads(raw.decode("utf-8", "replace"))
        res = j["chart"]["result"][0]
        ts = res.get("timestamp") or []
        q = res.get("indicators", {}).get("quote", [{}])[0]
        o, h, l, c = q.get("open", []), q.get("high", []), q.get("low", []), q.get("close", [])
        out = []
        for i, t in enumerate(ts):
            try:
                oo, hh, ll, cc = float(o[i]), float(h[i]), float(l[i]), float(c[i])
            except (TypeError, IndexError, ValueError):
                continue
            if not (oo and hh and ll and cc):
                continue
            out.append([int(t), oo, hh, ll, cc])
        if out:
            return out[-hours:]
    except Exception:
        pass
    # резерв: Coinbase
    try:
        base = {"BTC": "BTC-USD", "ETH": "ETH-USD", "ZEC": "ZEC-USD", "SOL": "SOL-USD",
                "TRUMP": "TRUMP-USD", "WLD": "WLD-USD", "LINK": "LINK-USD",
                "SUI": "SUI-USD", "PENGU": "PENGU-USD", "FIL": "FIL-USD"}.get(sym.upper())
        if base:
            raw = _get("https://api.exchange.coinbase.com/products/%s/candles?granularity=3600" % base)
            arr = json.loads(raw.decode("utf-8", "replace"))
            out = []
            for r in arr:
                out.append([int(r[0]), float(r[3]), float(r[2]), float(r[1]), float(r[4])])
            out.sort(key=lambda x: x[0])
            return out[-hours:]
    except Exception:
        pass
    return []


class Canvas:
    def __init__(self, w=W, h=H, bg=BG):
        self.w, self.h = w, h
        self.px = bytearray()
        row = bytes(bg) * w
        for _ in range(h):
            self.px += row

    def set(self, x, y, rgb):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i] = rgb[0]; self.px[i + 1] = rgb[1]; self.px[i + 2] = rgb[2]

    def rect(self, x0, y0, x1, y1, rgb):
        for y in range(int(min(y0, y1)), int(max(y0, y1)) + 1):
            for x in range(int(min(x0, x1)), int(max(x0, x1)) + 1):
                self.set(x, y, rgb)

    def hline(self, x0, x1, y, rgb, dashed=False):
        step = 0
        for x in range(int(x0), int(x1)):
            if dashed and (x // 12) % 2 == 1:
                continue
            self.set(x, int(y), rgb)

    def vline(self, x, y0, y1, rgb):
        for y in range(int(y0), int(y1)):
            self.set(int(x), y, rgb)

    def png(self):
        raw = bytearray()
        for y in range(self.h):
            raw.append(0)
            raw += self.px[y * self.w * 3:(y + 1) * self.w * 3]
        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
        hdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", hdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def _nice_step(lo, hi):
    span = max(hi - lo, 1e-9)
    raw = span / 5.0
    for s in (1, 2, 2.5, 5, 10):
        if raw <= s:
            return s * (10 ** max(0, len(str(int(raw))) - 1)) if raw >= 1 else s
    return raw


def candles_png(candles, levels=None, out_path=None):
    """levels: [{"price":float,"color":(r,g,b),"label":str}] — горизонтальные линии."""
    if not candles:
        return None
    cv = Canvas()
    L, R, T, B = 70, 30, 30, 40
    pw, ph = W - L - R, H - T - B
    hi = max(c[2] for c in candles)
    lo = min(c[3] for c in candles)
    if levels:
        for lv in levels:
            p = lv.get("price")
            if p:
                hi = max(hi, p); lo = min(lo, p)
    if hi <= lo:
        hi = lo + 1
    pad = (hi - lo) * 0.06
    hi += pad; lo -= pad

    def ypx(p):
        return T + ph - (p - lo) / (hi - lo) * ph

    # сетка
    for i in range(6):
        y = T + ph * i / 5.0
        cv.hline(L, L + pw, y, GRID)
    for i in range(9):
        x = L + pw * i / 8.0
        cv.vline(x, T, T + ph, GRID)
    cv.hline(L, L + pw, T + ph, GRID)

    n = len(candles)
    slot = pw / float(n)
    bw = max(2, int(slot * 0.62))
    for i, c in enumerate(candles):
        t, o, h, l, cl = c[0], c[1], c[2], c[3], c[4]
        x = L + slot * (i + 0.5)
        col = UP if cl >= o else DOWN
        cv.vline(x, ypx(h), ypx(l), col)
        y0, y1 = ypx(max(o, cl)), ypx(min(o, cl))
        if y1 - y0 < 1:
            y1 = y0 + 1
        cv.rect(x - bw / 2.0, y0, x + bw / 2.0, y1, col)

    for lv in (levels or []):
        p = lv.get("price")
        if not p:
            continue
        col = lv.get("color") or GOLD
        y = ypx(p)
        if T - 2 <= y <= T + ph + 2:
            cv.hline(L, L + pw, y, col, dashed=bool(lv.get("dashed")))

    data = cv.png()
    if out_path:
        d = os.path.dirname(out_path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(data)
    return out_path


def review_chart(sym, entry=None, stop=None, target=None, out_dir="charts", name=None,
                 from_ts=None, to_ts=None, hours=120):
    """График по символу с уровнями входа/стопа/цели. Возвращает путь к PNG.

    from_ts/to_ts — точный отрезок сделки (epoch UTC).
    """
    cs = fetch_candles(sym, hours=hours, from_ts=from_ts, to_ts=to_ts)
    if not cs and (from_ts or to_ts):
        cs = fetch_candles(sym, hours=hours)
    if not cs:
        return None
    levels = []
    if entry:
        levels.append({"price": float(entry), "color": UP})
    if stop:
        levels.append({"price": float(stop), "color": DOWN, "dashed": True})
    if target:
        levels.append({"price": float(target), "color": GOLD, "dashed": True})
    fname = name or ("%s_%d.png" % (sym.upper().replace("-", "_"), int(time.time())))
    try:
        os.makedirs(out_dir, exist_ok=True)
    except Exception:
        pass
    path = os.path.join(out_dir, fname)
    return candles_png(cs, levels, path)


def quote(sym):
    """Текущая цена и изменение за 24ч по тикеру проекта."""
    cs = fetch_candles(sym, hours=25)
    if len(cs) < 2:
        return None
    last = cs[-1][4]
    ref = cs[0][1] if len(cs) >= 25 else cs[0][1]
    return {"sym": sym.upper(), "price": last, "chg_pct": (last - ref) / ref * 100.0}


def move_over(sym, from_ts, to_ts):
    """Изменение цены за отрезок: (open, close, pct). None — если данных нет."""
    cs = fetch_candles(sym, from_ts=from_ts, to_ts=to_ts)
    if len(cs) < 2:
        cs = fetch_candles(sym, hours=24)
        if len(cs) < 2:
            return None
    o = cs[0][1]
    c = cs[-1][4]
    return (o, c, (c - o) / o * 100.0 if o else None)
