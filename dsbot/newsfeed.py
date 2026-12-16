"""
Новостная лента проекта «Дом старейшин» для ВК.

Источник: Google News RSS (публичные заголовки, без выгрузки данных).
Отбор: только свежие материалы (последние N часов) по отслеживаемым тикерам.
Текст поста собирается кодом, без выдуманных фактов: заголовок новости,
источник, ссылка, и — рядом — график по тикеру (chartgen).

Правила Mira: только собственный ресурс, никаких рассылок по чужим чатам.
"""
import os, re, json, time, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET

BASE = os.path.dirname(os.path.abspath(__file__))
try:
    import chartgen
except Exception:
    chartgen = None

# тикеры проекта: ключ запроса -> тикер для графика
TRACKED = [
    ("Bitcoin", "BTC"), ("криптовалюта биткоин", "BTC"), ("эфириум ETH", "ETH"),
    ("Solana", "SOL"), ("золото цена", "XAU"), ("NVIDIA акции", "NVDA"),
    ("S&P 500 рынок", "SPY"), ("Nasdaq 100", "US100"), ("TON блокчейн", "TON"),
    ("Zcash ZEC", "ZEC"), ("Dogecoin", "DOGE"), ("XRP Ripple", "XRP"),
]

RSS = ("https://news.google.com/rss/search?q=%s&hl=%s&gl=%s&ceid=%s")


def _get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def _clean(s):
    if not s:
        return ""
    s = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", s, flags=re.S)
    s = re.sub(r"<[^>]+>", "", s)
    s = (s.replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
          .replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " "))
    return re.sub(r"\s+", " ", s).strip()


def fetch_news(hours=12, max_items=8, lang="ru"):
    """Свежие заголовки по отслеживаемым тикерам. Возвращает список dict."""
    hl, gl, ceid = ("ru", "RU", "RU:ru") if lang == "ru" else ("en-US", "US", "US:en")
    cutoff = time.time() - hours * 3600
    seen, out = set(), []
    for query, sym in TRACKED:
        try:
            raw = _get(RSS % (urllib.parse.quote(query), hl, gl, ceid))
            root = ET.fromstring(raw)
        except Exception:
            continue
        for item in root.iter("item"):
            title = _clean(item.findtext("title"))
            link = _clean(item.findtext("link"))
            pub = item.findtext("pubDate") or ""
            src = _clean(item.findtext("source"))
            ts = 0
            try:
                ts = datetime.datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %z").timestamp()
            except Exception:
                try:
                    ts = datetime.datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").timestamp()
                except Exception:
                    ts = 0
            if ts and ts < cutoff:
                continue
            key = title.lower()[:60]
            if not title or key in seen:
                continue
            seen.add(key)
            out.append({"title": title, "link": link, "source": src or "Google News",
                        "ts": ts, "sym": sym})
            if len(out) >= max_items * 2:
                break
        if len(out) >= max_items * 2:
            break
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out[:max_items]


def feed_post_text(items, title="Новостная лента", footer=None, max_chars=4000):
    """Текст поста ВК/Telegram из свежих новостей. Только то, что реально есть в RSS."""
    if not items:
        return None
    lines = ["<b>%s</b>" % title, ""]
    for i, it in enumerate(items, 1):
        head = it["title"]
        if len(head) > 150:
            head = head[:147] + "…"
        lines.append("%d. <b>%s</b>" % (i, head))
        meta = it["source"]
        if it["ts"]:
            meta += " · " + datetime.datetime.fromtimestamp(it["ts"]).strftime("%d.%m %H:%M")
        lines.append("   %s" % meta)
        lines.append("   %s" % it["link"])
        lines.append("")
    body = "\n".join(lines)
    if footer:
        body += "\n" + footer
    if len(body) > max_chars:
        body = body[:max_chars].rsplit("\n", 1)[0]
    return body


def market_card(sym, name=None, chart_path=None, extra=None):
    """Карточка по активу: цена, изменение за 24ч, уровни — плюс путь к графику."""
    q = None
    if chartgen:
        try:
            q = chartgen.quote(sym)
        except Exception:
            q = None
    if not q:
        return None
    price = q["price"]
    chg = q["chg_pct"]
    sign = "+" if chg >= 0 else "−"
    out = ["<b>%s%s</b>" % (sym.upper(), (" — " + name) if name else ""),
           "Цена: $%s · за сутки: %s%.2f%%" % (("%.4f" % price).rstrip("0").rstrip("."), sign, abs(chg))]
    if extra:
        out.append(extra)
    if chart_path:
        out.append("График — на картинке ниже.")
    return "\n".join(out)


def build_feed_post(hours=12, max_items=6, lang="ru", with_chart=True, footer=None,
                    out_dir=None):
    """Полный пост: текст + путь к графику (если удалось построить)."""
    items = fetch_news(hours=hours, max_items=max_items, lang=lang)
    if not items:
        return None, None
    title = "Новостная лента" if lang == "ru" else "News feed"
    text = feed_post_text(items, title=title, footer=footer)
    chart = None
    if with_chart and chartgen:
        sym = items[0]["sym"]
        od = out_dir or os.path.join(BASE, "charts")
        try:
            chart = chartgen.review_chart(sym, out_dir=od,
                                         name="feed_%s_%d.png" % (sym, int(time.time())))
        except Exception:
            chart = None
    return text, chart
