"""
Единый блок ссылок в конце каждого поста «Дом старейшин».

Четыре обязательные кликабельные ссылки: рефералка Walt, рефералка Mira,
канал проекта и приватная комната. Меняем ссылку здесь — она меняется везде.
"""
import os, json

BASE = os.path.dirname(os.path.abspath(__file__))

WALT_REF_URL = "https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"
MIRA_REF_URL = "https://t.me/mira?start=ref_5170284114"
CHANNEL_URL = "https://t.me/dom_stareishin"
ROOM_URL = "https://t.me/+IdkSAYo9A_RiZTAy"

WALT_DISCLOSURE = ("Партнёрская ссылка: при переходе по ней организатор может получить "
                   "вознаграждение от партнёра. Это не влияет на содержание материала "
                   "и не является рекомендацией.")

def _site():
    p = os.path.join(BASE, "site.json")
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}

def _url(name, default):
    return _site().get(name) or default

def links():
    """Список (подпись, ссылка) — порядок фиксирован."""
    return [
        ("Торгуйте в Walt вместе с ИИ-ассистентом", WALT_REF_URL),
        ("Mira Pro — бонусы за регистрацию", MIRA_REF_URL),
        ("Канал «Дом старейшин»", _url("channel", CHANNEL_URL)),
        ("Приватная комната проекта", _url("group_invite", ROOM_URL)),
    ]

def block(html=True):
    """Блок ссылок для Telegram (HTML) и для ВК (простой текст)."""
    out = []
    for label, url in links():
        if html:
            out.append('<a href="%s">%s</a>' % (url, label))
        else:
            out.append("%s — %s" % (label, url))
    head = "<b>Полезные ссылки</b>" if html else "Полезные ссылки:"
    return head + "\n" + "\n".join(out)

def vk_block():
    """Блок ссылок для ВК в родном формате [|подпись|ссылка]."""
    return "<b>Полезные ссылки</b>\n" + "\n".join("[|%s|%s]" % (lbl, url) for lbl, url in links())

def append(text, html=True):
    """Добавить блок ссылок к тексту поста, если его ещё нет."""
    t = text or ""
    if "Полезные ссылки" in t:
        return t
    return (t + "\n\n" + block(html)).strip()