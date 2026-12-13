"""米家扫码登录（照 TrackFerry 的流程）。

1) /pass/serviceLogin?sid=mijia&_json=true        → _sign / qs / callback
2) /longPolling/loginUrl?_qrsize=240&...          → qr / loginUrl / lp / timeout
3) GET <lp>（长轮询，服务端挂住 ~30s）             → passToken + userId
   再 /pass/serviceLogin?sid=micoapi&_json=true    → location / ssecurity / nonce → serviceToken

扫码用 mijia，换 token 用 micoapi。
"""
import base64
import hashlib
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from urllib.request import HTTPRedirectHandler

ACCOUNT = "https://account.xiaomi.com"
QR_SID = "mijia"
TOKEN_SID = "micoapi"
SDK = "3.8.6"
UA = "Android-9-3.8.6"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None



def _device_id():
    return "".join(random.choice("0123456789abcdef") for _ in range(16))


def _json(text):
    i = text.find("{")
    if i < 0:
        raise ValueError("bad json")
    return json.loads(text[i:])


def _get(url, cookie="", timeout=30):
    req = urllib.request.Request(url, headers={"Cookie": cookie, "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.status, res.read(), res.headers


def start_qr():
    device = _device_id()
    cookie = "sdkVersion=%s; deviceId=%s" % (SDK, device)

    _, body, _ = _get("%s/pass/serviceLogin?sid=%s&_json=true" % (ACCOUNT, QR_SID), cookie, 20)
    j1 = _json(body.decode("utf-8", "ignore"))
    if not (j1.get("_sign") and j1.get("qs") and j1.get("callback")):
        raise RuntimeError("serviceLogin 缺少参数（code %s）" % j1.get("code"))

    q = urllib.parse.urlencode({
        "_qrsize": "240", "qs": j1["qs"], "sid": QR_SID, "_sign": j1["_sign"],
        "callback": j1["callback"], "_json": "true", "_dc": str(int(time.time() * 1000)),
    })
    _, body, _ = _get("%s/longPolling/loginUrl?%s" % (ACCOUNT, q), cookie, 20)
    j2 = _json(body.decode("utf-8", "ignore"))
    if int(j2.get("code") or 0) != 0:
        raise RuntimeError("二维码被拒：code %s %s" % (j2.get("code"), j2.get("desc")))
    if not j2.get("lp"):
        raise RuntimeError("缺少长轮询地址")
    ttl = j2.get("timeout") if isinstance(j2.get("timeout"), int) and j2["timeout"] > 0 else 120
    return {"image_url": j2.get("qr") or "", "login_url": j2.get("loginUrl") or "",
            "poll_url": j2["lp"], "device_id": device, "cookie": cookie,
            "expires_at": time.time() + ttl}


def qr_png(session):
    url = session.get("image_url") or ""
    if not url:
        return None
    try:
        status, body, _ = _get(url, session.get("cookie", ""), 20)
    except Exception:
        return None
    return body if status == 200 and body[:4] == b"\x89PNG" else None


def poll_qr(session):
    """("waiting", None) / ("expired", None) / ("scanned", {...})"""
    try:
        status, body, _ = _get(session["poll_url"], "deviceId=" + session["device_id"], 30)
    except urllib.error.HTTPError as e:
        return ("expired", None) if e.code == 403 else ("waiting", None)
    except Exception:
        return ("waiting", None)
    if status == 403:
        return ("expired", None)
    try:
        data = _json(body.decode("utf-8", "ignore"))
    except Exception:
        return ("waiting", None)
    pt, uid = data.get("passToken"), data.get("userId")
    if not pt or not uid:
        return ("waiting", None)
    return ("scanned", {"passToken": pt, "userId": str(uid), "cUserId": str(data.get("cUserId") or "")})


def exchange_token(session, scan):
    cookie = "; ".join(x for x in [
        "passToken=" + scan["passToken"], "userId=" + scan["userId"],
        ("cUserId=" + scan["cUserId"]) if scan.get("cUserId") else "",
        "deviceId=" + session["device_id"], "sdkVersion=" + SDK,
    ] if x)

    try:
        status, body, headers = _get("%s/pass/serviceLogin?sid=%s&_json=true" % (ACCOUNT, TOKEN_SID), cookie, 20)
    except urllib.error.HTTPError as e:
        raise RuntimeError("换票请求被拒 HTTP %s（第 1 步 serviceLogin sid=%s）" % (e.code, TOKEN_SID))
    m = _json(body.decode("utf-8", "ignore"))
    if int(m.get("code") or 0) != 0:
        raise RuntimeError("serviceLogin(%s) code %s %s" % (TOKEN_SID, m.get("code"), m.get("desc") or ""))

    location, ssecurity, nonce = m.get("location"), m.get("ssecurity"), m.get("nonce")
    if not (location and ssecurity and nonce):
        raise RuntimeError("缺少 location/ssecurity/nonce")

    # 照 TrackFerry：参数是 _userIdNeedEncrypt=true&clientSign=<base64(sha1(nonce&ssecurity))>
    sign = base64.b64encode(hashlib.sha1(("nonce=%s&%s" % (nonce, ssecurity)).encode()).digest()).decode()
    sep = "&" if "?" in location else "?"
    next_url = "%s%s_userIdNeedEncrypt=true&clientSign=%s" % (location, sep, urllib.parse.quote(sign))

    token = ""
    hop = 0
    while hop < 10 and next_url and not token:
        hop += 1
        req = urllib.request.Request(next_url, headers={"Cookie": cookie, "User-Agent": UA})
        opener = urllib.request.build_opener(NoRedirect)
        try:
            with opener.open(req, timeout=20) as res:
                for line in (res.headers.get_all("Set-Cookie") or []):
                    if "serviceToken=" in line:
                        token = line.split("serviceToken=")[1].split(";")[0]
                nxt = res.headers.get("Location") or ""
        except urllib.error.HTTPError as e:
            # 3xx 被 NoRedirect 拦下时也在这里
            for line in (e.headers.get_all("Set-Cookie") or []):
                if "serviceToken=" in line:
                    token = line.split("serviceToken=")[1].split(";")[0]
            nxt = e.headers.get("Location") or ""
            if e.code not in (301, 302, 303, 307, 308) and not token:
                raise RuntimeError("取 serviceToken 被拒 HTTP %s（第 2 步跳转）" % e.code)
        next_url = nxt
    if not token:
        raise RuntimeError("跳转链里没有 serviceToken")

    return {"serviceToken": token, "ssecurity": ssecurity, "userId": scan["userId"], "passToken": scan["passToken"]}
