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
try:
    import links as dslinks
except Exception:
    dslinks = None

BASE = os.path.dirname(os.path.abspath(__file__))
LAST_CLOSED_ID = None

# Данные, которые переживают рестарт, живут на постоянном томе /data
_DATA = "/data"


def _data_path(name):
    """Путь к файлу данных: постоянный том /data, но с откатом на файл в репозитории,
    если на томе его ещё нет (например, после свежего деплоя)."""
    if os.path.isdir(_DATA):
        p = os.path.join(_DATA, name)
        if os.path.exists(p):
            return p
        seed = os.path.join(BASE, name)
        if os.path.exists(seed):
            try:
                import shutil
                shutil.copyfile(seed, p)
            except Exception:
                pass
            return p
    return os.path.join(BASE, name)
POSTS = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
TRACKER = json.load(open(os.path.join(BASE, "tracker.json"), encoding="utf-8"))
LEGAL = json.load(open(os.path.join(BASE, "legal.json"), encoding="utf-8"))
POSTS_BY_ID = {p["id"]: p for p in POSTS}

# слоты публикации в сутки (МСК). 8 постов.
SLOTS = ["09:00", "10:45", "12:15", "13:45", "15:30", "17:15", "19:00", "20:45"]
# порядок типов контента по слотам
PATTERN = ["post", "news", "market", "closed", "post", "news", "market", "brief"]


def _msk_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Europe/Moscow"))
    except Exception:
        return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=3)))


def _footer():
    return ("\n\n" + LEGAL.get("disclaimer_short", "") + "\n" + LEGAL.get("ai_disclosure", ""))


def _walt_footer():
    """Подвал ВК-постов: рефералка Walt + раскрытие партнёрской ссылки."""
    try:
        import waltref as wref
    except Exception:
        return ""
    return ("\n\n<b>Торгуйте в Walt вместе с ИИ-ассистентом</b>\n"
            "Подключите ассистента: главный экран Walt → «Connect AI agent» → выберите Mira.\n"
            + wref.WALT_REF_DISCLOSURE + "\n" + wref.line())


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


def _fmt_money(v):
    """Деньги с двумя знаками после запятой."""
    if v is None:
        return "?"
    return "%.2f" % float(v)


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
    text = "\n".join(lines) + _footer() + _walt_footer()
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
    text = "\n".join(lines) + _footer() + _walt_footer()
    # график к сводке: актив с наибольшим дневным движением
    chart = None
    try:
        best = None
        for t in _tracked_symbols():
            sym = t.get("symbol")
            try:
                q = chartgen.quote(sym)
            except Exception:
                q = None
            if not q:
                continue
            if best is None or abs(q["chg_pct"]) > abs(best[1]["chg_pct"]):
                best = (sym, q)
        if best:
            sym = best[0]
            chart = chartgen.review_chart(sym, out_dir=os.path.join(BASE, "charts"),
                                          name="brief_%s_%d.png" % (sym.replace("-", "_"), int(time.time())))
    except Exception:
        chart = None
    return text, chart


def _closed_merged():
    """Журнал закрытых сделок: объединение файла в репозитории и файла на томе /data.
    Том переживает рестарт, но обновление журнала приезжает коммитом в репозиторий —
    поэтому берём оба и мержим по id."""
    def _read(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except Exception:
            return None
    repo = _read(os.path.join(BASE, "closed_trades.json")) or {}
    disk = _read(_data_path("closed_trades.json")) or {}
    trades = {}
    for t in list(disk.get("trades") or []) + list(repo.get("trades") or []):
        tid = t.get("id")
        if tid:
            trades[tid] = t
    published = set(disk.get("published") or []) | set(repo.get("published") or [])
    return {"trades": sorted(trades.values(), key=lambda x: x.get("closed_at", ""), reverse=True),
            "published": sorted(published),
            "updated": repo.get("updated") or disk.get("updated")}


def build_closed_post():
    """Разбор закрытой сделки: актив, направление, вход, выход, результат + график.
    Источник — журнал разборов проекта (closed_trades.json), который ведёт код."""
    data = _closed_merged()
    trades = data.get("trades") or []
    if not trades:
        return None, None
    done = set(data.get("published") or [])
    tr = None
    for t in sorted(trades, key=lambda x: x.get("closed_at", ""), reverse=True):
        if t.get("id") not in done:
            tr = t
            break
    if tr is None:
        return None, None
    global LAST_CLOSED_ID
    LAST_CLOSED_ID = tr.get("id")
    sym = (tr.get("symbol") or "").upper()
    side = "лонг" if tr.get("side") == "long" else "шорт"
    res = tr.get("result_usd")
    lines = ["<b>Разбор закрытой сделки \u2014 %s %s</b>" % (sym, side), ""]
    lines.append("Вход: $%s \u00b7 выход: $%s" % (_fmt_price(tr.get("entry")), _fmt_price(tr.get("exit"))))
    lines.append("Плечо: %sx \u00b7 результат: %s$%s" % (tr.get("leverage"), "+" if (res or 0) >= 0 else "\u2212", _fmt_money(abs(res) if res is not None else None)))
    if tr.get("reason"):
        lines.append("Причина выхода: %s" % tr["reason"])
    if tr.get("note"):
        lines.append("")
        lines.append(tr["note"])
    lines.append("")
    lines.append("Учебный разбор. Никто не может предсказать, куда пойдёт цена дальше.")
    text = "\n".join(lines) + _footer() + _walt_footer()
    chart = None
    try:
        chart = chartgen.review_chart(sym, entry=tr.get("entry"), stop=tr.get("stop"),
                                      target=tr.get("target"),
                                      out_dir=os.path.join(BASE, "charts"),
                                      name="cl_%s_%d.png" % (sym.replace("-", "_"), int(time.time())))
    except Exception:
        chart = None
    return text, chart


def mark_published(kind, slot=None):
    """Отметить, что разбор сделки опубликован (в репозитории и на томе /data)."""
    if kind != "closed":
        return
    tr_id = LAST_CLOSED_ID or (slot or {}).get("trade_id")
    if not tr_id:
        return
    for path in (os.path.join(BASE, "closed_trades.json"), _data_path("closed_trades.json")):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        pub = set(data.get("published") or [])
        pub.add(tr_id)
        data["published"] = sorted(pub)
        try:
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass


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
    """Следующий неопубликованный пост из posts.json.

    Приоритет: рубрика «Разбор терминов» идёт первой, затем остальные посты.
    """
    done = set(published_ids or [])
    def prio(p):
        return (0 if p.get("rub") == "term" else 1, p["id"])
    for p in sorted(sorted(POSTS, key=lambda x: x["id"]), key=prio):
        if p["id"] not in done:
            return p["id"]
    return None


def build_day_plan(date_iso, published_ids=None, reserved=None):
    """План постов на день: список слотов с типом контента."""
    pub = set(published_ids or [])
    slots = []
    # reserved — id, уже занятые слотами предыдущих дней: один пост не должен
    # попасть в план дважды (иначе термин уходит в каждый день подряд).
    used = set(reserved or [])
    def pick(term_first):
        cands = [p for p in POSTS if p["id"] not in pub and p["id"] not in used]
        if not cands:
            return None
        if term_first:
            cands.sort(key=lambda p: (0 if p.get("rub") == "term" else 1, p["id"]))
        else:
            cands.sort(key=lambda p: (1 if p.get("rub") == "term" else 0, p["id"]))
        pid = cands[0]["id"]
        used.add(pid)
        return pid
    post_no = 0
    for i, t in enumerate(SLOTS):
        kind = PATTERN[i % len(PATTERN)]
        slot = {"time": SLOTS[i], "kind": kind}
        if kind == "post":
            # первый «post»-слот дня — рубрика «Разбор терминов», второй — остальные посты
            pid = pick(term_first=(post_no == 0))
            post_no += 1
            if pid is None:
                slot["kind"] = "news"
            else:
                slot["post_id"] = pid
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
    if kind == "closed":
        return build_closed_post()
    return None, None
