"""
Referral link to Walt for the Elders' House project (English channel).

One single place: the URL, the button and the text with the mandatory partner-link disclosure.
Nothing is duplicated across texts - change the link here and it changes everywhere.
"""
WALT_REF_URL = "https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"

# Раскрытие партнёрской ссылки — обязательно (правила проекта).
WALT_REF_DISCLOSURE = ("Partner link: by following it the organiser may receive a reward "
                       "from the partner. It does not affect the content and is not a recommendation.")


def button(text="🏆 Trade on Walt", url=None):
    """Кнопка-ссылка на Walt с рефералкой."""
    return {"text": text, "url": url or WALT_REF_URL}


def buttons(extra=None):
    """Список кнопок: сначала свои, потом Walt."""
    out = list(extra or [])
    out.append(button())
    return out


def line():
    """Link line for text posts, VK and pages."""
    return "Trade on Walt: https://t.me/walt/start?startapp=ref-3-4DXjUxfDxm4"


def block():
    """Block for site pages: link + disclosure."""
    return ("<div class=\"card\"><b>Trade on Walt with the AI assistant</b>"
            "<div class=\"note\">Connect the assistant: Walt main screen \u2192 "
            "\"Connect AI agent\" \u2192 pick Mira. "
            + WALT_REF_DISCLOSURE + "</div>"
            "<a class=\"btn\" href=\"" + WALT_REF_URL + "\">Open Walt</a></div>")
