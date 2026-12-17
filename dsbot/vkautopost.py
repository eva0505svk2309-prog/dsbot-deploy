"""
Автопостинг в сообщество ВКонтакте «Дом старейшин».

Площадка ВК разрешает сообществам до 100 публикаций в сутки (до 250 отложенных).
Мы держим 8 слотов в сутки: этого хватает, чтобы канал жил, и это не выглядит
спамом. Правило «1 пост в сутки» остаётся для Telegram-канала.
Слоты живут в одном месте — vkfeed.SLOTS, чтобы план и планировщик не расходились.

Ротация контента (vk_content.make):
  pool   — готовые посты из posts.json с обложкой рубрики;
  news   — новостная лента по отслеживаемым тикерам + график;
  levels — разбор уровней по трекеру + график с входом/стопом/целью.

Состояние: vk_plan.json (слоты), vk_state.json (что опубликовано).
"""
import os, json, datetime, time, sys, re

BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard, vkpub
try:
    import vk_content
except Exception:
    vk_content = None
try:
    import vkfeed
except Exception:
    vkfeed = None

# Единый источник слотов: 8 постов в сутки (16.12.2026)
if vkfeed is not None:
    SLOTS = list(vkfeed.SLOTS)
    PATTERN = list(vkfeed.PATTERN)
else:
    SLOTS = ["09:00", "10:45", "12:15", "13:45", "15:30", "17:15", "19:00", "20:45"]
    PATTERN = ["pool", "news", "levels", "news", "levels", "brief", "news", "levels"]

try:
    from zoneinfo import ZoneInfo
    MSK = ZoneInfo("Europe/Moscow")
except Exception:
    MSK = datetime.timezone(datetime.timedelta(hours=3))

def msk_now():
    return datetime.datetime.now(MSK)

POSTS = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
# Планы и состояние ВК должны жить на постоянном томе /data, а не в папке
# контейнера: иначе рестарт стирает отметки о публикациях и посты дублируются
# (было: 16.12.2026, пост 10:45 ушёл дважды).
_DATA = "/data"
if os.path.isdir(_DATA):
    _DEFAULT_DIR = _DATA
else:
    _DEFAULT_DIR = BASE
PLAN_PATH = os.environ.get("DSBOT_VK_PLAN_PATH") or os.path.join(_DEFAULT_DIR, "vk_plan.json")
STATE_PATH = os.environ.get("DSBOT_VK_STATE_PATH") or os.path.join(_DEFAULT_DIR, "vk_state.json")
GRACE = 45

# 6 слотов в сутки по Europe/Moscow: утро, день, вечер + пиковые часы
# Ротация типов контента по слотам
ROTATION = ["pool", "news", "levels", "pool", "news", "levels"]

MAX_PER_DAY = len(SLOTS)


def load_plan():
    try:
        return json.load(open(PLAN_PATH, encoding="utf-8"))
    except Exception:
        return {}


def save_plan(p):
    d = os.path.dirname(PLAN_PATH)
    if d:
        os.makedirs(d, exist_ok=True)
    json.dump(p, open(PLAN_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def load_state():
    st = {"published_ids": [], "sent": [], "group_id": None, "vk_posts": []}
    try:
        st.update(json.load(open(STATE_PATH, encoding="utf-8")))
    except Exception:
        pass
    # чистим учёт от id, которых нет в posts.json (технические пробы),
    # иначе план считает их опубликованными и рубрика сдвигается
    valid = set(p["id"] for p in POSTS)
    pub = [x for x in (st.get("published_ids") or []) if x in valid]
    if len(pub) != len(st.get("published_ids") or []):
        core.log("VK STATE: вычищены несуществующие id",
                 [x for x in (st.get("published_ids") or []) if x not in valid])
        st["published_ids"] = pub
    return st


def save_state(st):
    d = os.path.dirname(STATE_PATH)
    if d:
        os.makedirs(d, exist_ok=True)
    json.dump(st, open(STATE_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _group_id():
    env = os.environ.get("VK_GROUP_ID", "").strip()
    if not env:
        try:
            env = str(core.CFG.get("vk_group_id", "") or "").strip()
        except Exception:
            env = ""
    if env:
        g = env.lstrip("-")
        if g.startswith("club"):
            g = g[4:]
        if g.isdigit():
            return g
    st = load_state()
    if st.get("group_id"):
        return str(st["group_id"])
    ok, groups = vkpub.detect_groups()
    if ok and groups:
        pick = None
        for g in groups:
            nm = (g.get("name") or "").lower()
            if "старейшин" in nm or "stareishin" in nm:
                pick = g
                break
        pick = pick or groups[0]
        st = load_state(); st["group_id"] = str(pick["id"]); save_state(st)
        if pick.get("name"):
            os.environ["VK_GROUP_ID"] = str(pick["id"])
            core.log("VK: сообщество определено из токена —", pick["name"], "(id", pick["id"], ")")
        return str(pick["id"])
    return None


def _tg_to_vk(text, buttons=None):
    """Текст поста из Telegram-формата в формат ВК + ссылки из кнопок."""
    t = text or ""
    if buttons:
        links = []
        for b in buttons:
            if not isinstance(b, dict):
                continue
            title = b.get("text") or ""
            url = b.get("url") or ""
            if url and title:
                links.append('<a href="%s">%s</a>' % (url, title))
        if links:
            t = t + "\n\n" + " · ".join(links)
    return t


def build_plan(days=14):
    """План публикаций в ВК на N дней. Типы контента и сборку отдаём vkfeed —
    так план и планировщик всегда работают по одным правилам."""
    st = load_state()
    done = set(st.get("published_ids", []))
    plan = {}
    d = msk_now().date()
    limit = d + datetime.timedelta(days=days)
    reserved = set()
    while d <= limit:
        for slot in vkfeed.build_day_plan(d.isoformat(), done, reserved=reserved):
            plan[d.isoformat() + "|" + slot["time"]] = slot
            if slot.get("post_id") is not None:
                reserved.add(slot["post_id"])
        d += datetime.timedelta(days=1)
    save_plan(plan)
    return plan


def _slots_for(day):
    """Все слоты дня, отсортированные по времени."""
    pref = day + "|"
    out = []
    for k, v in load_plan().items():
        if k.startswith(pref):
            out.append((k, v))
    out.sort(key=lambda x: x[1].get("time", ""))
    return out


def rebuild_plan(start_after=None):
    st = load_state()
    done = set(st.get("published_ids", []))
    pending = [p["id"] for p in sorted(POSTS, key=lambda x: x["id"]) if p["id"] not in done]
    old = load_plan()
    base = (start_after or msk_now().date()).isoformat()
    slots = sorted([d for d in old.keys() if d.split("|")[0] > base])
    new = {}
    pi = 0
    for d in slots:
        v = dict(old[d])
        if v.get("kind") == "pool" and pending:
            v["post_id"] = pending[pi % len(pending)]
            pi += 1
        new[d] = v
    save_plan(new)
    return new


def run_once(cover_map=None):
    if not os.environ.get("VK_TOKEN", "").strip():
        core.log("SKIP VK: VK_TOKEN не задан — автопостинг в ВК выключен")
        return None
    gid = _group_id()
    if not gid:
        core.log("SKIP VK: не удалось определить сообщество из токена")
        return None
    os.environ["VK_GROUP_ID"] = str(gid)

    st = load_state()
    today = msk_now().date().isoformat()
    sent_today = len([x for x in st.get("sent", []) if x.get("date") == today])
    ok, why = guard.daily_post_guard_vk(sent_today)
    if not ok:
        core.log("SKIP VK:", why); return None

    plan = load_plan()
    if not plan:
        plan = build_plan(14)

    now = msk_now()
    for key, slot in _slots_for(today):
        hh, mm = [int(x) for x in slot.get("time", "09:00").split(":")]
        due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if now < due:
            continue
        late = now - due
        if late > datetime.timedelta(minutes=GRACE):
            continue
        # слот уже опубликован?
        if any(x.get("slot") == key for x in st.get("sent", []) if x.get("date") == today):
            continue

        kind = slot.get("kind", "post")
        text = None
        photo = None

        if kind in ("post", "pool"):
            p = next((x for x in sorted(POSTS, key=lambda z: z["id"]) if x["id"] == slot.get("post_id")), None)
            if p is None:
                continue
            if p["id"] in set(st.get("published_ids", [])):
                continue
            text = _tg_to_vk(p["text"], p.get("buttons"))
            photos = []
            if cover_map:
                c = cover_map.get(p.get("cover"))
                if c and os.path.exists(c):
                    photos.append(c)
            # баннер с переходами — к первому посту дня
            banner = os.path.join(os.path.dirname(os.path.abspath(__file__)), "covers", "vk_banner_channel.png")
            if slot.get("time") == "09:00" and os.path.exists(banner):
                photos.append(banner)
            photo = photos
        else:
            text, photo = vkfeed.render_slot(slot)
            # render_slot может вернуть либо готовый путь к файлу (график),
            # либо имя обложки (rub_analysis) — приводим к пути в любом случае
            if photo:
                if os.path.exists(photo):
                    pass
                elif cover_map:
                    resolved = cover_map.get(os.path.splitext(os.path.basename(photo))[0]) \
                        or cover_map.get(photo)
                    photo = resolved if (resolved and os.path.exists(resolved)) else None
                else:
                    photo = None

        if not text:
            core.log("SKIP VK: слот", slot.get("time"), "— контент не собрался, пропуск")
            continue

        okg, why = guard.check_vk(text, gid)
        if not okg:
            core.log("BLOCKED VK:", why)
            return None

        if isinstance(photo, str):
            photo = [photo] if photo else None
        okp, res = vkpub.post(text, photos=photo if photo else None)
        if not okp:
            core.log("ERR VK: публикация не удалась —", str(res)[:200])
            return None

        st = load_state()
        # публикуемый пост засчитываем в учёте: иначе следующая сборка плана
        # снова выдаст тот же id и пост уйдёт в стену дважды
        if slot.get("post_id") is not None and kind in ("post", "pool"):
            pid = slot.get("post_id")
            if pid not in set(st.get("published_ids", [])):
                st.setdefault("published_ids", []).append(pid)
        st.setdefault("sent", []).append({"date": today, "time": slot.get("time"),
                                         "slot": key, "kind": kind,
                                         "post_id": slot.get("post_id"),
                                         "group_id": gid,
                                         "photo": bool(photo),
                                         "photos": len(photo) if isinstance(photo, list) else 0})
        st.setdefault("vk_posts", []).append({"date": today, "time": slot.get("time"),
                                             "kind": kind, "post_id": slot.get("post_id"),
                                             "group_id": gid})
        save_state(st)
        try:
            vkfeed.mark_published(kind, slot)
        except Exception:
            pass
        core.log("VK: опубликован", kind, "в", slot.get("time"), "-> сообщество", gid, "| фото:", "да" if photo else "нет")
        return res
    return None


def loop(cover_map=None, interval=300):
    core.log("Автопостинг ВК запущен. Слотов в сутки:", len(SLOTS), ". Проверка каждые", interval, "сек")
    while True:
        try:
            run_once(cover_map)
        except Exception as e:
            core.log("ERR VK:", e)
        time.sleep(interval)


def stats():
    gid = _group_id()
    if not gid:
        return False, {"error_msg": "сообщество не определено"}
    os.environ["VK_GROUP_ID"] = gid
    return vkpub.stats()


if __name__ == "__main__":
    import cover_map as cm
    ok, msg, data = vkpub.check_token()
    core.log("VK токен:", msg)
    if ok:
        build_plan(30)
        loop(cm.MAP)
