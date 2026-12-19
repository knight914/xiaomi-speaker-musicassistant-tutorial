"""音箱控制面板 —— 只做「操作」，不负责听小爱。

后端只用 Python 标准库，通过 Music Assistant 的 HTTP JSON-RPC 接口（POST /api）工作：
  players/all, player_queues/get_active_queue, player_queues/items,
  music/search, player_queues/play_media|pause|next|previous|stop|resume,
  players/cmd/volume_set
"""
import hmac
import json
import os
import pathlib
import secrets
import threading
import time
import urllib.error
import urllib.request
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
import xiaomi_qr

MA = (os.environ.get("PANEL_MA_URL", "http://127.0.0.1:8095")).rstrip("/")
TOKEN_FILE = os.environ.get("PANEL_MA_TOKEN_FILE", "/ma-token")
PASSWORD = os.environ.get("PANEL_PASSWORD", "")
STATIC = pathlib.Path(os.environ.get("PANEL_STATIC", "/s"))
FN_STORAGE = pathlib.Path(os.environ.get("PANEL_FN_STORAGE", "/fn-data/storage.json"))
HOME_URL = os.environ.get("PANEL_HOME_URL", "").strip()
HOME_TOKEN = os.environ.get("PANEL_HOME_TOKEN", "").strip()
BRIDGE_CONTAINERS = [x.strip() for x in (os.environ.get("PANEL_BRIDGE_CONTAINER", "") or "").split(",") if x.strip()]
DEFAULT_VOLUME = int(os.environ.get("PANEL_VOLUME", "45"))

SESSIONS = {}
QR = {}
LYRICS = {}
LOCK = threading.Lock()
QR_LOCK = threading.Lock()
_seq = 0


def token():
    try:
        return pathlib.Path(TOKEN_FILE).read_text().strip()
    except OSError:
        return ""


def rpc(command, args):
    """调 MA 的 HTTP JSON-RPC；返回 result（失败抛 RuntimeError）。"""
    global _seq
    with LOCK:
        _seq += 1
        mid = str(_seq)
    body = json.dumps({"message_id": mid, "command": command, "args": args}).encode()
    req = urllib.request.Request(MA + "/api", data=body, method="POST")
    req.add_header("Authorization", "Bearer " + token())
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            payload = json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError("ma_http_%s" % e.code)
    except Exception:
        raise RuntimeError("ma_unreachable")
    if isinstance(payload, dict) and payload.get("error_code"):
        raise RuntimeError("ma_%s" % payload.get("error_code"))
    return payload.get("result", payload) if isinstance(payload, dict) else payload




def docker_call(method, path, timeout=30):
    """通过 docker.sock 调 Docker API（不依赖 docker CLI）。"""
    import http.client
    import socket as _socket
    class _UnixConn(http.client.HTTPConnection):
        def __init__(self, timeout=timeout):
            super().__init__("localhost", timeout=timeout)
        def connect(self):
            self.sock = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            self.sock.connect("/var/run/docker.sock")
    conn = _UnixConn()
    conn.request(method, path)
    res = conn.getresponse()
    body = res.read()
    conn.close()
    return res.status, body


def bridge_restart_with(account):
    """停桥接 → 写入账号 → 启桥接。顺序很重要：桥接退出时会回写自己的状态。"""
    if not BRIDGE_CONTAINER:
        return "no_container"
    docker_call("POST", "/containers/%s/stop?t=10" % BRIDGE_CONTAINER, 40)
    time.sleep(2)
    try:
        raw = json.loads(FN_STORAGE.read_text())
    except Exception:
        return "no_storage"
    try:
        accounts = json.loads(raw.get("accounts") or "[]")
    except Exception:
        accounts = []
    if not isinstance(accounts, list):
        accounts = []
    now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())

    def template():
        """找一份历史账号当模板：桥接需要 services/devices 这些字段。"""
        try:
            files = sorted(FN_STORAGE.parent.glob("storage.json.bak-*"), reverse=True)
        except Exception:
            files = []
        for f in files:
            try:
                old = json.loads(f.read_text())
                arr = json.loads(old.get("accounts") or "[]")
                if isinstance(arr, list) and arr:
                    return arr[0]
            except Exception:
                continue
        return None

    if not accounts:
        tpl = template()
        accounts = [tpl] if tpl else [{
            "id": secrets.token_hex(5), "account": account["user_id"], "auth_type": "token",
            "login_method": "qrcode", "password": "", "pass_token": "",
            "user_id": "", "services": {}, "devices": {}, "last_selected_device_id": "",
            "created_at": now, "updated_at": now,
        }]

    a = accounts[0]
    a["pass_token"] = account["pass_token"]
    a["user_id"] = account["user_id"]
    a["account"] = a.get("account") or account["user_id"]
    a["login_method"] = "qrcode"
    a["auth_type"] = "token"
    a["updated_at"] = now
    services = a.get("services")
    if isinstance(services, str):
        try:
            services = json.loads(services)
        except Exception:
            services = {}
    services = services if isinstance(services, dict) else {}
    services["micoapi"] = {
        "service_token": account.get("service_token", ""),
        "ssecurity": account.get("ssecurity", ""),
        "expires_at": int((time.time() + 30 * 86400) * 1000),
    }
    a["services"] = services
    raw["accounts"] = json.dumps(accounts, ensure_ascii=False)
    FN_STORAGE.write_text(json.dumps(raw, ensure_ascii=False, indent=2))
    docker_call("POST", "/containers/%s/start" % BRIDGE_CONTAINER, 30)
    return "restarted"





def back_home():
    """停止播放后让音箱回到桌面（红米那台的小接口）。"""
    if not HOME_URL:
        return False
    try:
        req = urllib.request.Request(HOME_URL, method="POST")
        if HOME_TOKEN:
            req.add_header("X-Home-Token", HOME_TOKEN)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def bridge_status():
    """从桥接日志里读出：账号是否登录、监听是否在跑、最近的语音指令。"""
    if not BRIDGE_CONTAINERS:
        return {"available": False}
    parts = []
    for name in BRIDGE_CONTAINERS:
        parts.append(_bridge_one(name))
    return {"available": any(p.get("available") for p in parts), "bridges": parts,
            "logged_in": any(p.get("logged_in") for p in parts),
            "listening": all(p.get("listening") for p in parts),
            "interval": next((p.get("interval") for p in parts if p.get("interval")), ""),
            "recent": [x for p in parts for x in (p.get("recent") or [])][:5]}


def _bridge_one(name):
    try:
        st, raw = docker_call("GET", "/containers/%s/logs?stdout=1&stderr=1&tail=400" % name, 20)
    except Exception:
        return {"available": False}
    text = raw.decode("utf-8", "ignore") if isinstance(raw, (bytes, bytearray)) else str(raw)
    lines = [l for l in text.replace("\r", "\n").split("\n") if l.strip()]

    logged_in = any("token login succeeded" in l for l in lines[-200:])
    relogin = any("no valid login method" in l or "passToken rejected" in l for l in lines[-50:])
    listening = any("Started" in l and "ConversationMonitor" in l for l in lines[-60:])
    interval = ""
    for l in reversed(lines):
        if "interval=" in l:
            i = l.find("interval=")
            interval = l[i + 9:].split()[0].rstrip("s")
            break

    cmds = []
    for l in reversed(lines):
        if "addMessage" in l and 'q="' in l:
            q = l.split('q="', 1)[1].split('"', 1)[0]
            cmds.append({"q": q, "raw": l.strip()})
            if len(cmds) >= 5:
                break
    routes = []
    for l in reversed(lines):
        if "[VoiceDispatcher] routing" in l:
            routes.append(l.strip())
            if len(routes) >= 5:
                break
    return {"available": True, "name": name, "logged_in": logged_in, "need_login": relogin,
            "listening": listening, "interval": interval,
            "recent": cmds, "routes": routes}


def fn_account():
    """读桥接（miot-service）已经绑好的账号；面板不再单独扫码。"""
    try:
        raw = json.loads(FN_STORAGE.read_text())
    except Exception:
        return None
    try:
        accounts = json.loads(raw.get("accounts") or "[]")
    except Exception:
        return None
    if not isinstance(accounts, list) or not accounts:
        return None
    a = accounts[0]
    devices = a.get("devices") or {}
    if isinstance(devices, str):
        try:
            devices = json.loads(devices)
        except Exception:
            devices = {}
    return {
        "linked": bool(a.get("pass_token")),
        "user_id": a.get("user_id") or "",
        "account": a.get("account") or "",
        "login_method": a.get("login_method") or "",
        "devices": len(devices) if isinstance(devices, (list, dict)) else 0,
        "source": "bridge",
    }



def players():
    out = []
    for p in rpc("players/all", {}) or []:
        if p.get("type") not in ("player", "group"):
            continue
        out.append({
            "player_id": p.get("player_id"),
            "name": p.get("name") or p.get("player_id"),
            "kind": p.get("type"),
            "available": p.get("available") is True,
            "state": p.get("playback_state"),
            "volume": p.get("volume_level"),
        })
    return out


def queue_of(pid):
    q = rpc("player_queues/get_active_queue", {"player_id": pid})
    if not isinstance(q, dict) or not q.get("queue_id"):
        return {"queue_id": None, "items": []}
    items = rpc("player_queues/items", {"queue_id": q["queue_id"], "limit": 80, "offset": 0}) or []
    cur = q.get("current_item") or {}
    return {
        "queue_id": q["queue_id"],
        "state": q.get("state"),
        "elapsed": q.get("elapsed_time"),
        "current_item_id": cur.get("queue_item_id"),
        "items": [{"item_id": i.get("queue_item_id"), "name": i.get("name"),
                   "artist": i.get("artist"), "duration": i.get("duration")} for i in items],
    }



def qr_worker(qid):
    """服务端自己问小米；页面只读状态（避免并发把二维码弄失效）。"""
    while True:
        with QR_LOCK:
            sess = QR.get(qid)
        if not sess or sess.get("cancelled"):
            return
        if time.time() > sess["expires_at"]:
            with QR_LOCK:
                sess["state"] = "expired"
            return
        state, scan = xiaomi_qr.poll_qr(sess)
        if state == "expired":
            with QR_LOCK:
                sess["state"] = "expired"
            return
        if state == "scanned":
            with QR_LOCK:
                sess["state"] = "confirming"
            try:
                tok = xiaomi_qr.exchange_token(sess, scan)
            except Exception as e:
                with QR_LOCK:
                    sess["state"] = "failed"
                    sess["error"] = str(e)[:120]
                return
            handoff = "skipped"
            if BRIDGE_CONTAINER:
                try:
                    handoff = bridge_restart_with({"pass_token": tok["passToken"],
                                                   "user_id": tok["userId"],
                                                   "service_token": tok.get("serviceToken", ""),
                                                   "ssecurity": tok.get("ssecurity", "")})
                except Exception as e:
                    handoff = "error: %s" % str(e)[:60]
            with QR_LOCK:
                sess["state"] = "linked"
                sess["user_id"] = tok.get("userId", "")
                sess["handoff"] = handoff
                try:
                    pathlib.Path("/s/xiaomi-token.json").write_text(json.dumps(tok))
                except Exception:
                    pass
            return


class Handler(BaseHTTPRequestHandler):
    server_version = "SpeakerPanel"

    def log_message(self, *a):
        pass

    def send_json(self, code, payload, cookie=None):
        raw = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(raw)

    def send_file(self, path):
        try:
            data = path.read_bytes()
        except OSError:
            return self.send_json(404, {"error": "not_found"})
        ctype = "text/html; charset=utf-8" if path.suffix == ".html" else "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def session(self):
        c = SimpleCookie()
        c.load(self.headers.get("Cookie", ""))
        sid = c["sp"].value if "sp" in c else ""
        with LOCK:
            until = SESSIONS.get(sid)
        return sid, until

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 65536:
            return {}
        try:
            v = json.loads(self.rfile.read(n))
        except Exception:
            return {}
        return v if isinstance(v, dict) else {}

    def handle_one(self, write):
        path = urlsplit(self.path).path
        if not write and path in ("/", "/index.html"):
            _, ok = self.session()
            return self.send_file(STATIC / ("index.html" if ok else "login.html"))

        if path == "/api/login" and write:
            b = self.body()
            if not PASSWORD or not hmac.compare_digest(str(b.get("password", "")).encode(), PASSWORD.encode()):
                return self.send_json(401, {"error": "unauthorized"})
            sid = secrets.token_urlsafe(32)
            with LOCK:
                SESSIONS[sid] = time.time() + 12 * 3600
            return self.send_json(200, {"ok": True},
                                  "sp=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200" % sid)

        if path == "/api/logout" and write:
            sid, _ = self.session()
            with LOCK:
                SESSIONS.pop(sid, None)
            return self.send_json(200, {"ok": True}, "sp=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")

        _, until = self.session()
        if not until or until < time.time():
            return self.send_json(401, {"error": "unauthorized"})

        if path == "/api/xiaomi/qr" and write:
            try:
                sess = xiaomi_qr.start_qr()
            except Exception as e:
                return self.send_json(502, {"error": str(e)[:120]})
            qid = secrets.token_hex(6)
            sess["state"] = "pending"
            with QR_LOCK:
                for old in QR.values():
                    old["cancelled"] = True
                QR[qid] = sess
            threading.Thread(target=qr_worker, args=(qid,), daemon=True).start()
            return self.send_json(200, {"id": qid, "expires_at": int(sess["expires_at"])})

        if path == "/api/xiaomi/qr":
            qid = (parse_qs(urlsplit(self.path).query).get("id") or [""])[0]
            with QR_LOCK:
                if qid:
                    sess = QR.get(qid)
                else:
                    sess = QR.get(list(QR)[-1]) if QR else None
                    qid = qid or (list(QR)[-1] if QR else "")
            if not sess:
                return self.send_json(404, {"error": "no_qr"})
            body = {"id": qid, "state": sess.get("state", "pending")}
            if sess.get("error"):
                body["error"] = sess["error"]
            return self.send_json(200, body)

        if path == "/api/xiaomi/qr.png":
            qid = (parse_qs(urlsplit(self.path).query).get("id") or [""])[0]
            with QR_LOCK:
                sess = QR.get(qid)
            png = xiaomi_qr.qr_png(sess) if sess else None
            if not png:
                return self.send_json(404, {"error": "no_qr"})
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(png)
            return

        if path == "/api/bridge":
            return self.send_json(200, bridge_status())

        if path == "/api/xiaomi":
            acc = fn_account()
            if acc:
                return self.send_json(200, {"account": acc})
            ok = pathlib.Path("/s/xiaomi-token.json").exists()
            return self.send_json(200, {"account": {"linked": ok, "source": "panel"}})

        try:
            if path == "/api/players":
                return self.send_json(200, {"players": players()})
            if path == "/api/lyrics":
                pid = (parse_qs(urlsplit(self.path).query).get("player_id") or [""])[0]
                if not pid:
                    return self.send_json(400, {"error": "player_required"})
                q = rpc("player_queues/get_active_queue", {"player_id": pid}) or {}
                cur = q.get("current_item") or {}
                mi = cur.get("media_item") or {}
                if not mi:
                    return self.send_json(200, {"track": None, "lrc": None})
                key = "%s|%s" % (mi.get("item_id"), mi.get("provider"))
                with LOCK:
                    hit = LYRICS.get(key)
                if hit is None:
                    try:
                        res = rpc("metadata/get_track_lyrics", {"track": mi}) or []
                        if isinstance(res, dict):
                            res = [res.get("lyrics"), res.get("lrc_lyrics")]
                        hit = {"plain": res[0] if len(res) > 0 else None,
                               "lrc": res[1] if len(res) > 1 else None}
                    except RuntimeError:
                        hit = {"plain": None, "lrc": None}
                    with LOCK:
                        LYRICS[key] = hit
                out = {"track": cur.get("name"), "lrc": hit.get("lrc"), "plain": hit.get("plain")}
                return self.send_json(200, out)
            if path == "/api/queue":
                pid = (parse_qs(urlsplit(self.path).query).get("player_id") or [""])[0]
                if not pid:
                    return self.send_json(400, {"error": "player_required"})
                return self.send_json(200, queue_of(pid))
            if path == "/api/search" and write:
                q = str(self.body().get("query") or "").strip()
                if not q:
                    return self.send_json(400, {"error": "query_required"})
                res = rpc("music/search", {"search_query": q, "media_types": ["track"],
                                           "library_only": False, "limit": 10}) or {}
                tracks = res.get("tracks") if isinstance(res, dict) else res
                out = [{"uri": t.get("uri"), "name": t.get("name"), "artist": t.get("artist"),
                        "duration": t.get("duration")} for t in (tracks or [])]
                return self.send_json(200, {"results": out})
            if path == "/api/control" and write:
                b = self.body()
                pid = str(b.get("player_id") or "")
                action = str(b.get("action") or "")
                if not pid:
                    return self.send_json(400, {"error": "player_required"})
                try:
                    q = rpc("player_queues/get_active_queue", {"player_id": pid}) or {}
                    qid = q.get("queue_id")
                except RuntimeError:
                    qid = None
                if not qid:
                    qid = pid      # MA 里队列 id 通常就是播放器 id，第一次播放时用它建队列
                if not qid:
                    return self.send_json(200, {"outcome": "failed", "detail": "no_queue"})
                if action == "play":
                    uri = str(b.get("uri") or "")
                    query = str(b.get("query") or "").strip()
                    if not uri and not query:
                        return self.send_json(400, {"error": "uri_or_query_required"})

                    # 候选：先试点的那首，再按顺序试同一搜索的其他来源
                    tries = []
                    if uri:
                        tries.append(uri)
                    if query:
                        try:
                            res = rpc("music/search", {"search_query": query, "media_types": ["track"],
                                                       "library_only": False, "limit": 8}) or {}
                            tracks = res.get("tracks") if isinstance(res, dict) else res
                            for t in (tracks or []):
                                u = t.get("uri")
                                if u and u not in tries:
                                    tries.append(u)
                        except RuntimeError:
                            pass

                    try:
                        rpc("players/cmd/volume_set", {"player_id": pid, "volume_level": DEFAULT_VOLUME})
                    except Exception:
                        pass

                    import time as _t
                    last = ""
                    for u in tries[:6]:
                        ok = False
                        try:
                            rpc("player_queues/play_media", {"queue_id": qid, "media": [u], "option": "replace"})
                            ok = True
                        except RuntimeError as e:
                            last = str(e)
                            continue
                        if not ok:
                            continue
                        # 起播确认：AirPlay 会话偶尔没建立，状态却是 playing；
                        # 这里等几秒，没真正在放就重推一次（最多 2 次）
                        playing = False
                        for _ in range(8):
                            _t.sleep(0.6)
                            try:
                                q2 = rpc("player_queues/get_active_queue", {"player_id": pid}) or {}
                                if str(q2.get("state")) in ("playing", "Playing", "PLAYING"):
                                    playing = True
                                    break
                            except RuntimeError:
                                pass
                        if playing:
                            # 状态是 playing，还要确认 AirPlay 会话真的建立了；
                            # 没有会话就是"进度条在走但没声"，重推一次让它重连
                            linked = False
                            try:
                                pl = rpc("players/get", {"player_id": pid}) or {}
                                linked = bool(pl.get("active_output_protocol")) or pl.get("type") == "protocol"
                            except RuntimeError:
                                linked = True
                            if linked:
                                return self.send_json(200, {"outcome": "success", "uri": u})
                            print("playing without a session, re-push: %s" % u, flush=True)
                            try:
                                rpc("player_queues/play_media", {"queue_id": qid, "media": [u], "option": "replace"})
                            except RuntimeError:
                                pass
                            _t.sleep(4)
                            return self.send_json(200, {"outcome": "success", "uri": u, "note": "reconnected"})
                        print("not playing yet, retry: %s" % u, flush=True)
                    return self.send_json(200, {"outcome": "failed", "detail": last or "no_source"})
                if action in ("pause", "resume", "next", "previous", "stop"):
                    rpc("player_queues/" + action, {"queue_id": qid})
                    if action == "stop":
                        ok = back_home()
                        return self.send_json(200, {"outcome": "success", "home": ok})
                    return self.send_json(200, {"outcome": "success"})
                if action == "volume":
                    lvl = max(0, min(100, int(b.get("volume") or DEFAULT_VOLUME)))
                    rpc("players/cmd/volume_set", {"player_id": pid, "volume_level": lvl})
                    return self.send_json(200, {"outcome": "success", "volume": lvl})
                return self.send_json(400, {"error": "unsupported_action"})
            return self.send_json(404, {"error": "not_found"})
        except RuntimeError as e:
            return self.send_json(503, {"error": str(e)})

    def do_GET(self):
        self.handle_one(False)

    def do_POST(self):
        self.handle_one(True)


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=18790)
    p.add_argument("--host", default="0.0.0.0")
    a = p.parse_args()
    if len(PASSWORD) < 8:
        raise SystemExit("PANEL_PASSWORD required (>=8)")
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print("speaker panel on %s:%s" % (a.host, a.port), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
