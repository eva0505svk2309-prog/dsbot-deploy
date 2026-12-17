"""
Реферальная ссылка Walt для проекта «Дом старейшин».

Единая точка: ссылка, кнопка и текст с обязательным раскрытием партнёрской ссылки.
Ничего не дублируется по текстам — меняем ссылку здесь, и она меняется везде.
"""
WALT_REF_URL = "https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"

# Раскрытие партнёрской ссылки — обязательно (правила проекта).
WALT_REF_DISCLOSURE = ("Партнёрская ссылка: при переходе по ней организатор может получить "
                       "вознаграждение от партнёра. Это не влияет на содержание материала "
                       "и не является рекомендацией.")


def button(text="🏆 Торговать в Walt", url=None):
    """Кнопка-ссылка на Walt с рефералкой."""
    return {"text": text, "url": url or WALT_REF_URL}


def buttons(extra=None):
    """Список кнопок: сначала свои, потом Walt."""
    out = list(extra or [])
    out.append(button())
    return out


def line():
    """Строка-ссылка для текста (Telegram-посты, ВК, страницы)."""
    return "Торгуйте в Walt: https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"


def block():
    """Блок для страниц сайта: ссылка + раскрытие."""
    return ("<div class=\"card\"><b>Торгуйте в Walt вместе с ИИ-ассистентом</b>"
            "<div class=\"note\">Подключите ассистента: главный экран Walt \u2192 "
            "\"Connect AI agent\" \u2192 выберите Mira. "
            + WALT_REF_DISCLOSURE + "</div>"
            "<a class=\"btn\" href=\"" + WALT_REF_URL + "\">Открыть Walt</a></div>")
