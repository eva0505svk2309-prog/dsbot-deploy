"""
Планировщик автопостинга в русский канал.
Правила Mira: только собственный канал, не более 1 поста в сутки.
"""
import os, json, datetime, time, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard

try:
    from zoneinfo import ZoneInfo
    MSK = ZoneInfo("Europe/Moscow")
except Exception:
    MSK = datetime.timezone(datetime.timedelta(hours=3))

def msk_now():
    return datetime.datetime.now(MSK)

CFG = core.CFG
POSTS = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
PLAN = os.environ.get("DSBOT_PLAN_PATH") or os.path.join(BASE, "plan.json")

# Допуск опоздания слота: если публикация опаздывает больше, чем на GRACE минут,
# слот считается пропущенным и пост переносится на следующий день.
GRACE = 45
_last_sync = None

def _seed_plan():
    p = os.path.join(BASE, "plan.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def load_plan():
    """План живёт на томе, но версию держит репозиторий.

    Если том пережил старый план (смена расписания, сдвиг слотов), а в
    репозитории лежит более новая версия — план обновляется, иначе бот
    публикует старую очередь постов.
    """
    seed = _seed_plan()
    try:
        cur = json.load(open(PLAN, encoding="utf-8"))
    except Exception:
        cur = None
    if seed and (not cur or cur.get("_version") != seed.get("_version")):
        try:
            os.makedirs(os.path.dirname(PLAN), exist_ok=True)
            json.dump(seed, open(PLAN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            core.log("PLAN: обновлён из репозитория, версия", seed.get("_version"))
            return seed
        except Exception:
            pass
    if cur:
        return cur
    if seed:
        try:
            os.makedirs(os.path.dirname(PLAN), exist_ok=True)
            json.dump(seed, open(PLAN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return seed
        except Exception:
            return seed
    return {}

def save_plan(p):
    json.dump(p, open(PLAN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def build_plan(days=14):
    """Пн–Пт 09:00, Сб–Вс 11:00 (Europe/Moscow)."""
    plan = {}
    posts = sorted(POSTS, key=lambda p: p["id"])
    idx = 0
    d = msk_now().date()
    while idx < len(posts) and d <= msk_now().date() + datetime.timedelta(days=days):
        plan[d.isoformat()] = {"time": slot_time_for(d), "post_id": posts[idx]["id"]}
        idx += 1
        d += datetime.timedelta(days=1)
    save_plan(plan)
    return plan

def slot_time_for(d):
    """Пн–Пт 09:00, Сб–Вс 11:00 (Europe/Moscow)."""
    wd = d.weekday()
    hh, mm = (9, 0) if wd < 5 else (11, 0)
    return f"{hh:02d}:{mm:02d}"

def rebuild_plan(start_after=None):
    """Пересобрать план из ещё не опубликованных постов.

    Порядок приоритетов: сперва рубрика «Разбор терминов», затем остальные посты.
    Если пост из плана уже опубликован, он заменяется следующим неопубликованным
    в том же приоритете — рубрика не разрывается на другие рубрики.
    """
    s = core.load_state()
    done = set(s.get("published_ids", []))
    plan = load_plan()
    base = start_after or msk_now().date()
    slots = sorted([d for d in plan.keys() if not d.startswith("_") and d > base.isoformat()])

    def prio(pid):
        p = next((x for x in POSTS if x["id"] == pid), None)
        if not p:
            return (2, pid)
        return (0 if p.get("rub") == "term" else 1, pid)

    pending = [p["id"] for p in sorted(POSTS, key=lambda z: z["id"]) if p["id"] not in done]
    pending.sort(key=prio)
    used = set()
    newplan = {}
    for d in slots:
        old = plan.get(d) or {}
        pid = old.get("post_id")
        if pid is not None and pid not in done and pid not in used:
            newplan[d] = {"time": slot_time_for(datetime.date.fromisoformat(d)), "post_id": pid}
            used.add(pid)
        else:
            nxt = next((x for x in pending if x not in used), None)
            if nxt is None:
                continue
            newplan[d] = {"time": slot_time_for(datetime.date.fromisoformat(d)), "post_id": nxt}
            used.add(nxt)
    for k, v in plan.items():
        if k.startswith("_"):
            newplan[k] = v
    save_plan(newplan)
    return newplan

def _sync_channel():
    """Сверяем учёт публикаций с публичной лентой канала (раз в 30 минут)."""
    global _last_sync
    try:
        if _last_sync is not None and (msk_now() - _last_sync) < datetime.timedelta(minutes=30):
            return
    except Exception:
        pass
    try:
        import channelsync
    except Exception as e:
        core.log("CHANNEL SYNC import err:", str(e)[:120]); return
    try:
        channelsync.apply(core)
    except Exception as e:
        core.log("CHANNEL SYNC ERR:", str(e)[:200])
    finally:
        _last_sync = msk_now()


def _chart_for_post(post, spec):
    """График позиции для поста-разбора. None — если данные недоступны."""
    pid = post.get("id")
    sym = spec.get("sym")
    out_dir = os.path.join(BASE, "charts")
    path = os.path.join(out_dir, "post_%s.png" % pid)
    if os.path.exists(path) and os.path.getsize(path) > 1000:
        return path
    try:
        import chartgen
    except Exception as e:
        core.log("CHART import err:", str(e)[:120]); return None
    try:
        r = chartgen.review_chart(sym, entry=spec.get("entry"), stop=spec.get("stop"),
                                  target=spec.get("target"), out_dir=out_dir,
                                  name="post_%s.png" % pid,
                                  from_ts=spec.get("from_ts"), to_ts=spec.get("to_ts"))
        if r and os.path.exists(r):
            core.log("CHART: готов", pid, sym)
            return r
        core.log("CHART: нет данных по", sym)
    except Exception as e:
        core.log("CHART ERR:", str(e)[:200])
    return None


def _macro_text(macro):
    """Текст макро-поста: preview — заранее, reaction — по факту реакции."""
    try:
        import macro_posts
    except Exception as e:
        core.log("MACRO import err:", str(e)[:120]); return None, None
    e = macro_posts.event_by_id(macro.get("event_id"))
    if not e:
        core.log("MACRO: событие не найдено", macro.get("event_id")); return None, None
    phase = macro.get("phase") or "preview"
    if phase == "preview":
        return macro_posts.build_preview(e), None
    d = datetime.date.fromisoformat(e["date"])
    hh, mm = [int(x) for x in e["time_msk"].split(":")]
    MSK3 = datetime.timezone(datetime.timedelta(hours=3))
    t0 = datetime.datetime(d.year, d.month, d.day, hh, mm, tzinfo=MSK3)
    f_ts = int(t0.timestamp())
    t_ts = f_ts + 6 * 3600
    moves = macro_posts.reaction_moves(e, f_ts, t_ts)
    return macro_posts.build_reaction(e, moves), None


def _publish_macro(slot, macro):
    """Публикация поста рубрики «Календарь событий»."""
    # Идентификатор поста — числовой (published_ids хранит числа).
    try:
        import macro_posts
        e = macro_posts.event_by_id(macro.get("event_id"))
    except Exception:
        e = None
    if not e:
        core.log("SKIP: макро-событие не найдено", macro.get("event_id")); return None
    phase = macro.get("phase") or "preview"
    key = e.get("post_reaction_id") if phase == "reaction" else e.get("post_preview_id")
    if key is None:
        core.log("SKIP: у события нет id поста"); return None
    try:
        done = core.load_published_ids()
    except Exception:
        done = []
    if int(key) in done:
        core.log("SKIP: макро-пост", key, "уже опубликован"); return None
    text, _ = _macro_text(macro)
    if not text:
        core.log("SKIP: макро-пост не собран"); return None
    cover = None
    try:
        import cover_map as cm
        c = cm.MAP.get("rub_macro")
        if c and os.path.exists(c):
            cover = c
    except Exception:
        pass
    try:
        res = core.publish_once(int(key), lambda: core.publish(text, photo=cover,
                                                         buttons=[{"text": "🎮 Тренажёр", "url": "https://t.me/dom_stareishin_ai?start=sim"},
                                                                  {"text": "⭐ Поддержать", "url": "https://t.me/dom_stareishin_ai?start=support"}]))
    except Exception as e:
        core.log("MACRO publish err:", str(e)[:200]); return None
    if res.get("skipped"):
        core.log("SKIP: макро-пост", key, "уже опубликован (гонка)"); return None
    r = res.get("result") or {"ok": False}
    if r.get("ok"):
        core.log("OK: опубликован макро-пост", key)
    return r


def run_once(cover_map=None):
    _sync_channel()
    s = core.load_state()
    today = msk_now().date().isoformat()
    posted_today = len([x for x in s.get("sent_posts", []) if x.get("date") == today])
    ok, why = guard.daily_post_guard(CFG["channel_id"], posted_today)
    if not ok:
        core.log("SKIP:", why); return None
    plan = load_plan()
    slot = plan.get(today)
    if not slot:
        core.log("SKIP: на сегодня нет поста в плане"); return None
    now = msk_now()
    hh, mm = [int(x) for x in slot["time"].split(":")]
    due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now < due:
        core.log("SKIP: слот сегодня в", slot["time"], "- ждём"); return None
    late = now - due
    if late > datetime.timedelta(minutes=GRACE):
        # слот пропущен — не публикуем пост задним числом, переносим на следующий день
        newplan = rebuild_plan(msk_now().date())
        core.log("SKIP: слот", slot["time"], "пропущен (опоздание", int(late.total_seconds()//60),
                 "мин) — пост", slot["post_id"], "перенесён на следующий день")
        return None
    # Рубрика «Календарь событий»: пост собирается в момент публикации,
    # текст не лежит в posts.json. Ключ слота — macro.event_id + macro.phase.
    macro = slot.get("macro")
    if macro:
        return _publish_macro(slot, macro)
    p = next((x for x in sorted(POSTS, key=lambda z: z["id"]) if x["id"] == slot.get("post_id")), None)
    if p is None:
        core.log("SKIP: пост не найден"); return None
    if p["id"] in core.load_published_ids():
        core.log("SKIP: пост", p["id"], "уже опубликован"); return None
    photo = None
    # Разборы и ревью получают собственный график позиции (chartgen),
    # остальные посты — обложку рубрики.
    try:
        import chart_specs
        spec = chart_specs.spec_for(p.get("id")) or {}
    except Exception:
        spec = p.get("chart") or {}
    if spec.get("sym"):
        photo = _chart_for_post(p, spec)
    if photo is None and cover_map:
        c = cover_map.get(p.get("cover"))
        if c and os.path.exists(c):
            photo = c
    # Публикация и отметка published_ids/sent_posts — под одной блокировкой:
    # второй процесс не сможет опубликовать тот же пост дважды.
    vpath = core.video_for_post(p["id"])

    def _pub():
        if vpath:
            return core.publish_video(vpath, p["text"], buttons=p.get("buttons"))
        return core.publish(p["text"], photo=photo, buttons=p.get("buttons"))

    res = core.publish_once(p["id"], _pub)
    if res.get("skipped"):
        core.log("SKIP: пост", p["id"], "уже опубликован (гонка)"); return None
    r = res.get("result") or {"ok": False}
    if r.get("ok"):
        core.log("OK: опубликован пост", p["id"])
    return r

def loop(cover_map=None, interval=300):
    core.log("Автопостинг запущен. Проверка каждые", interval, "сек")
    while True:
        try:
            run_once(cover_map)
        except Exception as e:
            core.log("ERR:", e)
        time.sleep(interval)

def plan_is_valid():
    """План рабочий, если в нём есть слот на сегодня или позже.

    Старая проверка (розыгрыш 15.12) больше не годится: пост №10 давно
    опубликован, и проверка обнуляла живой план при каждом старте.
    """
    try:
        pl = load_plan()
    except Exception:
        return False
    if not pl:
        return False
    today = msk_now().date().isoformat()
    return bool([d for d in pl if d >= today])


if __name__ == "__main__":
    import cover_map as cm
    if not plan_is_valid():
        build_plan(14)
    else:
        core.log("План публикаций сохранён (розыгрыш на 15.12) — перестроение не требуется")
    loop(cm.MAP)