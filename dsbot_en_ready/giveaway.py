"""
The registration in the project is closed. The module stays as a stub: /join returns
a closed registration and no data is collected.
"""
import os, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)

def window_state():
    return False, "Registration is closed."

def join(uid):
    return {"ok": False, "reason": "Registration is closed."}

def prize_text():
    return "<b>Prizes</b>\n\nPrizes are announced in the channel."
