"""
Живой событийный слой: следит за листингами/делистингами, новостями по рынкам Walt
и арбитражными разрывами "контракт Walt vs спот".

Работает отдельным потоком в контейнере бота. Сильные события:
  * пишутся в stdout (Railway logs) — их читает Mira;
  * пишутся в /data/events_watch.jsonl (том) — журнал без дублей;
  * пишутся в state.json -> events, чтобы их видел и бот.

Правила Mira соблюдаются: только публичные RSS/JSON, чтение без выгрузок,
никаких рассылок по чужим чатам. Автопостинг — только свой канал, 1/сутки.
"""
import os, json, time, threading, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
import core

try:
    import events as ev_mod
except Exception:
    ev_mod = None

JOURNAL = os.environ.get("DSBOT_EVENTS_PATH") or "/data/events_watch_en.jsonl"
STATE_KEY = "events"

# Порог силы: что считаем worthy внимания Mira.
STRONG_STRENGTH = 0.55
# Сколько часов новостей смотрим за проход.
HOURS = 12
# Символы трекера — новости по ним смотрим всегда.
TRACKED = ["US100", "ZEC", "XAU", "TRUMP", "ANT", "1000NOT"]

# Типы событий, которые требуют реакции (листинг/разрыв/пауза/сильная новость).
STRONG_KINDS = ("listing", "delisting", "pause", "gap")


def _seen_set():
    s = core.load_state()
    return set(s.get(STATE_KEY, {}).get("seen_ids", []))


def _add_seen(ids):
    s = core.load_state()
    e = s.setdefault(STATE_KEY, {})
    seen = set(e.get("seen_ids", []))
    new = [i for i in ids if i not in seen]
    e["seen_ids"] = list(seen | set(ids))[-400:]
    e["updated"] = core.msk_now().isoformat(timespec="seconds")
    core.save_state(s)
    return new


def _journal(rec):
    try:
        d = os.path.dirname(JOURNAL)
        if d and not os.path.isdir(d):
            return
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _event_id(e):
    title = str(e.get("title", ""))[:90]
    return "%s|%s|%s" % (e.get("kind", ""), e.get("sym", ""), title)


def collect_once():
    """Один проход: собрать события, отфильтровать новые и сильные."""
    if ev_mod is None:
        return []
    try:
        evs = ev_mod.collect(hours=HOURS, include_news=True, news_syms=TRACKED)
    except Exception as ex:
        core.log("EVENTS ERR:", str(ex)[:200])
        return []
    try:
        evs = ev_mod.enrich_with_listing(evs)
    except Exception:
        pass
    seen = _seen_set()
    fresh = []
    for e in evs:
        eid = _event_id(e)
        if eid in seen:
            continue
        seen.add(eid)
        fresh.append(e)
    _add_seen(seen)
    strong = []
    for e in fresh:
        kind = e.get("kind")
        st = e.get("strength")
        is_strong = kind in STRONG_KINDS or (st is not None and st >= STRONG_STRENGTH)
        if is_strong:
            strong.append(e)
    for e in strong:
        rec = {"ts": core.msk_now().isoformat(timespec="seconds"),
               "kind": e.get("kind"), "sym": e.get("sym"),
               "title": e.get("title"), "link": e.get("link"),
               "source": e.get("source"), "strength": e.get("strength")}
        _journal(rec)
        core.log("EVENT:", ev_mod.format_event(e))
    if fresh:
        core.log("EVENTS: свежих", len(fresh), "сильных", len(strong))
    return strong


def loop(interval=900):
    """Фоновый цикл наблюдения."""
    core.log("Наблюдение за рынком запущено. Проверка каждые", interval, "сек")
    while True:
        try:
            collect_once()
        except Exception as ex:
            core.log("EVENTS LOOP ERR:", str(ex)[:200])
        time.sleep(interval)
