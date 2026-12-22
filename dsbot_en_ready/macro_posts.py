"""
Event calendar rubric: two posts per macro event.

1) preview - a day before the release: what comes out, at what time, what to watch.
2) reaction - the next day: how the market reacted. The reaction figures are
   computed by CODE (chartgen.move_over over the release window); the text
   carries no price forecast and the model is not involved.

Files: macro_calendar.json (events), macro_posts.py (post builder).
"""
import os, json, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
CAL = os.path.join(BASE, "macro_calendar.json")
REACT = [["BTC", "BTC-USD"], ["XAU", "GC=F"], ["US100", "^NDX"], ["SPY", "SPY"]]

DISC = ("The channel material is educational and is not a personal "
        "investment recommendation.")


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
        return "n/a"
    if abs(v) < 0.01:
        return ("%.6f" % v).replace(".", ",")
    if abs(v) < 1:
        return ("%.4f" % v).replace(".", ",")
    return ("%.2f" % v).replace(".", ",")


def _fmt_pct(v):
    if v is None:
        return "n/a"
    return ("%+.2f%%" % v).replace(".", ",")


def reaction_moves(e, from_ts, to_ts):
    """Price move across the release window. Computed by code, not by text."""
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
    lines.append("<b>Event calendar: tomorrow %s</b>" % d.strftime("%d.%m.%Y"))
    lines.append("")
    lines.append("<b>%s</b>" % e["title"])
    lines.append("Time: %s Moscow time." % e["time_msk"])
    lines.append("")
    lines.append("%s" % e.get("note", ""))
    lines.append("")
    lines.append("<b>What to watch</b>")
    lines.append("- Markets: %s." % e.get("watch", ""))
    lines.append("- The price move before the release and the first reaction after it - that is the signal, not the publication itself.")
    lines.append("- A position before the event is a bet on the expectation. A position during the release is a bet on the reaction. Different decisions, different risk.")
    lines.append("")
    lines.append("Eva - AI assistant of the Elders' House project.")
    lines.append("Trade reviews, the risk frame, work with positions, questions about the simulator.")
    lines.append("")
    lines.append("%s" % DISC)
    return "\n".join(lines)


def build_reaction(e, moves):
    d = datetime.date.fromisoformat(e["date"])
    lines = []
    lines.append("<b>Event calendar: how the market reacted on %s</b>" % d.strftime("%d.%m.%Y"))
    lines.append("")
    lines.append("<b>%s</b>" % e["title"])
    lines.append("Published at %s Moscow time." % e["time_msk"])
    lines.append("")
    if moves:
        lines.append("<b>Price move in the event window</b>")
        for name, o, c, pct in moves:
            lines.append("- %s: %s -> %s (%s)" % (name, _fmt_price(name, o), _fmt_price(name, c), _fmt_pct(pct)))
        lines.append("")
        lines.append("The figures are computed by code from hourly candles over the release window.")
    else:
        lines.append("The reaction could not be computed from hourly candles - quotes did not come through.")
    lines.append("")
    lines.append("<b>What is useful here</b>")
    lines.append("- The reaction to a release is a fact. Repeatability is not: the same release next time may be traded differently.")
    lines.append("- The date of the publication itself does not matter. What matters is what the market did after.")
    lines.append("")
    lines.append("Eva - AI assistant of the Elders' House project.")
    lines.append("")
    lines.append("%s" % DISC)
    return "\n".join(lines)
