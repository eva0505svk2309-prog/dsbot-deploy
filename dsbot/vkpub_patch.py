"""Patč dlja zagruzki fotografij v VK: pravilnyj owner_id i zvetnyj log.

VKLady v stenu sohranayutsya kak photo<owner_id>_<id>, gde owner_id
soobščestva otricatelnyj (-244189077). Ranee kod bral owner_id iz otveta
API, a esli tam vozvraщalsya položitelnyj ID — vklad ne prikreplyalsya,
i post uxodil pustym. Teper owner_id vsegda -<group_id>, plus zapis v log
kazhdoi shagi, čtoby bylo vidno, gde imenno obryv.
"""
import os, sys, json, time, urllib.request, urllib.error

def _say(msg):
    try:
        sys.stdout.write("[vk-photo] %s\n" % msg)
        sys.stdout.flush()
    except Exception:
        pass


def _upload_photos(token, paths):
    gid = mod_group()
    out = []
    for path in paths:
        if not path or not os.path.exists(path):
            _say("net fayla: %s" % path)
            continue
        ok, res = call("photos.getMessagesUploadServer", {"group_id": gid}, timeout=45)
        if not ok:
            _say("getMessagesUploadServer ne udalsya: %s" % json.dumps(res, ensure_ascii=False)[:200])
            continue
        up = res.get("upload_url") if isinstance(res, dict) else None
        if not up:
            _say("net upload_url v otvete")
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
        except Exception as e:
            _say("zagruzka fayla ne udelasya: %s" % str(e)[:200])
            continue

        ok2, res2 = call("photos.saveMessagesPhoto",
                         {"group_id": gid, "photo": updata.get("photo"),
                          "server": updata.get("server"), "hash": updata.get("hash")}, timeout=60)
        if not ok2:
            _say("saveMessagesPhoto ne udalsya: %s" % json.dumps(res2, ensure_ascii=False)[:200])
            continue
        item = None
        if isinstance(res2, list) and res2:
            item = res2[0]
        elif isinstance(res2, dict):
            for key in ("photo", "photos"):
                v = res2.get(key)
                if isinstance(v, list) and v:
                    item = v[0]
                    break
                if isinstance(v, dict):
                    item = v
                    break
        if not item:
            _say("saveMessagesPhoto vernul pusto: %s" % json.dumps(res2, ensure_ascii=False)[:200])
            continue
        pid = item.get("id")
        if pid is None:
            _say("net id foto: %s" % json.dumps(item, ensure_ascii=False)[:200])
            continue
        owner = -int(gid) if str(gid).isdigit() else gid
        out.append("photo%s_%s" % (owner, pid))
        _say("foto sohraneno: photo%s_%s (%s)" % (owner, pid, fname))
    return out


def _apply(mod):
    global mod_group, call
    mod_group = mod._group
    call = mod._call
    mod._upload_photos = _upload_photos
    _say("patch zagruzki foto aktivirovan")