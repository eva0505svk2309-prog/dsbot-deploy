"""
Публикация в сообщество ВКонтакте от имени «Дом старейшин».

Правила Mira: только собственные ресурсы, не более 1 поста в сутки на площадку.
Токен и ID сообщества читаются из окружения:
  VK_TOKEN    - ключ доступа сообщества (создаётся в Управление -> Работа с API)
  VK_GROUP_ID - числовой ID сообщества (положительный) или clubXXXX
"""
import os, json, time, re, urllib.request, urllib.parse, urllib.error

API = "https://api.vk.com/method/"
V = "5.199"

def _token():
    return os.environ.get("VK_TOKEN", "").strip()

def _group():
    g = os.environ.get("VK_GROUP_ID", "").strip()
    if not g:
        return None
    g = g.lstrip("-")
    if g.startswith("club"):
        g = g[4:]
    try:
        return str(int(g))
    except ValueError:
        return None

def _call(method, params, timeout=45):
    """Один вызов VK API. Возвращает (ok, payload)."""
    tok = _token()
    if not tok:
        return False, {"error_code": 100, "error_msg": "VK_TOKEN не задан в окружении"}
    p = {"access_token": tok, "v": V}
    p.update({k: v for k, v in params.items() if v is not None})
    url = API + method + "?" + urllib.parse.urlencode(p)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return False, {"error_code": e.code, "error_msg": e.read().decode("utf-8", "replace")[:300]}
    except Exception as e:
        return False, {"error_code": -1, "error_msg": str(e)[:300]}
    if "error" in data:
        return False, data["error"]
    return True, data.get("response")

def check_token():
    """Проверка токена: возвращает (ok, сообщение, данные сообщества)."""
    if not _token():
        return False, "VK_TOKEN не задан", {}
    gid = _group()
    if not gid:
        return False, "VK_GROUP_ID не задан или не разобран", {}
    ok, res = _call("groups.getById", {"group_id": gid, "fields": "name,screen_name,description"})
    if not ok:
        return False, "Ошибка VK: %s (код %s)" % (res.get("error_msg"), res.get("error_code")), {}
    groups = res.get("groups") if isinstance(res, dict) else res
    if isinstance(groups, list) and groups:
        g = groups[0]
        return True, "Токен рабочий. Сообщество: «%s», короткое имя: %s" % (
            g.get("name", "?"), g.get("screen_name", "?")), g
    return False, "Сообщество не найдено или токен не имеет к нему доступа", {}

def _vk_links(s):
    """Telegram-ссылки -> VK [|label|url]. Без регулярок: разбор по частям,
    чтобы не споткнуться на '|' внутри текста."""
    out = []
    i = 0
    while True:
        j = s.find("[", i)
        if j < 0:
            out.append(s[i:])
            break
        out.append(s[i:j])
        k = s.find("]", j)
        if k < 0:
            out.append(s[j:])
            break
        inner = s[j + 1:k]
        parts = inner.split("|")
        if len(parts) == 3:
            kind, label, url = parts
            if kind in ("#alias", "alias"):
                out.append("[|" + label.strip() + "|" + url.strip() + "]")
            else:
                out.append(s[j:k + 1])
        elif len(parts) == 2 and "|" in parts[0]:
            out.append(s[j:k + 1])
        else:
            out.append(s[j:k + 1])
        i = k + 1
    return "".join(out)


def to_vk_text(text):
    """Telegram-разметка -> текст VK.
    VK не понимает HTML-теги: <b>XAU</b> выводился на стене как есть.
    Теги снимаем, ссылки Telegram приводим к формату VK [|label|url].
    """
    if not text:
        return ""
    s = text
    # <a href="url">text</a> -> [|text|url]
    s = re.sub(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>',
               lambda m: "[|" + m.group(2) + "|" + m.group(1) + "]", s, flags=re.S)
    s = _vk_links(s)
    # снимаем прочие теги, сохраняя содержимое
    s = re.sub(r"</?(b|i|s|u|code|pre)(\s[^>]*)?>", "", s)
    return s


def _upload_photos(token, paths):
    """Загрузка фото на стену. Возвращает список attachment-строк."""
    gid = _group()
    out = []
    for path in paths:
        if not os.path.exists(path):
            continue
        ok, res = _call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
        if not ok:
            continue
        up = res.get("upload_url") if isinstance(res, dict) else None
        if not up:
            continue
        try:
            boundary = "----DSBVK" + str(int(time.time()))
            fname = os.path.basename(path)
            ctype = "image/jpeg" if fname.lower().endswith((".jpg", ".jpeg")) else "image/png"
            body = b""
            body += ("--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"%s\"\r\n"
                     "Content-Type: %s\r\n\r\n" % (boundary, fname, ctype)).encode()
            body += open(path, "rb").read() + b"\r\n"
            body += ("--%s--\r\n" % boundary).encode()
            req = urllib.request.Request(up, data=body,
                                         headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
            with urllib.request.urlopen(req, timeout=90) as r:
                updata = json.loads(r.read().decode("utf-8", "replace"))
            ok2, res2 = _call("photos.saveMessagesPhoto",
                              {"group_id": gid, "photo": updata.get("photo"),
                               "server": updata.get("server"), "hash": updata.get("hash")}, timeout=60)
            if ok2 and isinstance(res2, list) and res2:
                pid = res2[0].get("id")
                owner = res2[0].get("owner_id") or (-int(gid) if str(gid).isdigit() else gid)
                # VK ждёт вложение в формате photo<owner>_<id>, а не голый id
                if pid is not None:
                    out.append("photo%s_%s" % (owner, pid))
        except Exception:
            continue
    return out

def post(text, photos=None, dry_run=False):
    """Публикация записи на стену сообщества.
    Возвращает (ok, результат). При dry_run ничего не отправляет."""
    gid = _group()
    if not gid:
        return False, {"error_msg": "VK_GROUP_ID не задан"}
    if not _token():
        return False, {"error_msg": "VK_TOKEN не задан"}
    if dry_run:
        return True, {"dry_run": True, "chars": len(text or ""), "photos": len(photos or [])}
    try:
        import links as dslinks
        text = dslinks.append(text, html=False)
    except Exception:
        pass
    params = {"owner_id": -int(gid), "message": to_vk_text(text)}
    if photos:
        ids = _upload_photos(_token(), photos)
        if ids:
            params["attachments"] = ",".join(str(i) for i in ids)
    ok, res = _call("wall.post", params, timeout=60)
    return ok, res

def edit_post(post_id, text=None, photos=None):
    """Редактирование уже опубликованного поста на стене (без новой публикации)."""
    gid = _group()
    if not gid:
        return False, {"error_msg": "VK_GROUP_ID ne zadan"}
    if not _token():
        return False, {"error_msg": "VK_TOKEN ne zadan"}
    params = {"owner_id": -int(gid), "post_id": post_id}
    if text is not None:
        params["message"] = to_vk_text(text)
    if photos:
        ids = _upload_photos(_token(), photos)
        if ids:
            params["attachments"] = ",".join(str(i) for i in ids)
    return _call("wall.edit", params, timeout=60)


def stats():
    """Краткая статистика сообщества: подписчики и посты за неделю."""
    gid = _group()
    if not gid:
        return False, {"error_msg": "VK_GROUP_ID не задан"}
    ok, res = _call("groups.getById", {"group_id": gid, "fields": "members_count,activity,screen_name"})
    if not ok:
        return False, res
    out = {}
    groups = res.get("groups") if isinstance(res, dict) else res
    if isinstance(groups, list) and groups:
        g = groups[0]
        out["name"] = g.get("name")
        out["screen_name"] = g.get("screen_name")
        out["members"] = g.get("members_count")
        out["activity"] = g.get("activity")
    ok2, res2 = _call("wall.get", {"owner_id": -int(gid), "count": 20})
    if not ok2 and isinstance(res2, dict) and res2.get("error_code") == 27:
        out["wall_note"] = "wall.get недоступен с токеном сообщества (нужен токен пользователя)"
    if ok2 and isinstance(res2, dict):
        items = res2.get("items", [])
        out["posts_total"] = res2.get("total_count", len(items))
        out["posts_fetched"] = len(items)
        out["views_total"] = sum(int(i.get("views", {}).get("count", 0)) for i in items)
    return True, out

def detect_groups():
    """Определяет ID сообществ, доступных токену, без заранее заданного VK_GROUP_ID.
    Возвращает (ok, список {"id":..., "name":..., "screen_name":...})."""
    if not _token():
        return False, []
    ok, res = _call("groups.getById", {"fields": "name,screen_name,members_count"}, timeout=45)
    out = []
    if ok and isinstance(res, list):
        for g in res:
            out.append({"id": str(g.get("id")), "name": g.get("name"),
                        "screen_name": g.get("screen_name"),
                        "members": g.get("members_count")})
        return True, out
    # запасной путь: стены, доступные токену
    ok2, res2 = _call("wall.get", {"count": 1}, timeout=45)
    if ok2 and isinstance(res2, dict):
        for i in res2.get("items", []):
            gid = abs(int(i.get("owner_id", 0)))
            if gid:
                out.append({"id": str(gid), "name": None, "screen_name": None})
        if out:
            return True, out
    return False, out

if __name__ == "__main__":
    ok, msg, data = check_token()
    print("OK" if ok else "FAIL", msg)
