"""
Розыгрыш в проекте закрыт. Модуль оставлен как заглушка: команда /join
возвращает закрытую регистрацию, данные не собираются.
"""
import os, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)

def window_state():
    return False, "Регистрация закрыта."

def join(uid):
    return {"ok": False, "reason": "Регистрация закрыта."}

def prize_text():
    return "<b>Призы</b>\n\nПризы объявляются в канале."
