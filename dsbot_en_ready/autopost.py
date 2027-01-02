"""
Планировщик автопостинга.
Правила Mira: публикация только в собственный канал, не более 1 поста в сутки.
"""
import os, json, datetime, time, sys
try:
    from zoneinfo import ZoneInfo
    MSK = ZoneInfo("Europe/Moscow")
except Exception:
    MSK = datetime.timezone(datetime.timedelta(hours=3))
def msk_now():
    return datetime.datetime.now(MSK)
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard

CFG = core.CFG
POSTS = json.load(open(os.path.join(BASE,"posts.json"), encoding="utf-8"))
PLAN = os.path.join(BASE,"plan.json")

# Grace period for a late slot: if publication is later than GRACE minutes
# past the slot, the slot counts as missed and the post moves to the next day.
GRACE = 45

def load_plan():
    try: return json.load(open(PLAN, encoding="utf-8"))
    except Exception: pass
    seed = os.path.join(BASE, "plan.json")
    if os.path.exists(seed):
        try:
            pl = json.load(open(seed, encoding="utf-8"))
            os.makedirs(os.path.dirname(PLAN), exist_ok=True)
            json.dump(pl, open(PLAN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return pl
        except Exception:
            return {}
    return {}

def save_plan(p):
    json.dump(p, open(PLAN,"w",encoding="utf-8"), ensure_ascii=False, indent=1)

def build_plan(days=14):
    """Расписание: Пн–Пт 09:00, Сб–Вс 11:00 (Europe/Moscow)."""
    plan = {}
    posts = sorted(POSTS, key=lambda p: p["id"])
    idx = 0
    d = msk_now().date()
    while idx < len(posts) and d <= msk_now().date()+datetime.timedelta(days=days):
        key = d.isoformat()
        plan[key] = {"time": slot_time_for(d), "post_id": posts[idx]["id"]}
        idx += 1
        d += datetime.timedelta(days=1)
    save_plan(plan)
    return plan

def slot_time_for(d):
    """Mon-Fri 09:00, Sat-Sun 11:00 (Europe/Moscow)."""
    wd = d.weekday()
    hh, mm = (9, 0) if wd < 5 else (11, 0)
    return f"{hh:02d}:{mm:02d}"

def rebuild_plan(start_after=None):
    """Rebuild the plan from the posts that are not published yet.
    Slots: Mon-Fri 09:00, Sat-Sun 11:00 (Europe/Moscow)."""
    s = core.load_state()
    done = set(s.get("published_ids", []))
    pending = [p["id"] for p in sorted(POSTS, key=lambda x: x["id"]) if p["id"] not in done]
    plan = load_plan()
    # keep the slots that are still in the future
    base = start_after or msk_now().date()
    keep = {d: v for d, v in plan.items() if d > base.isoformat()}
    slots = sorted(keep.keys())
    ids = list(pending)
    newplan = {}
    for i, d in enumerate(slots):
        if i < len(ids):
            newplan[d] = {"time": slot_time_for(datetime.date.fromisoformat(d)),
                          "post_id": ids[i]}
    save_plan(newplan)
    return newplan

def next_post(cover_map=None):
    """Следующий неопубликованный пост."""
    s = core.load_state()
    done = set(s.get("published_ids", []))
    for p in sorted(POSTS, key=lambda x: x["id"]):
        if p["id"] not in done:
            return p
    return None

def _mark_published(pid, msg_id):
    """Отметка публикации — транзакционно, вместе с дневным счётчиком."""
    def mutator(st):
        # sent_posts уже дописан самой публикацией (core.publish) —
        # здесь только отметка published_ids, чтобы не задваивать счётчик.
        if pid not in set(st.get("published_ids", [])):
            st.setdefault("published_ids", []).append(pid)
    core.update_state(mutator)

def _macro_text(macro):
    """Event calendar post: preview - ahead of time, reaction - after the fact."""
    try:
        import macro_posts
    except Exception as e:
        core.log("MACRO import err:", str(e)[:120]); return None, None
    e = macro_posts.event_by_id(macro.get("event_id"))
    if not e:
        core.log("MACRO: event not found", macro.get("event_id")); return None, None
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
    """Publication of an event calendar post."""
    try:
        import macro_posts
        e = macro_posts.event_by_id(macro.get("event_id"))
    except Exception:
        e = None
    if not e:
        core.log("SKIP: macro event not found", macro.get("event_id")); return None
    phase = macro.get("phase") or "preview"
    key = e.get("post_reaction_id") if phase == "reaction" else e.get("post_preview_id")
    if key is None:
        core.log("SKIP: no post id for the event"); return None
    try:
        done = core.load_state().get("published_ids", [])
    except Exception:
        done = []
    if int(key) in set(done):
        core.log("SKIP: macro post", key, "already published"); return None
    text, _ = _macro_text(macro)
    if not text:
        core.log("SKIP: macro post not built"); return None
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
                                                         buttons=[{"text": "\U0001F3AE Simulator", "url": "https://t.me/dom_stareishin_en_ai?start=sim"},
                                                                  {"text": "⭐ Support", "url": "https://t.me/dom_stareishin_en_ai?start=support"}]))
    except Exception as e:
        core.log("MACRO publish err:", str(e)[:200]); return None
    if res.get("skipped"):
        core.log("SKIP: macro post", key, "already published (race)"); return None
    r = res.get("result") or {"ok": False}
    if r.get("ok"):
        core.log("OK: published macro post", key)
    return r

_last_sync = None

def _sync_channel():
    """Reconcile the publication log with the public channel feed."""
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


def run_once(cover_map=None):
    _sync_channel()
    s = core.load_state()
    today = msk_now().date().isoformat()
    posted_today = len([x for x in s.get("sent_posts",[]) if x.get("date")==today])
    ok, why = guard.daily_post_guard(CFG["channel_id"], posted_today)
    if not ok:
        core.log("SKIP:", why); return None
    # уважаем время из плана: публикуем только в назначенный час
    plan = load_plan()
    slot = plan.get(today)
    if not slot:
        core.log("SKIP: no post planned for today"); return None
    now = msk_now()
    hh, mm = [int(x) for x in slot["time"].split(":")]
    due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now < due:
        core.log("SKIP: today's slot at", slot["time"], "- waiting"); return None
    late = now - due
    if late > datetime.timedelta(minutes=GRACE):
        newplan = rebuild_plan(msk_now().date())
        core.log("SKIP: slot", slot["time"], "missed (late by", int(late.total_seconds()//60),
                 "min) - post", slot["post_id"], "moved to the next day")
        return None
    # Event calendar rubric: the post is assembled at publication time,
    # the text does not live in posts.json. The slot key is macro.event_id + macro.phase.
    macro = slot.get("macro")
    if macro:
        return _publish_macro(slot, macro)
    if slot.get("post_id") is not None:
        p = next((x for x in sorted(POSTS, key=lambda z: z["id"]) if x["id"]==slot["post_id"]), None)
        if p is None or p["id"] in set(s.get("published_ids", [])):
            core.log("SKIP: post", slot["post_id"], "already published"); return None
    else:
        p = next_post()
    if not p:
        core.log("All posts are published"); return None
    photo = None
    if cover_map:
        c = cover_map.get(p.get("cover"))
        if c and os.path.exists(c): photo = c
    # Публикация и отметка published_ids/sent_posts — под одной блокировкой:
    # второй процесс не сможет опубликовать тот же пост дважды.
    vpath = core.video_for_post(p["id"])

    def _pub():
        if vpath:
            return core.publish_video(vpath, p["text"], buttons=p.get("buttons"))
        return core.publish(p["text"], photo=photo, buttons=p.get("buttons"))

    res = core.publish_once(p["id"], _pub)
    if res.get("skipped"):
        core.log("SKIP: post", p["id"], "already published (race)"); return None
    r = res.get("result") or {"ok": False}
    if r.get("ok"):
        try:
            msg_id = (r.get("result") or {}).get("message_id")
        except Exception:
            msg_id = None
        _mark_published(p["id"], msg_id)
        core.log("OK: published post", p["id"])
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
    """Живой план не должен затираться автоперестроением."""
    try: pl = load_plan()
    except Exception: return False
    if not pl: return False
    today = msk_now().date().isoformat()
    return bool([d for d in pl if d >= today])

if __name__ == "__main__":
    import cover_map as cm
    if not plan_is_valid():
        build_plan(14)
    else:
        core.log("План публикаций сохранён — перестроение не требуется")
    loop(cm.MAP)
