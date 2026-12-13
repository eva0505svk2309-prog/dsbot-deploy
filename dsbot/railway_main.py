"""Railway-тоchka vхода dlya bota «Дом старейшин».

Zapuskayet dva protsessa v odnom konteynere:
  * avtoposting (publikatsiya postov v svoj kanal);
  * runner (polling obnovleniy Telegram, komandy i knopki).

Token beretsya iz peremennoj okruzheniya (DSBOT_TOKEN / DSBOT_EN_TOKEN),
a ne iz fayla v repozitorii.
"""
import os, sys, threading, time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

TOKEN_ENV = os.environ.get("DSBOT_TOKEN_ENV", "DSBOT_TOKEN")
tok = os.environ.get(TOKEN_ENV, "").strip()
if not tok:
    p = os.path.join(BASE, ".token")
    if os.path.exists(p):
        tok = open(p).read().strip()
if not tok:
    raise SystemExit("BOT TOKEN ne zadan (peremenaya %s)" % TOKEN_ENV)
os.environ[TOKEN_ENV] = tok

import core, runner, autopost
import cover_map as cm
import vkautopost


def _autopost():
    try:
        autopost.loop(cm.MAP)
    except Exception as e:
        core.log("ERR autopost:", e)
        time.sleep(10)


def _vkautopost():
    """Автопостинг в сообщество ВК. Работает, только если задан VK_TOKEN."""
    try:
        vkautopost.loop(cm.MAP)
    except Exception as e:
        core.log("ERR vkautopost:", e)
        time.sleep(30)


def main():
    core.log("Railway: start, BASE =", BASE)
    t = threading.Thread(target=_autopost, daemon=True)
    t.start()
    tv = threading.Thread(target=_vkautopost, daemon=True)
    tv.start()
    runner.main()


if __name__ == "__main__":
    main()
