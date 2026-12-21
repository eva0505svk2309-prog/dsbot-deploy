"""
Рубрика «Календарь событий»: два поста на одно макро-событие.

1) preview — за день до релиза: что выходит, во сколько, на что смотреть.
2) reaction — на следующий день: как рынок отреагировал. Цифры реакции
   считает КОД (chartgen.move_over по окну релиза), модель в тексте не участвует
   и никаких прогнозов цены не делает.

Файлы: macro_calendar.json (события), macro_posts.py (сборка постов).
"""
import os, json, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.join(BASE, "macro_calendar.json")
REACT = [["BTC", "BTC-USD"], ["XAU", "GC=F"], ["US100", "^NDX"], ["SPY", "SPY"]]

DISC = ("Материал канала носит образовательный характер и не является "
        "индивидуальной инвестиционной рекомендацией.")


def _events():
    try:
        return json.load(open(CAL, encoding="utf-8"))
    except Exception:
        return []


def event_by_id(eid):
    for e in _events():
        if e.get("id") == eid:
            return e
    return None


def _fmt_price(sym, v):
    if v is None:
        return "н/д"
    if abs(v) < 0.01:
        return ("%.6f" % v).replace(".", ",")
    if abs(v) < 1:
        return ("%.4f" % v).replace(".", ",")
    return ("%.2f" % v).replace(".", ",")


def _fmt_pct(v):
    if v is None:
        return "н/д"
    return ("%+.2f%%" % v).replace(".", ",")


def reaction_moves(e, from_ts, to_ts):
    """Ход цены по рынкам за окно события. Считает код, не текст."""
    out = []
    try:
        import chartgen
    except Exception:
        return out
    for name, ysym in REACT:
        try:
            m = chartgen.move_over(ysym, from_ts, to_ts)
        except Exception:
            m = None
        if m:
            o, c, pct = m
            out.append((name, o, c, pct))
    return out


def build_preview(e):
    d = datetime.date.fromisoformat(e["date"])
    lines = []
    lines.append("<b>Календарь событий: завтра %s</b>" % d.strftime("%d.%m.%Y"))
    lines.append("")
    lines.append("<b>%s</b>" % e["title"])
    lines.append("Время: %s МСК." % e["time_msk"])
    lines.append("")
    lines.append("%s" % e.get("note", ""))
    lines.append("")
    lines.append("<b>На что смотреть</b>")
    lines.append("• Рынки: %s." % e.get("watch", ""))
    lines.append("• Ход цены до релиза и первая реакция после — это и есть сигнал, а не сам факт публикации.")
    lines.append("• Позиция до события — это ставка на ожидание. Позиция во время публикации — ставка на реакцию. Разные решения, разный риск.")
    lines.append("")
    lines.append("Ева — ИИ-ассистент проекта «Дом старейшин».")
    lines.append("Разбор сделки, риск-рамка, работа с позициями, вопросы по тренажёру.")
    lines.append("")
    lines.append("%s" % DISC)
    return "\n".join(lines)


def build_reaction(e, moves):
    d = datetime.date.fromisoformat(e["date"])
    lines = []
    lines.append("<b>Календарь событий: как рынок отреагировал на %s</b>" % d.strftime("%d.%m.%Y"))
    lines.append("")
    lines.append("<b>%s</b>" % e["title"])
    lines.append("Публикация: %s МСК." % e["time_msk"])
    lines.append("")
    if moves:
        lines.append("<b>Ход цены в окне события</b>")
        for name, o, c, pct in moves:
            lines.append("• %s: %s → %s (%s)" % (name, _fmt_price(name, o), _fmt_price(name, c), _fmt_pct(pct)))
        lines.append("")
        lines.append("Цифры считает код по часовым свечам за окно релиза.")
    else:
        lines.append("Реакцию в часовых свечах посчитать не удалось — котировки не отдались.")
    lines.append("")
    lines.append("<b>Что из этого полезно</b>")
    lines.append("• Реакция на релиз — это факт. Повторяемость — нет: в следующий раз тот же релиз может быть отработан иначе.")
    lines.append("• Сама дата публикации значения не имеет. Имеет значение, что сделал рынок после.")
    lines.append("")
    lines.append("Ева — ИИ-ассистент проекта «Дом старейшин».")
    lines.append("")
    lines.append("%s" % DISC)
    return "\n".join(lines)
