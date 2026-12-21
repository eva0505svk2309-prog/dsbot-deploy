"""
Command and button handlers for the Elders' House bot (English channel).
"""
import secrets
import os, json, datetime, secrets, sys, re
MINIAPP_URL = "https://domstareishin.ru/ds-sim-en/"
GLOSSARY_URL = "https://domstareishin.ru/dom-stareishin-glossary-en/"
LANDING_URL = "https://domstareishin.ru"
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard, giveaway, paywall

CFG = core.CFG
LEGAL = core.LEGAL

PARTNER_SHARE_PCT = 25

def partner_payout(uid, amount):
    """Credits the partner with 25%% of the referred user's payment."""
    try:
        s = core.load_state()
        rec = s.setdefault("partners", {}).get(str(uid))
        if not rec:
            return
        share = int(round(int(amount) * PARTNER_SHARE_PCT / 100.0))
        rec["earned"] = int(rec.get("earned", 0)) + share
        rec["referrals"] = int(rec.get("referrals", 0)) + 1
        rec["last_payout"] = datetime.datetime.now().isoformat()
        st = s.setdefault("stars", {})
        st["partner_share"] = int(st.get("partner_share", 0)) + share
        core.save_state(s)
        core.log("PARTNER PAYOUT:", uid, "+", share, "Stars")
    except Exception as e:
        core.log("ERR partner payout:", e)

def _partner_uid_by_code(code):
    s = core.load_state()
    for u, rec in s.get("partners", {}).items():
        if rec.get("code") == code:
            return u
    return None


def site():
    try:
        return json.load(open(os.path.join(BASE, "site.json"), encoding="utf-8"))
    except Exception:
        return {}

def rules_url():
    return site().get("rules") or site().get("url", "")

def t_start(uid, param):
    if param == "support":
        r = core.send_stars_invoice(uid, amount=25,
            title="Support the channel",
            description="Support the Elders' House: all materials are free, your help pays for the post-mortems and tools.",
            payload="support_en")
        if r.get("ok"):
            return "<b>The support invoice is on its way.</b>\n\n25 Stars go straight to the project. Thank you!"
        return "Could not open the invoice. Please try again later or write /paysupport."
    if param == "sim":
        from runner import send as _send
        _send(uid, "<b>The simulator — Elders' House</b>\n\nVirtual 100,000 points, real quotes, long/short, leverage up to 5x. A review after every closed trade.\n\nOpen it with the button below.", buttons=[{"text": "🎮 Open simulator", "web_app": {"url": MINIAPP_URL}}])
        return ""
    if param and param.startswith("sim_"):
        raw = param[4:]
        sym = raw.split("_")[0].upper() if "_" in raw else raw.upper()
        try: rp = raw.split("_")[1] if "_" in raw else "0"; result = -float(rp[1:]) if rp.startswith("m") else float(rp)
        except Exception: result = 0.0
        st = core.load_state()
        sims = st.setdefault("sim", {})
        a = sims.setdefault(str(uid), {"balance": 100000.0, "pos": None, "history": []})
        a.setdefault("history", []).append({"sym": sym, "source": "miniapp",
            "pnl": result, "received": datetime.datetime.now().isoformat()})
        core.save_state(st)
        return ("<b>Review received.</b>\n\n"
                f"Instrument: {sym}\nResult: {result:+.2f} points\n\n"
                "The full review is in the simulator. Thanks for working the trade.")
    if param and param.startswith("ref_"):
        code = param[4:]
        s = core.load_state()
        s.setdefault("refs", {}).setdefault(str(uid), code)
        # referral link: this user's payment is credited to the partner with this code
        partner_uid = _partner_uid_by_code(code)
        if partner_uid and str(partner_uid) != str(uid):
            s.setdefault("ref_partner", {})[str(uid)] = str(partner_uid)
            rec = s.setdefault("partners", {}).get(str(partner_uid))
            if rec:
                rec["issued"] = int(rec.get("issued", 0)) + 1
        core.save_state(s)
        if partner_uid and str(partner_uid) != str(uid):
            return ("You came through a partner link — a giveaway ticket was credited to the partner. "
                    "Welcome to the Elders' House — <b>@dom_stareishin_en</b>.")
        return "Thanks for following the link. Welcome to the Elders' House — <b>@dom_stareishin_en</b>."
    return ("<b>The Elders' House</b>\n\n"
            "A channel about AI tools and automation that actually work, and about discipline in trading.\n\n"
            "Here: post-mortems instead of news, reproducible examples, risk management without signals.\n\n"
            "Commands: /tools /stats /money /rules /buy /club /promo\n\n"
            "Channel: @dom_stareishin_en")

def t_stats(uid):
    s = core.load_state()
    p = s.get("participants", {})
    return ("<b>Giveaway statistics</b>\n\n"
            f"Participants: {len(p)}\n"
            f"Prize places: {len(s.get('winners', []))}\n"
            f"Boost winners: {len(s.get('boost_winners', []))}\n\n"
            "Draw — 7 January 2027, 20:00 MSK.\n\n"
            + LEGAL["disclaimer_short"])

def t_money(uid):
    u = site().get("checklist", "")
    out = ("<b>Money and limits</b>\n\n"
           "We do not issue trading signals and we do not promise returns. "
           "We cover discipline: risk per trade, leverage, stop loss, number of positions.\n\n"
           "The risk-management checklist (12 points) is free.")
    if u:
        out += "\n\n<a href=\"" + u + "\">Open the checklist</a>"
    return out + "\n\n" + LEGAL["no_income_promise"]

def t_rules():
    u = rules_url()
    if not u:
        return "The giveaway rules are temporarily unavailable. We will publish them soon."
    return ("<b>Giveaway rules</b>\n\n"
            f"{u}\n\n"
            "To take part: subscribe to @dom_stareishin_en and press the \u2705 Join button under the giveaway post. "
            "A bonus ticket comes from boosting the channel (voice).\n\n"
            "Draw — 7 January 2027, 20:00 MSK.\n\n"
            + LEGAL["disclaimer_short"])

def t_tools(uid):
    return ("<b>Project tools</b>\n\n"
            "\u2022 Trade simulator: virtual balance, real quotes, long/short, leverage up to 5x\n"
            "\u2022 Trade post-mortem: where you went wrong, why you lost, whether the leverage was right\n"
            "\u2022 Risk-management checklist: 12 points before every entry\n"
            "\u2022 Decision log: entry, stop, target and reasoning for each trade\n\n"
            + LEGAL["ai_disclosure"])

def t_buy(uid):
    return ("<b>Support the project</b>\n\n"
            "All materials are free. If you want to support the Elders' House, you can via Telegram Stars.\n\n"
            + LEGAL["disclaimer_aff"])

def t_club(uid):
    return ("<b>The project's private group</b>\n\n"
            "Inside: a simulator with real quotes and a virtual balance, a post-mortem after every trade, "
            "and materials that are not in the public channel.\n\n"
            "Entry is by promo code. Promo codes go to the giveaway winners.\n\n"
            "If you already have a code: send it with the command <code>/promo CODE</code>.\n\n"
            + LEGAL["disclaimer_short"])

def t_joinclub(uid):
    s = core.load_state()
    grants = s.get("club", {}).get(str(uid))
    # a paid private-room tariff keeps the access alive until it expires
    try:
        import paywall as _pw
        _rec = _pw.access(uid)
        if _rec:
            _t = _pw.tariff_by_id(_rec.get("tariff", "")) or {}
            grants = grants or ("Access to the project's private group: tariff \u201c%s\u201d" % _t.get("title", ""))
    except Exception as e:
        core.log("ERR joinclub room:", e)
    if isinstance(grants, str) and grants.startswith("room:"):
        grants = grants[5:]
    if not grants:
        return "Access to the private group is granted by promo code. Send your code with /promo CODE."
    link = site().get("group_invite", "") or ""
    out = ("<b>Access granted.</b>\n\n"
           f"Privileges: {grants}\n\n")
    if link:
        out += f'Link to the group: <a href="{link}">join</a>\n\n'
    else:
        out += "The group link will arrive from the bot.\n\n"
    return out + LEGAL["no_income_promise"]

# ---------------- Partner programme ----------------
ALPHABET_P = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

def _gen_partner_code(uid):
    body = "".join(secrets.choice(ALPHABET_P) for _ in range(5))
    return "PARTNER-" + body

def t_partner(uid):
    """Partner programme: 25%% of the referred user's spend + giveaway tickets."""
    s = core.load_state()
    p = s.setdefault("partners", {})
    k = str(uid)
    rec = p.get(k)
    if not rec:
        code = _gen_partner_code(uid)
        rec = {"code": code, "issued": 0, "used": 0, "earned": 0, "referrals": 0,
               "created": datetime.datetime.now().isoformat()}
        p[k] = rec
        s.setdefault("partner_conv", {})
        core.save_state(s)
    issued = int(rec.get("issued", 0))
    used = int(rec.get("used", 0))
    earned = int(rec.get("earned", 0))
    bot = site().get("bot", "https://t.me/dom_stareishin_en_ai")
    ref_link = bot + "?start=ref_" + rec["code"]
    out = ("<b>The Elders' House partner programme</b>\n\n"
           "Your link: " + ref_link + "\n"
           "Your personal promo code: <code>" + rec["code"] + "</code>\n\n"
           "<b>What you get:</b>\n"
           "• <b>25%% of the spend</b> of everyone who came through your link and supported the channel;\n"
           "• +1 giveaway ticket for every code activation;\n"
           "• a friend gets a 1-month pass to the private group "
           "(trade simulator on real quotes, post-mortems, materials).\n\n"
           f"Friends invited: {issued}.\n"
           f"Code activated: {used}.\n"
           f"Earned: {earned} Stars.\n\n"
           "How it works:\n"
           "• you publish the link in your own channel or send it to friends;\n"
           "• a friend opens the bot through your link — their payment is credited to you;\n"
           "• payouts are in Telegram Stars, on request in this bot.\n\n"
           + LEGAL["disclaimer_aff"] + "\n\n" + LEGAL["no_income_promise"])
    link = site().get("group_invite", "") or ""
    if link:
        out += "\nGroup link: <a href=\"" + link + "\">join</a>"
    return out


def partner_mark_used(code):
    """Marks a conversion for the partner code."""
    try:
        s = core.load_state()
        conv = s.setdefault("partner_conv", {})
        conv[str(code)] = int(conv.get(str(code), 0)) + 1
        for k, rec in s.setdefault("partners", {}).items():
            if rec.get("code") == code:
                rec["used"] = int(rec.get("used", 0)) + 1
                rec["issued"] = int(rec.get("issued", 0)) + 1
                break
        core.save_state(s)
    except Exception as e:
        core.log("ERR partner conv:", e)

PROMOS_FILE = os.path.join(BASE, "promos.json")

def _load_promos():
    try:
        return json.load(open(PROMOS_FILE, encoding="utf-8"))
    except Exception:
        return {}

def t_promo(uid, code):
    """Redeems a promo code. Partner codes are tracked for conversion counting."""
    code = (code or "").strip().upper()
    proms = _load_promos()
    p = proms.get(code)
    if not p:
        return "Promo code not found. Check the layout and try again."
    used = [str(x) for x in (p.get("used") or [])]
    total = int(p.get("total") or 1)
    if str(uid) in used:
        return "You have already activated this promo code. Your access is already open — use /joinclub."
    if len(used) >= total:
        return "This promo code has already been used up."
    used.append(str(uid))
    p["used"] = used
    p["used_by"] = str(uid)
    p["used_at"] = datetime.datetime.now().isoformat()
    proms[code] = p
    try:
        json.dump(proms, open(PROMOS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception as e:
        core.log("ERR promo save:", e)
    try:
        s = core.load_state()
        club = s.setdefault("club", {})
        club[str(uid)] = p.get("grants", "Access to the private group")
        core.save_state(s)
    except Exception as e:
        return "Promo code accepted, but access was not saved. Please send it to the bot again."
    # a promo code also opens the room: unlimited reviews for 31 days
    try:
        paywall.grant_promo_access(uid, p.get("grants", "Access to the private group"))
    except Exception as e:
        core.log("ERR promo room access:", e)
    if code.startswith("PARTNER-"):
        try:
            partner_mark_used(code)
        except Exception as e:
            core.log("ERR partner mark:", e)
    return ("Promo code accepted.\n\n<b>" + p.get("grants", "Access to the private group") + "</b>\n\n"
            "Send the command <code>/joinclub</code> to open your access.\n\n"
            + LEGAL["no_income_promise"])

def handle_callback(uid, data):
    """Inline buttons. Giveaway: public Telegram ID only."""
    if data == "join":
        r = giveaway.join(uid)
        if not r.get("ok"):
            return "Could not register your entry: " + r.get("reason", "")
        if r.get("new"):
            return ("<b>You are taking part in the giveaway.</b>\n\n"
                    "Tickets: " + str(r.get("tickets", 1)) + ". Friends via your link and channel boosts add more.\n\n"
                    "Draw — 7 January 2027, 20:00 MSK.\n\n"
                    + LEGAL["disclaimer_short"])
        return "You are already taking part. Tickets: " + str(r.get("tickets", 1)) + "."
    if data == "support":
        # A bot cannot message someone who has not started it yet, so send a
        # link button: /start=support in private opens the invoice.
        try:
            from runner import send as _send
            _send(uid, "<b>Support the Elders' House</b>\n\n"
                       "Tap the button below to open a 25 Stars invoice. "
                       "All project materials are free — your support pays for "
                       "the post-mortems and the tools.",
                   buttons=[{"text": "⭐ Support — 25 Stars",
                             "url": "https://t.me/dom_stareishin_en_ai?start=support"}])
        except Exception as e:
            core.log("ERR support link:", e)
        return None
    if data.startswith("room_buy:"):
        tid = data.split(":", 1)[1]
        t = paywall.tariff_by_id(tid)
        if not t:
            return "Unknown tariff. Send /room for the list."
        r = paywall.send_invoice(uid, tid, "en")
        if r.get("ok"):
            return ("<b>Invoice sent.</b>\n\nTariff: %s — %d Stars, access for %d h.\n\n"
                    "After payment the access opens automatically, status — /myroom.\n\n"
                    % (t.get("title_en", t["title"]), t["stars"], t["hours"])
                    + LEGAL.get("disclaimer_short", ""))
        return "Could not open the invoice. Please try again later."
    if data == "prizes":
        return giveaway.prize_text()
    if data == "rules":
        return t_rules()
    if data == "glossary":
        return t_glossary()
    return None

def t_glossary():
    """Glossary of terms for beginners."""
    return ("<b>Trader's glossary</b>\n\n"
            "Every term we use in the \u201cConcept explained\u201d rubric \u2014 in plain language.\n\n"
            "Margin, leverage, liquidation, stop loss, take profit, funding, perpetuals, spot, "
            "open interest, liquidations, support and resistance, volatility, ROI and PnL.\n\n"
            "The 5% risk frame, the 24-hour time exit, pullback, reversal, price movement versus "
            "the result on a position, short squeeze.\n\n"
            "A new explanation of one term \u2014 every day in the channel.\n\n"
            f"Open the glossary: {GLOSSARY_URL}")


def t_terms():
    """Terms of use and payment."""
    return ("<b>Terms of use and payment</b>\n\n"
            "1. Elders' House is an educational project about risk management in trading. Materials are "
            "informational and educational and are not investment advice.\n"
            "2. The project is not a broker, dealer or investment adviser and provides no investment services.\n"
            "3. Access to the private room is paid for with Telegram Stars. The price is fixed at the moment "
            "of payment and the access period is stated in the tariff. Access is granted automatically after "
            "payment and is removed when it expires.\n"
            "4. Refunds: if access is cancelled before the paid period expires, the unused part is refunded "
            "under the Telegram rules for digital goods (Stars).\n"
            "5. Trading involves the risk of losing capital. Returns are not guaranteed: past results are "
            "not a public offer and do not promise future results.\n"
            "6. The project collects only public Telegram IDs of giveaway participants. "
            "No export or third-party sharing.\n\n"
            "Full terms: {L}\n\n"
            "Payment questions: /paysupport.").replace("{L}", LANDING_URL)

def t_paysupport():
    """Payment support."""
    return ("<b>Payment support</b>\n\n"
            "Stars were charged but access did not open — or you have a question about a tariff.\n\n"
            "• Check your status: /myroom — shows whether access is active and until when.\n"
            "• If the payment went through but there is no access — write here and we will check the Telegram receipt.\n"
            "• Refund questions follow the Telegram rules for digital goods (Stars).\n\n"
            "Eva — AI assistant of the Elders' House project. A human reviews every case.")


def t_roomtoken(uid):
    """Access token for the simulator mini app."""
    rec = paywall.access(uid)
    if not rec:
        return ("No active access. Send /room to see the tariffs, "
                "or /promo CODE if you have a promo code.")
    tok = paywall.mint_token(uid, rec)
    left = rec.get("reviews_left")
    per_day = rec.get("per_day", 0)
    line = ("Reviews: unlimited." if rec.get("unlimited")
            else "Reviews left: %s." % left)
    return ("<b>Access token</b>\n\n"
            "Copy it into the simulator (or open the simulator from this bot — "
            "the token is inserted automatically).\n\n"
            "<code>%s</code>\n\n%s\n"
            + (f"Not more than %s reviews per day.\n" % per_day if per_day else "")
            + "\n" + LEGAL.get("disclaimer_short", ""))


def sim_review_from_text(uid, text):
    """Trade review sent from the Mini App as text (tg.sendData).

    Format: "Review: LONG BTC 100.0000->105.0000 result 25.00 points, leverage 3x"
    If the format is not recognised the review is still stored, with a marker.
    """
    raw = (text or "").strip()
    s = core.load_state()
    sims = s.setdefault("sim", {})
    a = sims.setdefault(str(uid), {"balance": 100000.0, "pos": None, "history": []})
    rec = {"source": "miniapp", "raw": raw[:500], "received": datetime.datetime.now().isoformat()}
    m = re.search(r"(long|short)\s+([A-Za-z0-9]{2,15})\s+([0-9.]+)\s*[\u2192>\-]+\s*([0-9.]+).*?result\s+(-?[0-9.]+)\s+points.*?leverage\s+([0-9]+)x",
                  raw, flags=re.I | re.S)
    if m:
        rec.update({"side": m.group(1).lower(), "sym": m.group(2).upper(),
                    "entry": float(m.group(3)), "exit": float(m.group(4)),
                    "pnl": float(m.group(5)), "lev": int(m.group(6))})
    else:
        m2 = re.search(r"([A-Za-z0-9]{2,15})", raw)
        rec.update({"sym": (m2.group(1).upper() if m2 else "\u2014"), "parsed": False})
    rec.setdefault("pnl", 0.0)
    a.setdefault("history", []).append(rec)
    core.save_state(s)
    if rec.get("parsed") is False:
        return ("<b>Review received.</b>\n\n"
                "Instrument: " + str(rec.get("sym")) + "\n"
                "The trade result is recorded in the simulator.\n\n"
                "The full review is in the simulator.")
    return ("<b>Review received.</b>\n\n"
            f"Instrument: {rec['sym']}\n"
            f"Side: {'long' if rec['side'] == 'long' else 'short'}\n"
            f"Entry: {rec['entry']:.4f} \u2192 exit: {rec['exit']:.4f}\n"
            f"Leverage: {rec['lev']}x\n"
            f"Result: {rec['pnl']:+.2f} points\n\n"
            "The full review is in the simulator. Thanks for working the trade.")



def handle(uid, text):
    t = (text or "").strip()
    tl = t.lower()
    if tl.startswith("/start"):
        return t_start(uid, t.split(None, 1)[1] if " " in t else "")
    if tl.startswith("/help"):
        return t_start(uid, "")
    if tl.startswith("/tools"):
        return t_tools(uid)
    if tl.startswith("/aff"):
        return t_buy(uid)
    if tl.startswith("/partner"):
        return t_partner(uid)
    if tl.startswith("/stats"):
        return t_stats(uid)
    if tl.startswith("/money"):
        return t_money(uid)
    if tl.startswith("/rules"):
        return t_rules()
    if tl.startswith("/glossary"):
        return t_glossary()
    if tl.startswith("/terms"):
        return t_terms()
    if tl.startswith("/paysupport"):
        return t_paysupport()
    if tl.startswith("/buy"):
        return t_buy(uid)
    if tl.startswith("/myroom"):
        return paywall.status_text(uid, "en")
    if tl.startswith("/roomtoken"):
        return t_roomtoken(uid)
    if tl.startswith("/room"):
        parts = t.split(None, 2)
        sub = parts[1].strip().lower() if len(parts) > 1 else ""
        if sub in ("status", "статус"):
            return paywall.status_text(uid, "en")
        if sub in ("extend", "продлить"):
            return paywall.status_text(uid, "en")
        if sub and paywall.tariff_by_id(sub):
            r = paywall.send_invoice(uid, sub, "en")
            if r.get("ok"):
                t = paywall.tariff_by_id(sub)
                return ("<b>Invoice sent.</b>\n\nTariff: %s — %d Stars, access for %d h.\n\n"
                        "After payment the access opens automatically, status — /myroom.\n\n"
                        % (t.get("title_en", t["title"]), t["stars"], t["hours"])
                        + LEGAL.get("disclaimer_short", ""))
            return "Could not open the invoice. Please try again later."
        return paywall.tariffs_text("en")
    if tl.startswith("/club"):
        return t_club(uid)
    if tl.startswith("/joinclub"):
        return t_joinclub(uid)
    if tl.startswith("simulator review") or tl.startswith("review of the simulator") or tl.startswith("review:") or tl.startswith("разбор тренажёра") or tl.startswith("разбор тренажера"):
        return sim_review_from_text(uid, t)
    if tl.startswith("/sim"):
        args = tl[4:].strip()
        if not args:
            from runner import send as _send
            _send(uid, ("<b>The simulator — Elders' House</b>\n\n"
                        "Virtual balance 100,000 points, real quotes, long/short, leverage up to 5x.\n"
                        "After closing a position you get a review of the trade.\n\n"
                        "Open the simulator with the button below."),
                  buttons=[{"text": "🎮 Open simulator", "web_app": {"url": MINIAPP_URL}}])
            return ""
        import sim
        return sim.handle(uid, args)
    if tl.startswith("/promo"):
        parts = t.split(None, 1)
        return t_promo(uid, parts[1] if len(parts) > 1 else "")
    return "Unknown command. List: /tools /stats /money /rules /glossary /club"
