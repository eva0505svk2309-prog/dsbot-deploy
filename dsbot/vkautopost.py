"""
Автопостинг в сообщество ВКонтакте «Дом старейшин».

Правила Mira: только собственный ресурс, не более 1 поста в СУТКИ НА ПЛОЩАДКУ.
Телеграм-канал и ВК — разные площадки, поэтому лимит считается отдельно для ВК,
но суммарно по каналу «Дом старейшин» в сутки выходит 1 пост в Telegram и 1 в ВК.

Требования:
  * VK_TOKEN   — ключ доступа сообщества (Стена, Фотографии, Управление сообществом, Статистика)
  * VK_GROUP_ID — ID сообщества (необязателен: если не задан, определяется из токена)

Планировщик отдельный от Telegram: свой план (vk_plan.json) и своё состояние (vk_state.json),
чтобы не сбивать публикации в Telegram-канале.
"""
import os, json, datetime, time, sys, re

BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard, vkpub

try:
    from zoneinfo import ZoneInfo
    MSK = ZoneInfo("Europe/Moscow")
except Exception:
    MSK = datetime.timezone(datetime.timedelta(hours=3))

def msk_now():
    return datetime.datetime.now(MSK)

POSTS = json.load(open(os.path.join(BASE, "posts.json"), encoding="utf-8"))
PLAN_PATH = os.environ.get("DSBOT_VK_PLAN_PATH") or os.path.join(BASE, "vk_plan.json")
STATE_PATH = os.environ.get("DSBOT_VK_STATE_PATH") or os.path.join(BASE, "vk_state.json")
GRACE = 45
MAX_PER_DAY = 1


def load_plan():
    try:
        return json.load(open(PLAN_PATH, encoding="utf-8"))
    except Exception:
        return {}


def save_plan(p):
    json.dump(p, open(PLAN_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def load_state():
    st = {"published_ids": [], "sent": [], "group_id": None}
    try:
        st.update(json.load(open(STATE_PATH, encoding="utf-8")))
    except Exception:
        pass
    return st


def save_state(st):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    json.dump(st, open(STATE_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def slot_time_for(d):
    wd = d.weekday()
    hh, mm = (9, 0) if wd < 5 else (11, 0)
    return f"{hh:02d}:{mm:02d}"


def build_plan(days=14):
    """План публикаций в ВК: Пн–Пт 09:00, Сб–Вс 11:00 (Europe/Moscow)."""
    st = load_state()
    done = set(st.get("published_ids", []))
    pending = [p["id"] for p in sorted(POSTS, key=lambda x: x["id"]) if p["id"] not in done]
    plan = {}
    d = msk_now().date()
    for pid in pending:
        if d > msk_now().date() + datetime.timedelta(days=days):
            break
        plan[d.isoformat()] = {"time": slot_time_for(d), "post_id": pid}
        d += datetime.timedelta(days=1)
    save_plan(plan)
    return plan


def rebuild_plan(start_after=None):
    st = load_state()
    done = set(st.get("published_ids", []))
    pending = [p["id"] for p in sorted(POSTS, key=lambda x: x["id"]) if p["id"] not in done]
    old = load_plan()
    base = (start_after or msk_now().date()).isoformat()
    slots = sorted([d for d in old.keys() if d > base])
    new = {}
    for i, d in enumerate(slots):
        if i < len(pending):
            new[d] = {"time": slot_time_for(datetime.date.fromisoformat(d)), "post_id": pending[i]}
    save_plan(new)
    return new


def _group_id():
    """ID сообщества: из переменной, из состояния или определяем из токена."""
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
        # берём сообщество с нашим названием, иначе — первое доступное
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
    # «<b>» и «<a>» ВК понимает так же, разметку не трогаем
    return t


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
    slot = plan.get(today)
    if not slot:
        core.log("SKIP VK: на сегодня нет поста в плане"); return None

    now = msk_now()
    hh, mm = [int(x) for x in slot["time"].split(":")]
    due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now < due:
        core.log("SKIP VK: слот сегодня в", slot["time"], "- ждём"); return None
    late = now - due
    if late > datetime.timedelta(minutes=GRACE):
        rebuild_plan(msk_now().date())
        core.log("SKIP VK: слот", slot["time"], "пропущен (", int(late.total_seconds() // 60),
                 "мин) — пост", slot["post_id"], "перенесён")
        return None

    p = next((x for x in sorted(POSTS, key=lambda z: z["id"]) if x["id"] == slot.get("post_id")), None)
    if p is None:
        core.log("SKIP VK: пост не найден"); return None
    if p["id"] in set(st.get("published_ids", [])):
        core.log("SKIP VK: пост", p["id"], "уже опубликован"); return None

    photo = None
    if cover_map:
        c = cover_map.get(p.get("cover"))
        if c and os.path.exists(c):
            photo = c

    text = _tg_to_vk(p["text"], p.get("buttons"))
    okp, res = vkpub.post(text, photos=[photo] if photo else None)
    if not okp:
        core.log("ERR VK: публикация не удалась —", str(res)[:200])
        return None

    st = load_state()
    st.setdefault("published_ids", []).append(p["id"])
    st.setdefault("sent", []).append({"date": today, "post_id": p["id"], "group_id": gid})
    save_state(st)
    core.log("VK: опубликован пост", p["id"], "-> сообщество", gid)
    return res


def loop(cover_map=None, interval=300):
    core.log("Автопостинг ВК запущен. Проверка каждые", interval, "сек")
    while True:
        try:
            run_once(cover_map)
        except Exception as e:
            core.log("ERR VK:", e)
        time.sleep(interval)


def stats():
    """Сводка по ВК: подписчики, посты, просмотры."""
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
        build_plan(14)
        loop(cm.MAP)
