"""
Контент-план ВК для «Дом старейшин».

8 постов в сутки (утверждено пользователем 16.12.2026). ВК разрешает сообществам
до 100 публикаций в сутки, но мы держим 8 — это осмысленно, а не поток.

Четыре типа постов, чередуются в течение дня:
  post   — готовый пост из posts.json (разборы, термины, инструменты);
  news   — новостная лента из Google News RSS + график по тикеру новости;
  market — карточка по активу из tracker.json: цена, 24ч, уровни + график;
  brief  — короткая заметка: что изменилось за сутки по отслеживаемым именам.

Правила Mira: только собственный ресурс, раскрытие ИИ, без обещаний доходности.
"""
import os, json, datetime, time, random
import core
try:
    import newsfeed
except Exception:
    newsfeed = None
try:
    import chartgen
except Exception:
    chartgen = None

BASE = os.path.dirname(os.path.abspath(__file__))
POSTS = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
TRACKER = json.load(open(os.path.join(BASE, "tracker.json"), encoding="utf-8"))
LEGAL = json.load(open(os.path.join(BASE, "legal.json"), encoding="utf-8"))
POSTS_BY_ID = {p["id"]: p for p in POSTS}

# слоты публикации в сутки (МСК). 8 постов.
SLOTS = ["09:00", "10:45", "12:15", "13:45", "15:30", "17:15", "19:00", "20:45"]
# порядок типов контента по слотам
PATTERN = ["post", "news", "market", "news", "market", "brief", "news", "market"]


def _msk_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Europe/Moscow"))
    except Exception:
        return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=3)))


def _footer():
    return ("\n\n" + LEGAL.get("disclaimer_short", "") + "\n" + LEGAL.get("ai_disclosure", ""))


def _tracked_symbols():
    out = []
    for t in TRACKER.get("tracked", []):
        s = t.get("symbol")
        if s:
            out.append(t)
    return out


def _fmt_price(p):
    """Цена с разумным числом знаков: >100 — 2, >1 — 4, <1 — 6."""
    if p is None:
        return "?"
    if abs(p) >= 100:
        return "%.2f" % p
    if abs(p) >= 1:
        return "%.4f" % p
    return "%.6f" % p


def _market_levels(sym):
    """Уровни из трекера: поддержка/сопротивление -> линии на графике."""
    for t in _tracked_symbols():
        if t.get("symbol") == sym:
            lv = t.get("levels") or {}
            return lv
    return {}


def build_market_post(sym, title=None):
    """Карточка по активу: цена, 24ч, уровни из трекера."""
    if not chartgen:
        return None, None
    try:
        q = chartgen.quote(sym)
    except Exception:
        q = None
    if not q:
        return None, None
    price = q["price"]
    chg = q["chg_pct"]
    sign = "+" if chg >= 0 else "\u2212"
    lines = ["<b>%s%s</b>" % (sym.upper(), (" \u2014 " + title) if title else "")]
    lines.append("Цена: $%s \u00b7 за сутки: %s%.2f%%" % (_fmt_price(price), sign, abs(chg)))
    lv = _market_levels(sym)
    rows = []
    for key, label in (("support", "поддержка"), ("support2", "поддержка 2"),
                       ("support3", "поддержка 3"), ("resistance", "сопротивление"),
                       ("resistance2", "сопротивление 2"), ("resistance3", "сопротивление 3"),
                       ("short_trigger", "шорт-триггер"), ("bull_trigger", "лонг-триггер")):
        v = lv.get(key)
        if isinstance(v, (int, float)):
            rows.append("%s: $%s" % (label, _fmt_price(v)))
    if rows:
        lines.append("Уровни: " + " \u00b7 ".join(rows[:5]))
    entry, stop, take = lv.get("entry"), lv.get("stop"), lv.get("take")
    if entry and stop:
        lines.append("Вход $%s \u00b7 стоп $%s \u00b7 цель $%s" % (
            _fmt_price(entry), _fmt_price(stop),
            _fmt_price(take) if take else "\u2014"))
    lines.append("")
    lines.append("Учебный разбор. Никто не может предсказать, куда пойдёт цена дальше.")
    text = "\n".join(lines) + _footer()
    chart = None
    try:
        chart = chartgen.review_chart(sym, entry=entry, stop=stop, target=take,
                                      out_dir=os.path.join(BASE, "charts"),
                                      name="mkt_%s_%d.png" % (sym.replace("-", "_"), int(time.time())))
    except Exception:
        chart = None
    return text, chart


def build_brief_post():
    """Короткая сводка: что изменилось за сутки по отслеживаемым именам."""
    if not chartgen:
        return None, None
    lines = ["<b>Сводка за сутки</b>", ""]
    any_row = False
    for t in _tracked_symbols():
        sym = t.get("symbol")
        try:
            q = chartgen.quote(sym)
        except Exception:
            q = None
        if not q:
            continue
        chg = q["chg_pct"]
        sign = "+" if chg >= 0 else "\u2212"
        lines.append("<b>%s</b> \u2014 $%s (%s%.2f%% за сутки)" % (
            sym, _fmt_price(q["price"]), sign, abs(chg)))
        any_row = True
    if not any_row:
        return None, None
    lines.append("")
    lines.append("Направление по каждому имени \u2014 в трекере проекта.")
    text = "\n".join(lines) + _footer()
    return text, None


def build_news_post(hours=12, max_items=5):
    if not newsfeed:
        return None, None
    try:
        return newsfeed.build_feed_post(hours=hours, max_items=max_items, lang="ru",
                                        footer=LEGAL.get("disclaimer_short", ""),
                                        out_dir=os.path.join(BASE, "charts"))
    except Exception:
        return None, None


def next_post_id(published_ids):
    """Следующий неопубликованный пост из posts.json."""
    done = set(published_ids or [])
    for p in sorted(POSTS, key=lambda x: x["id"]):
        if p["id"] not in done:
            return p["id"]
    return None


def build_day_plan(date_iso, published_ids=None):
    """План постов на день: список слотов с типом контента."""
    pub = set(published_ids or [])
    slots = []
    next_id = next_post_id(pub)
    for i, t in enumerate(SLOTS):
        kind = PATTERN[i % len(PATTERN)]
        slot = {"time": SLOTS[i], "kind": kind}
        if kind == "post":
            if next_id is None:
                kind = "news"
                slot["kind"] = "news"
            else:
                slot["post_id"] = next_id
                next_id = next_post_id(pub | {next_id})
        slots.append(slot)
    return slots


def render_slot(slot):
    """Готовит (текст, фото) для слота. Возвращает (None, None), если не вышло."""
    kind = slot.get("kind")
    if kind == "post":
        p = POSTS_BY_ID.get(slot.get("post_id"))
        if not p:
            return None, None
        text = p["text"]
        photo = None
        cover = slot.get("cover") or p.get("cover")
        return text, cover
    if kind == "news":
        return build_news_post()
    if kind == "market":
        syms = [t.get("symbol") for t in _tracked_symbols() if t.get("symbol")]
        # ротация: карточка актива меняется от слота к слоту, а не всегда одна и та же
        try:
            hh, mm = [int(x) for x in str(slot.get("time", "09:00")).split(":")]
            k = (hh * 60 + mm) // 90 % max(1, len(syms))
        except Exception:
            k = 0
        order = syms[k:] + syms[:k]
        for s in order:
            txt, ch = build_market_post(s)
            if txt:
                return txt, ch
        return build_news_post(hours=12, max_items=4)
    if kind == "brief":
        return build_brief_post()
    return None, None
