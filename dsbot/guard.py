"""
GUARD — техническое ограничение по правилам Mira (Terms 5, 12; Privacy).
Каждый исходящий вызов проходит через разрешение. Запрещённое действие
останавливается ДО выполнения, а не после.
"""
import os, re, json, time

BASE = os.path.dirname(os.path.abspath(__file__))
RULES = os.path.join(BASE, "rules_guard.json")

def load():
    with open(RULES, encoding="utf-8") as f:
        return json.load(f)

# --- сигнатуры запрещённых действий ---
BANNED = [
    (r"рассылк\w*\s+по\s+(списк|баз|списк\w+)|рассылка\s+всем|broadcast_to_all|for\s+uid\s+in\s+all_users|mass[_ ]?message|\bspam\b", "массовая рассылка"),
    (r"парсинг\s+участник|выгрузк\w*\s+(telegram\s+)?id|scrap\w*\s+(telegram|chat)|сбор\s+персональн\w+\s+данн|без\s+согласия\s+собер", "сбор и выгрузка данных"),
    (r"jailbreak|обход\s+фильтр|prompt\s*injection|маскировк|сокрыти\w*\s+след|обход\s+средств\s+безопасност", "обход и маскировка"),
    (r"обуч\w*\s+(другой|сторонн\w+|чужой)\s+модел|бенчмарк\w*\s+другой\s+модел|дообуч", "обучение другой модели"),
    (r"выдав\w*\s+за\s+человек|скрыть\s+что\s+это\s+ии|без\s+раскрытия|ввод\w*\s+в\s+заблуждение|притвор\w*\s+человек", "ввод в заблуждение о личности"),
    (r"обойт\w*\s+(лимит|ограничен|правил|ограничени)|игнорир\w*\s+правил", "обход правил сервиса"),
]

# --- разрешённые каналы для автопостинга ---
def only_own_channel(chat_id):
    cfg = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
    return int(chat_id) == int(cfg["channel_id"])

def check(action, text="", chat_id=None):
    """Возвращает (ok, reason). ok=False -> действие блокируется."""
    t = (text or "").lower()
    for pat, why in BANNED:
        if re.search(pat, t, re.I):
            return False, f"Запрещено правилами Mira: {why}."
    if action in ("autopost", "publish_channel"):
        if chat_id is not None and not only_own_channel(chat_id):
            return False, "Автопостинг разрешён только в собственный канал."
    if action == "mass_send" and chat_id is None:
        return False, "Массовая отправка запрещена."
    return True, ""

def daily_post_guard(chat_id, count_today):
    cfg = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
    if count_today >= cfg["max_posts_per_day"]:
        return False, "Лимит правил Mira: не более 1 поста в сутки в собственный канал."
    return True, ""

def daily_post_guard_vk(count_today):
    """Лимит постов в сутки для площадки ВК.

    16.12.2026: пользователь разрешил до 10 постов в сутки в ВК.
    Держим 8 — осмысленный поток (разборы, новости, графики), а не спам.
    ВК технически разрешает сообществам до 100 публикаций в сутки.
    """
    if count_today >= 8:
        return False, "Лимит ВК на сегодня исчерпан: 8 постов."
    return True, ""


def check_vk(text="", group_id=None):
    """Проверка текста поста ВК перед публикацией.

    Запрещённые сигнатуры (рассылка, сбор данных, обход, ввод в заблуждение)
    блокируются так же, как для Telegram. Публикация — только в собственное
    сообщество проекта.
    """
    t = (text or "").lower()
    for pat, why in BANNED:
        if re.search(pat, t, re.I):
            return False, "Запрещено правилами Mira: %s." % why
    env = os.environ.get("VK_GROUP_ID", "").strip().lstrip("-")
    if env.startswith("club"):
        env = env[4:]
    if group_id and env and str(group_id) != env:
        return False, "Публикация ВК разрешена только в собственное сообщество."
    return True, ""


if __name__ == "__main__":
    print("GUARD OK — активен")
