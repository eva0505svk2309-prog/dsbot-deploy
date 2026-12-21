"""
Обработчики команд и кнопок бота «Дом старейшин».
"""
import secrets
import re
MINIAPP_URL = "https://domstareishin.ru/ds-sim/"
GLOSSARY_URL = "https://domstareishin.ru/dom-stareishin-glossary/"
LANDING_URL = "https://domstareishin.ru"
import os, json, datetime, datetime, urllib.request, urllib.parse, sys
BASE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, BASE)
import core, guard, giveaway, sim, paywall
import waltref as wref

CFG = core.CFG
LEGAL = core.LEGAL
PROMOS = json.load(open(os.path.join(BASE, "promos.json"), encoding="utf-8"))

PARTNER_SHARE_PCT = 30

def partner_payout(uid, amount):
    """Начисляет партнёру 30% от оплаты приглашённого им пользователя."""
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
    return site().get("url", "")

def _promo_total(p):
    """Лимит применений кода. Старый формат (used_by) — один раз."""
    if "total" in p:
        return int(p.get("total") or 1)
    return 1

def _promo_used(p):
    """Список uid, уже активировавших код."""
    if isinstance(p.get("used"), list):
        return [str(x) for x in p["used"]]
    if p.get("used_by"):
        return [str(p["used_by"])]
    return []

def t_promo(uid, code):
    """Активация промокода. Пишет доступ в state['club'] — иначе группа не открывается."""
    code = (code or "").strip().upper()
    p = PROMOS.get(code)
    if not p:
        return "Промокод не найден. Проверьте раскладку и попробуйте ещё раз."
    used = _promo_used(p)
    total = _promo_total(p)
    if str(uid) in used:
        return "Вы уже активировали этот промокод. Доступ уже открыт — команда /joinclub."
    if len(used) >= total:
        return "Этот промокод уже использован."
    used.append(str(uid))
    p["used"] = used
    p["used_by"] = str(uid)
    p["used_at"] = datetime.datetime.now().isoformat()
    PROMOS[code] = p
    json.dump(PROMOS, open(os.path.join(BASE, "promos.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:
        s = core.load_state()
        club = s.setdefault("club", {})
        club[str(uid)] = p.get("grants", "Доступ в закрытую группу проекта")
        core.save_state(s)
    except Exception as e:
        return "Промокод принят, но доступ не записался. Напишите боту ещё раз."
    # промокод открывает и комнату: безлимит разборов на 31 день
    try:
        paywall.grant_promo_access(uid, p.get("grants", "Доступ в закрытую группу проекта"))
    except Exception as e:
        core.log("ERR promo room access:", e)
    try:
        if code.startswith("PARTNER-"):
            partner_mark_used(code)
    except Exception as e:
        core.log("ERR partner mark:", e)
    return (f"Промокод принят.\n\n<b>{p['grants']}</b>\n\n"
            "Отправьте команду <code>/joinclub</code>, чтобы открыть доступ.\n\n"
            + LEGAL["no_income_promise"])

def t_joinclub(uid):
    s = core.load_state()
    grants = s.get("club", {}).get(str(uid))
    if not grants:
        return "Доступ к закрытой группе выдаётся по промокоду. Отправьте ваш промокод командой /promo КОД."
    link = site().get("group_invite", "") or ""
    out = ("<b>Доступ открыт.</b>\n\n"
           f"Привилегии: {grants}\n\n")
    if link:
        out += f'Ссылка на вход в группу: <a href="{link}">войти</a>\n\n'
    else:
        out += "Ссылка на вход в группу придёт от бота.\n\n"
    return out + LEGAL["no_income_promise"]

def t_club(uid):
    return ("<b>Закрытая группа проекта</b>\n\n"
            "Внутри: тренажёр с реальными котировками и виртуальным балансом, "
            "разбор каждой сделки, материалы, которых нет в открытом канале.\n\n"
            "Вход — по промокоду. Промокод выдаётся победителям розыгрыша.\n\n"
            "Если вы уже получили промокод: отправьте его командой <code>/promo КОД</code>.\n\n"
            + LEGAL["disclaimer_short"])


def t_room(uid):
    """Тарифы приватной комнаты."""
    return paywall.tariffs_text()

def t_myroom(uid):
    """Текущий доступ в приватную комнату."""
    return paywall.status_text(uid)


def t_roomtoken(uid):
    """Токен доступа для мини-приложения тренажёра."""
    rec = paywall.access(uid)
    if not rec:
        return ("Активного доступа нет. Отправьте /room — там тарифы, "
                "или /promo КОД, если у вас промокод.")
    tok = paywall.mint_token(uid, rec)
    left = rec.get("reviews_left")
    per_day = rec.get("per_day", 0)
    line = ("Разборы: без ограничения." if rec.get("unlimited")
            else f"Осталось разборов: {left}.")
    return ("<b>Токен доступа</b>\n\n"
            f"Скопируйте его в тренажёр (или откройте тренажёр из этого бота — "
            "тогда токен подставится сам).\n\n"
            f"<code>{tok}</code>\n\n"
            f"{line}\n"
            + (f"Не больше {per_day} разборов в сутки.\n" if per_day else "")
            + "\n" + LEGAL.get("disclaimer_short", ""))

def t_room_buy(uid, tariff_id):
    """Выставляет счёт на оплату тарифа комнаты."""
    t = paywall.tariff_by_id(tariff_id)
    if not t:
        return "Такого тарифа нет. Отправьте /room — там список."
    r = paywall.send_invoice(uid, tariff_id)
    if r.get("ok"):
        return ("<b>Счёт выставлен.</b>\n\n"
                "Тариф: %s — %d Stars, доступ на %d ч.\n\n"
                "После оплаты доступ откроется автоматически, статус — /myroom, "
                "токен для тренажёра — /roomtoken.\n\n"
                % (t["title"], t["stars"], t["hours"])
                + LEGAL.get("disclaimer_short", ""))
    return "Не удалось открыть платёжный лист. Попробуйте позже или напишите /paysupport."

def t_rules():
    u = rules_url()
    if not u:
        return "Правила розыгрыша временно недоступны. Скоро выложим."
    return ("<b>Правила розыгрыша</b>\n\n"
            f"{u}\n\n"
            "Условие участия — подписка на канал @dom_stareishin и нажатие кнопки «Участвовать» под конкурсным постом. "
            "Бонусный билет — буст канала (голос).\n\n"
            "Итоги — 7 января 2027.\n\n"
            + LEGAL["disclaimer_short"])

def t_start(uid, param):
    if param == "support":
        r = core.send_stars_invoice(uid, amount=25,
            title="Поддержка канала",
            description="Поддержать «Дом старейшин»: все материалы бесплатны, ваша помощь оплачивает разборы и инструменты.",
            payload="support_ru")
        if r.get("ok"):
            return "<b>Счёт на поддержку отправлен.</b>\n\n25 Stars — оплата идёт прямо проекту. Спасибо!"
        return "Не удалось открыть счёт. Попробуйте позже или напишите /paysupport."
    if param == "sim":
        from runner import send as _send
        _send(uid, "<b>Тренажёр «Дом старейшин»</b>\n\nВиртуальные 100 000 баллов, реальные котировки, лонг/шорт, плечо до 5x. После закрытия — разбор сделки.\n\nОткрыть тренажёр кнопкой ниже.", buttons=[{"text": "🎮 Открыть тренажёр", "web_app": {"url": MINIAPP_URL}}, wref.button()])
        return ""
    if param and param.startswith("sim_"):
        # разбор сделки из Mini App: sim_SYM_RESULT(напр. sim_BTC_-12.34)
        raw = param[4:]
        sym = raw.split("_")[0].upper() if "_" in raw else raw.upper()
        try:
            rp = raw.split("_")[1] if "_" in raw else "0"; result = -float(rp[1:]) if rp.startswith("m") else float(rp)
        except Exception:
            result = 0.0
        s = core.load_state()
        sims = s.setdefault("sim", {})
        a = sims.setdefault(str(uid), {"balance": 100000.0, "pos": None, "history": []})
        a.setdefault("history", []).append({
            "sym": sym, "source": "miniapp", "pnl": result,
            "received": datetime.datetime.now().isoformat()})
        core.save_state(s)
        return ("<b>Разбор принят.</b>\n\n"
                f"Инструмент: {sym}\n"
                f"Результат: {result:+.2f} баллов\n\n"
                "Подробный разбор — в тренажёре. Спасибо, что отработали сделку.")

    if param and param.startswith("ref_"):
        code = param[4:]
        s = core.load_state()
        s.setdefault("refs", {}).setdefault(str(uid), code)
        # реферальная привязка: оплата этого пользователя идёт партнёру с этим кодом
        partner_uid = _partner_uid_by_code(code)
        if partner_uid and str(partner_uid) != str(uid):
            s.setdefault("ref_partner", {})[str(uid)] = str(partner_uid)
            rec = s.setdefault("partners", {}).get(str(partner_uid))
            if rec:
                rec["issued"] = int(rec.get("issued", 0)) + 1
        core.save_state(s)
        if partner_uid and str(partner_uid) != str(uid):
            return ("Вы пришли по партнёрской ссылке — билет в розыгрыш засчитан партнёру. "
                    "Добро пожаловать в «Дом старейшин» — <b>@dom_stareishin</b>.")
        return "Спасибо за переход по ссылке. Добро пожаловать в «Дом старейшин» — <b>@dom_stareishin</b>."
    return ("<b>Дом старейшин</b>\n\n"
            "Канал об ИИ-инструментах и автоматизации, которые реально работают, "
            "и о дисциплине в трейдинге.\n\n"
            "Здесь: разборы вместо новостей, воспроизводимые примеры, риск-менеджмент без сигналов.\n\n"
            "Команды: /tools /aff /stats /money /rules /buy /club /promo /sim\n\n"
            "Канал: @dom_stareishin\n\n"
            "<b>Торгуйте в Walt вместе с ИИ-ассистентом</b>\n"
            "Подключите ассистента: главный экран Walt → «Connect AI agent» → выберите Mira.\n"
            + wref.WALT_REF_DISCLOSURE + "\n"
            + wref.line())

def t_stats(uid):
    s = core.load_state()
    p = s.get("participants", {})
    return ("<b>Статистика розыгрыша</b>\n\n"
            f"Участников: {len(p)}\n"
            f"Призёров мест: {len(s.get('winners', []))}\n"
            f"Победителей за буст: {len(s.get('boost_winners', []))}\n\n"
            "Итоги — 7 января 2027, 20:00 МСК.\n\n"
            + LEGAL["disclaimer_short"])

def t_money(uid):
    return ("<b>Деньги и лимиты</b>\n\n"
            "Мы не даём торговых сигналов и не обещаем доходность. "
            "Мы разбираем дисциплину: риск на сделку, плечо, стоп, число позиций.\n\n"
            "Чек-лист риск-менеджмента (12 пунктов) — бесплатно, по ссылке в закреплённом сообщении.\n\n"
            + LEGAL["no_income_promise"])

def t_tools(uid):
    return ("<b>Инструменты проекта</b>\n\n"
            "• Тренажёр сделки: виртуальный баланс, реальные котировки, лонг/шорт, плечо до 5x — команда /sim\n"
            "• Разбор сделки: где ошибся, почему проиграл, правильно ли подобрал плечо\n"
            "• Чек-лист риск-менеджмента: 12 пунктов перед каждой сделкой\n"
            "• Журнал решений: вход, стоп, цель и обоснование по каждой сделке\n\n"
            + "\n\n<b>Торгуйте в Walt вместе с ассистентом</b>\n"
            + wref.WALT_REF_DISCLOSURE + "\n"
            + wref.line() + "\n\n"
            + LEGAL["ai_disclosure"])

def t_buy(uid):
    return ("<b>Поддержать проект</b>\n\n"
            "Все материалы бесплатны. Если хотите поддержать «Дом старейшин» — счёт через Telegram Stars.\n\n"
            + LEGAL["disclaimer_aff"])

# ---------------- Партнёрская программа ----------------
ALPHABET_P = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

def _gen_partner_code(uid):
    body = "".join(secrets.choice(ALPHABET_P) for _ in range(5))
    return "PARTNER-" + body

def t_partner(uid):
    """Партнёрская программа: 30% от трат приглашённых + билеты в розыгрыш."""
    s = core.load_state()
    p = s.setdefault("partners", {})
    k = str(uid)
    rec = p.get(k)
    if not rec:
        code = _gen_partner_code(uid)
        try:
            pp = os.path.join(BASE, "promos.json")
            PROMOS = json.load(open(pp, encoding="utf-8"))
            PROMOS[code] = {"grants": "Вход в закрытую группу проекта (1 месяц) по партнёрской программе",
                            "total": 20, "used": [], "note": "партнёрский код"}
            json.dump(PROMOS, open(pp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception as e:
            core.log("ERR partner code:", e)
        rec = {"code": code, "issued": 0, "used": 0, "earned": 0, "referrals": 0,
               "created": datetime.datetime.now().isoformat()}
        p[k] = rec
        s.setdefault("partner_conv", {})
        core.save_state(s)
    issued = int(rec.get("issued", 0))
    used = int(rec.get("used", 0))
    earned = int(rec.get("earned", 0))
    bot = site().get("bot", "https://t.me/dom_stareishin_ai")
    ref_link = bot + "?start=ref_" + rec["code"]
    out = ("<b>Партнёрская программа «Дом старейшин»</b>\n\n"
           "Ваша ссылка: " + ref_link + "\n"
           "Ваш личный промокод: <code>" + rec["code"] + "</code>\n\n"
           "<b>Что вы получаете:</b>\n"
           "• <b>30% от трат</b> каждого, кто пришёл по вашей ссылке и поддержал канал;\n"
           "• +1 билет в розыгрыш за каждого активировавшего код;\n"
           "• друг по вашей ссылке получает месяц доступа в закрытую группу проекта "
           "(тренажёр сделки на реальных котировках, разборы, материалы).\n\n"
           f"Приглашено друзей: {issued}.\n"
           f"Активировали код: {used}.\n"
           f"Заработано: {earned} Stars.\n\n"
           "Как это работает:\n"
           "• вы публикуете ссылку в своём канале или присылаете её знакомым;\n"
           "• друг открывает бота по вашей ссылке — его оплата засчитывается вам;\n"
           "• выплаты — в Telegram Stars, по запросу в этом боте.\n\n"
           + LEGAL["disclaimer_aff"] + "\n\n" + LEGAL["no_income_promise"])
    link = site().get("group_invite", "") or ""
    if link:
        out += "\nСсылка на группу: <a href=\"" + link + "\">войти</a>"
    return out


def partner_mark_used(code):
    """Отмечает конверсию по партнёрскому коду."""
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

def handle_callback(uid, data):
    """Обработка inline-кнопок. Розыгрыш: только публичный Telegram ID."""
    if data == "join":
        r = giveaway.join(uid)
        if not r.get("ok"):
            return "Не удалось принять участие: " + r.get("reason", "")
        if r.get("new"):
            return ("<b>Вы участвуете в розыгрыше.</b>\n\n"
                    "Билетов: " + str(r.get("tickets", 1)) + ". Друг по вашей ссылке и буст канала дают дополнительные.\n\n"
                    "Итоги — 7 января 2027, 20:00 МСК.\n\n"
                    + LEGAL["disclaimer_short"])
        return "Вы уже участвуете. Билетов: " + str(r.get("tickets", 1)) + "."
    if data == "support":
        # Бот не может написать человеку первым, пока тот его не запустил.
        # Поэтому отдаём кнопку-ссылку в личку: там /start=support выставит счёт.
        try:
            from runner import send as _send
            _send(uid, "<b>Поддержать «Дом старейшин»</b>\n\n"
                       "Нажмите кнопку ниже — откроется счёт на 25 Stars. "
                       "Все материалы проекта бесплатны, ваша помощь оплачивает "
                       "разборы сделок и инструменты.",
                   buttons=[{"text": "⭐ Поддержать — 25 Stars",
                             "url": "https://t.me/dom_stareishin_ai?start=support"}])
        except Exception as e:
            core.log("ERR support link:", e)
        return None
    if data == "prizes":
        return giveaway.prize_text()
    if data.startswith("room_buy:"):
        return t_room_buy(uid, data.split(":", 1)[1])
    if data == "rules":
        return t_rules()
    if data == "glossary":
        return t_glossary()
    return None


def t_glossary():
    """Глоссарий терминов для новичков."""
    return ("<b>Глоссарий трейдера</b>\n\n"
            "Все термины, которые мы разбираем в рубрике «Разбор понятий», — простым языком.\n\n"
            "Маржа, плечо, ликвидация, стоп-лосс, тейк-профит, фандинг, перпетуалы, спот, "
            "открытый интерес, ликвидации, поддержка и сопротивление, волатильность, ROI и PnL.\n\n"
            "Риск-рамка 5% депозита, выход по времени (24 часа), откат, разворот, "
            "движение цены и результат по позиции, ликвидация шортов (шорт-сквиз).\n\n"
            "Новый разбор одного термина — каждый день в канале.\n\n"
            f"Открыть глоссарий: {GLOSSARY_URL}")

def t_terms():
    """Условия использования и оплаты."""
    return ("<b>Условия использования и оплаты</b>\n\n"
            "1. Проект «Дом старейшин» — образовательный проект о риск-менеджменте в трейдинге. "
            "Материалы носят информационно-образовательный характер и не являются инвестиционной рекомендацией.\n"
            "2. Проект не является брокером, дилером, инвестиционным консультантом и не оказывает инвестиционных услуг.\n"
            "3. Доступ в приватную комнату оплачивается Telegram Stars. Стоимость фиксируется на момент оплаты, "
            "срок доступа указан в тарифе. Доступ выдаётся автоматически после оплаты и снимается по истечении срока.\n"
            "4. Возврат средств: при отмене доступа до истечения оплаченного срока неиспользованная часть "
            "возвращается в порядке, установленном Telegram для цифровых товаров (Stars).\n"
            "5. Торговля связана с риском потери капитала. Доходность не гарантирована: прошлые результаты "
            "не являются публичной офертой и не обещают будущих результатов.\n"
            "6. Проект собирает только публичные Telegram ID участников розыгрыша. "
            "Выгрузка и передача третьим лицам не производится.\n\n"
            "Полный текст условий: {L}\n\n"
            "Претензии по оплате: /paysupport.").replace("{L}", LANDING_URL)

def t_paysupport():
    """Поддержка по оплате."""
    return ("<b>Поддержка по оплате</b>\n\n"
            "Списали Stars, а доступ не открылся — или есть вопрос по тарифу.\n\n"
            "• Проверьте статус: /myroom — покажет, есть ли доступ и до какого момента.\n"
            "• Если оплата прошла, а доступа нет — напишите сюда, разберёмся по выписке Telegram.\n"
            "• Вопросы по возврату — по правилам Telegram для цифровых товаров (Stars).\n\n"
            "Ева — ИИ-ассистент проекта «Дом старейшин». Разбор обращения проверяет человек.")


def sim_review_from_text(uid, text):
    """Разбор сделки, пришедший из Mini App текстом (tg.sendData).

    Формат: "Разбор тренажёра: LONG BTC 100.0000→105.0000 результат 25.00 баллов, плечо 3x"
    Если формат не распознан — пишем разбор с символьной пометкой, чтобы ничего не терялось.
    """
    raw = (text or "").strip()
    s = core.load_state()
    sims = s.setdefault("sim", {})
    a = sims.setdefault(str(uid), {"balance": 100000.0, "pos": None, "history": []})
    rec = {"source": "miniapp", "raw": raw[:500], "received": datetime.datetime.now().isoformat()}
    m = re.search(r"(long|short)\s+([A-Za-z0-9]{2,15})\s+([0-9.]+)\s*[→>\-]+\s*([0-9.]+).*?результат\s+(-?[0-9.]+)\s+баллов.*?плечо\s+([0-9]+)x",
                  raw, flags=re.I | re.S)
    if m:
        rec.update({"side": m.group(1).lower(), "sym": m.group(2).upper(),
                    "entry": float(m.group(3)), "exit": float(m.group(4)),
                    "pnl": float(m.group(5)), "lev": int(m.group(6))})
    else:
        m2 = re.search(r"([A-Za-z0-9]{2,15})", raw)
        rec.update({"sym": (m2.group(1).upper() if m2 else "—"), "parsed": False})
    rec.setdefault("pnl", 0.0)
    a.setdefault("history", []).append(rec)
    core.save_state(s)
    if rec.get("parsed") is False:
        return ("<b>Разбор принят.</b>\n\n"
                "Инструмент: " + str(rec.get("sym")) + "\n"
                "Результат сделки записан в тренажёре.\n\n"
                "Подробный разбор — в тренажёре.")
    return ("<b>Разбор принят.</b>\n\n"
            f"Инструмент: {rec['sym']}\n"
            f"Сторона: {rec['side'] == 'long' and 'лонг' or 'шорт'}\n"
            f"Вход: {rec['entry']:.4f} → выход: {rec['exit']:.4f}\n"
            f"Плечо: {rec['lev']}x\n"
            f"Результат: {rec['pnl']:+.2f} баллов\n\n"
            "Подробный разбор — в тренажёре. Спасибо, что отработали сделку.")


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
    if tl.startswith("/room"):
        return t_room(uid)
    if tl.startswith("/myroom"):
        return t_myroom(uid)
    if tl.startswith("/roomtoken"):
        return t_roomtoken(uid)
    if tl.startswith("/club"):
        return t_club(uid)
    if tl.startswith("/joinclub"):
        return t_joinclub(uid)
    if tl.startswith("/promo"):
        parts = t.split(None, 1)
        return t_promo(uid, parts[1] if len(parts) > 1 else "")
    if tl.startswith("разбор тренажёра") or tl.startswith("разбор тренажера"):
        return sim_review_from_text(uid, t)
    if tl.startswith("/sim"):
        args = tl[4:].strip()
        if not args:
            # открываем Mini App: кнопка доступна только в личном чате
            from runner import send as _send
            _send(uid, ("<b>Тренажёр «Дом старейшин»</b>\n\n"
                        "Виртуальный баланс 100 000 баллов, реальные котировки, лонг/шорт, плечо до 5x.\n"
                        "После закрытия позиции — разбор сделки.\n\n"
                        "Откройте тренажёр кнопкой ниже."),
                  buttons=[{"text": "🎮 Открыть тренажёр", "web_app": {"url": MINIAPP_URL}}])
            return ""
        return sim.handle(uid, args)
    return "Неизвестная команда. Список: /tools /stats /money /rules /terms /paysupport /club /promo /room /myroom /roomtoken /sim /glossary"
