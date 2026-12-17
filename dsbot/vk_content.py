"""
Контент-поток для сообщества ВК «Дом старейшин».

Источники постов (в порядке ротации):
  1) pool   — готовые посты из posts.json (рубрики, разборы понятий);
  2) news   — новостная лента по отслеживаемым тикерам (newsfeed.py) + график;
  3) levels — разбор уровней по трекеру (tracker.json): вход/стоп/цель по риск-рамке + график.

Все цифры считает код. Модель в этот поток не входит: пост не должен зависеть
от доступности ИИ-сервиса.
"""
import os, json, time, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
try:
    import chartgen
except Exception:
    chartgen = None
try:
    import newsfeed
except Exception:
    newsfeed = None

CHART_DIR = os.path.join(BASE, "charts")
REF_URL = "https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"
SITE = {}
try:
    SITE = json.load(open(os.path.join(BASE, "site.json"), encoding="utf-8"))
except Exception:
    pass


def _fmt_price(p):
    if p is None:
        return "?"
    if abs(p) >= 100:
        return "%.2f" % p
    if abs(p) >= 1:
        return "%.4f" % p
    return "%.6f" % p


def _fmt_pct(x):
    if x is None:
        return "?"
    return "%+.2f%%" % x


def _load_tracker():
    try:
        return json.load(open(os.path.join(BASE, "tracker.json"), encoding="utf-8"))
    except Exception:
        return {}


def _risk_levels(sym, price, lev=3.0, risk_budget=0.05, target_move=0.03):
    """Уровни по риск-рамке: стоп = риск/плечо, цель = заданное движение."""
    if not price:
        return None
    stop_move = risk_budget / lev
    return {
        "entry": price,
        "stop": price * (1 - stop_move),
        "target": price * (1 - target_move),
        "stop_move_pct": stop_move * 100,
        "lev": lev,
        "risk_budget_pct": risk_budget * 100,
        "target_move_pct": target_move * 100,
    }


def levels_post(name="Уровни по риск-рамке", sym=None, lev=3.0):
    """Пост с уровнями по отслеживаемому активу + график с этими уровнями."""
    tr = _load_tracker()
    tracked = tr.get("tracked") or []
    pick = None
    if sym:
        pick = next((t for t in tracked if t.get("symbol") == sym.upper()), None)
    if not pick:
        for t in tracked:
            s = (t.get("symbol") or "").upper()
            if chartgen:
                try:
                    if chartgen.fetch_candles(s, hours=30):
                        pick = t
                        break
                except Exception:
                    continue
    if not pick:
        return None, None
    s = pick["symbol"].upper()
    try:
        cs = chartgen.fetch_candles(s, hours=120) if chartgen else []
    except Exception:
        cs = []
    if not cs:
        return None, None
    price = cs[-1][4]
    lv = _risk_levels(s, price, lev=lev)
    ch24 = None
    if len(cs) >= 25:
        o24 = cs[-25][1]
        ch24 = (price - o24) / o24 * 100
    win = [c for c in cs if c[0] >= cs[-1][0] - 6 * 3600]
    hi6 = max(c[2] for c in win)
    dd = (hi6 - price) / hi6 * 100

    lines = []
    lines.append("<b>%s — %s</b>" % (s, pick.get("role", "отслеживаемый актив")))
    lines.append("")
    ch = ""
    if ch24 is not None:
        ch = " · за сутки %s" % _fmt_pct(ch24)
    lines.append("Цена: $%s%s" % (_fmt_price(price), ch))
    lines.append("Откат от максимума за 6 часов: %.2f%%" % dd)
    lines.append("")
    lines.append("<b>Уровни по риск-рамке (плечо %.0fx, риск ≤%.0f%% депозита)</b>" % (lv["lev"], lv["risk_budget_pct"]))
    lines.append("• Вход: $%s" % _fmt_price(lv["entry"]))
    lines.append("• Стоп: $%s (%.2f%% от входа)" % (_fmt_price(lv["stop"]), lv["stop_move_pct"]))
    lines.append("• Цель: $%s (%.0f%% ниже входа)" % (_fmt_price(lv["target"]), lv["target_move_pct"]))
    lines.append("")
    lines.append("Логика простая: риск на сделку — %.0f%% депозита, делится на плечо. При %.0fx это %.2f%% движения цены до стопа." % (lv["risk_budget_pct"], lv["lev"], lv["stop_move_pct"]))
    lines.append("")
    watch = pick.get("watch") or []
    if watch:
        lines.append("Что смотреть: %s." % "; ".join([str(w) for w in watch[:4]]))
    L = pick.get("levels") or {}
    extra = []
    if L.get("support"):
        extra.append("опора $%s" % _fmt_price(L["support"]))
    if L.get("resistance"):
        extra.append("сопротивление $%s" % _fmt_price(L["resistance"]))
    if extra:
        lines.append("")
        lines.append("Из трекера: " + ", ".join(extra) + ".")
    lines.append("")
    lines.append("График с уровнями — на картинке. Зелёная линия — вход, красная пунктирная — стоп, золотая пунктирная — цель.")
    lines.append("")
    lines.append("Не является индивидуальной инвестиционной рекомендацией. Канал ведёт Ева — ИИ-ассистент проекта.")
    lines.append("")
    lines.append("<b>Торгуйте в Walt вместе с ИИ-ассистентом</b>")
    lines.append("Подключите ассистента: главный экран Walt → «Connect AI agent» → выберите Mira.")
    try:
        import waltref as wref
        lines.append(wref.WALT_REF_DISCLOSURE)
        lines.append(wref.line())
    except Exception:
        pass
    text = "\n".join(lines)

    chart = None
    if chartgen:
        try:
            chart = chartgen.review_chart(s, entry=lv["entry"], stop=lv["stop"], target=lv["target"],
                                         out_dir=CHART_DIR, name="lv_%s_%d.png" % (s, int(time.time())))
        except Exception:
            chart = None
    return text, chart


def news_post(hours=12, max_items=6):
    """Новостная лента по отслеживаемым тикерам + график первой новости."""
    if not newsfeed:
        return None, None
    items = newsfeed.fetch_news(hours=hours, max_items=max_items, lang="ru")
    if not items:
        return None, None
    lines = []
    lines.append("<b>Новостная лента</b>")
    lines.append("")
    for i, it in enumerate(items, 1):
        t = it["title"]
        if len(t) > 140:
            t = t[:137] + "…"
        lines.append("%d. <b>%s</b>" % (i, t))
        meta = it["source"]
        if it["ts"]:
            meta += " · " + datetime.datetime.fromtimestamp(it["ts"]).strftime("%d.%m %H:%M")
        lines.append("   %s" % meta)
        lines.append("   %s" % it["link"])
        lines.append("")
    lines.append("Заголовки — из публичной ленты Google News, без выгрузки данных. График по активу первой новости — на картинке.")
    lines.append("")
    lines.append("Не является индивидуальной инвестиционной рекомендацией. Канал ведёт Ева — ИИ-ассистент проекта.")
    lines.append("")
    lines.append("<b>Торгуйте в Walt вместе с ИИ-ассистентом</b>")
    lines.append("Подключите ассистента: главный экран Walt → «Connect AI agent» → выберите Mira.")
    try:
        import waltref as wref
        lines.append(wref.WALT_REF_DISCLOSURE)
        lines.append(wref.line())
    except Exception:
        pass
    text = "\n".join(lines)
    chart = None
    if chartgen:
        try:
            sym = items[0]["sym"]
            chart = chartgen.review_chart(sym, out_dir=CHART_DIR,
                                         name="news_%s_%d.png" % (sym, int(time.time())))
        except Exception:
            chart = None
    return text, chart


def pool_post(post):
    """Готовый пост из posts.json: текст + обложка рубрики."""
    cover = post.get("cover")
    path = None
    if cover:
        for ext in (".png", ".jpeg", ".jpg"):
            p = os.path.join(BASE, "covers", cover + ext)
            if os.path.exists(p):
                path = p
                break
    text = post.get("text") or ""
    if SITE.get("channel"):
        text += "\n\n%s" % SITE["channel"]
    if REF_URL not in text:
        try:
            import waltref as wref
            text += "\n\n<b>Торгуйте в Walt вместе с ИИ-ассистентом</b>\n" + wref.WALT_REF_DISCLOSURE + "\n" + wref.line()
        except Exception:
            pass
    return text, path


def make(kind, pool_post_obj=None):
    """Собрать пост по типу: pool | news | levels. Возвращает (text, photo)."""
    try:
        if kind == "news":
            return news_post()
        if kind == "levels":
            return levels_post()
        if kind == "pool" and pool_post_obj:
            return pool_post(pool_post_obj)
    except Exception:
        return None, None
    return None, None
