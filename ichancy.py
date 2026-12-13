"""عميل Ichancy Agent API (توكن + تجديد تلقائي). الوضع التجريبي فقط عند ICHANCY_MOCK=1."""
import os, time, random, logging, threading, requests
import db, ops

log = logging.getLogger("ichancy")
_lock = threading.RLock()  # زوج توكنات واحد للوكيل: البوت والداشبورد يتشاركانه

class Ichancy:
    def __init__(self):
        self.domain = os.getenv("EMAIL_DOMAIN", "example.com")
        self.base = os.getenv("ICHANCY_BASE", "https://agents.ichancy.com/global/api/UserApi/")
        self.error = ""
        self._m = {}

    mock = property(lambda self: os.getenv("ICHANCY_MOCK") == "1")
    parent = property(lambda self: (db.get("parent_id") or os.getenv("PARENT_ID", "")).strip())

    def _creds(self):
        return (db.get("ichancy_username") or os.getenv("ICHANCY_USERNAME", ""),
                ops.dec(db.get("ichancy_password")) or os.getenv("ICHANCY_PASSWORD", ""))

    def _raw(self, path, payload, token=None):
        h = {"User-Agent": os.getenv("USER_AGENT") or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0 Safari/537.36", "Accept": "application/json",
             "Origin": "https://agents.ichancy.com", "Referer": "https://agents.ichancy.com/"}
        if token: h["Authorization"] = f"Bearer {token}"  # الملف لا يذكر الترويسة: هذا افتراض
        r = requests.post(self.base + path, json=payload, headers=h, timeout=30)
        try: j = r.json()   # أخطاء 422 تأتي أيضاً بجسم JSON
        except ValueError:
            raise RuntimeError(f"ردّ غير مفهوم من الموقع (HTTP {r.status_code}, server={r.headers.get('server')}, cf={r.headers.get('cf-mitigated')})")
        if r.status_code >= 500 or "result" not in j:
            raise RuntimeError(f"خطأ من الموقع (HTTP {r.status_code})")
        return j

    @staticmethod
    def _err(j):
        try: return j["notification"][0]["content"]
        except Exception: return "رفض الخادم العملية"

    def _save(self, j):
        t = j.get("result")
        if not isinstance(t, dict) or not t.get("accessToken"): return None
        db.set_("tok_access", ops.enc(t["accessToken"])); db.set_("tok_refresh", ops.enc(t["refreshToken"]))
        db.set_("tok_time", time.time())
        return t["accessToken"]

    def _token(self, stale=None):
        """يعيد توكناً صالحاً: المحفوظ، ثم التجديد، ثم تسجيل دخول جديد."""
        with _lock:
            access = ops.dec(db.get("tok_access"))
            if access and access != stale and time.time() - db.getf("tok_time") < 3300: return access
            refresh = ops.dec(db.get("tok_refresh"))
            if refresh:
                t = self._save(self._raw("refreshToken", {"refreshToken": refresh}))
                if t: return t
            user, pw = self._creds()
            if not user or not pw: raise PermissionError("لم تُضبط بيانات حساب الكاشير")
            j = self._raw("signin", {"username": user, "password": pw})
            t = self._save(j)
            if not t: raise PermissionError("فشل تسجيل دخول الكاشير: " + self._err(j))
            return t

    def reset_tokens(self):
        for k in ("tok_access", "tok_refresh", "tok_time"): db.set_(k, "")

    def _post(self, path, payload):
        token = self._token()
        j = self._raw(path, payload, token)
        if j["result"] == "ex":  # توكن منتهٍ: لم يُنفَّذ الطلب فإعادته آمنة
            j = self._raw(path, payload, self._token(stale=token))
            if j["result"] == "ex": raise PermissionError("الموقع يرفض التوكن")
        log.info("%s -> %s", path, str(j)[:300])
        return j

    def keepalive(self):
        if self.mock or ops.manual(): return True, "skipped"
        ok = self.agent_balance() is not None
        return ok, self.error

    def register(self, login, password):
        if self.mock:
            if login.lower() in self._m: return False, "Duplicate login"
            self._m[login.lower()] = {"id": str(random.randint(10**8, 10**9)), "bal": 0}
            return True, None
        try:
            if not self.parent: self.detect_parent()
            j = self._post("registerPlayer", {"player": {"email": f"{login}@{self.domain}", "password": password,
                                                         "parentId": self.parent, "login": login}})
            return (True, None) if j["result"] not in (None, False) else (False, self._err(j))
        except Exception as e:
            return False, str(e)

    def detect_parent(self):
        try:
            recs = self._post("getPlayersForCurrentAgent", {"start": 0, "limit": 1, "filter": {}})["result"]["records"]
            if recs: db.set_("parent_id", recs[0]["affiliateId"])
        except Exception as e:
            log.warning("detect_parent: %s", e)

    def find_player_id(self, login):
        if self.mock:
            p = self._m.get(login.lower()); return p["id"] if p else None
        try:
            j = self._post("getPlayersForCurrentAgent", {"start": 0, "limit": 20, "filter": {
                "userName": {"action": "=", "value": login, "valueLabel": login}}})
            for r in j["result"]["records"]:
                if str(r.get("username", "")).lower() == login.lower(): return str(r["playerId"])
        except Exception as e:
            log.error("find_player_id: %s", e)
        return None

    def _mock_by_id(self, pid):
        return next((p for p in self._m.values() if p["id"] == str(pid)), None)

    def _nsp(self, path, payload):
        rows = self._post(path, payload)["result"]
        return float(next(w for w in rows if w["currencyCode"] == "NSP")["balance"])

    def player_balance(self, pid):
        if self.mock:
            p = self._mock_by_id(pid); return p["bal"] if p else None
        try: return self._nsp("getPlayerBalanceById", {"playerId": pid})
        except Exception as e:
            log.error("player_balance: %s", e); return None

    def agent_balance(self):
        if self.mock: return 10**9
        if ops.manual(): return None
        try:
            v = self._nsp("getAgentAllWallets", {}); self.error = ""; return v
        except Exception as e:
            self.error = str(e); log.error("agent_balance: %s", e); return None

    def _move(self, path, pid, amount):
        """(True) نجحت، (False) رُفضت قطعاً، (None) النتيجة مجهولة فلا نعيد المال تلقائياً."""
        try: self._token()
        except Exception as e: return False, str(e)  # لم يُرسل طلب المال
        try:
            j = self._post(path, {"amount": amount, "comment": "", "playerId": pid,
                                  "currencyCode": "NSP", "currency": "NSP", "moneyStatus": 5})
        except PermissionError as e: return False, str(e)
        except Exception as e: return None, str(e)
        if isinstance(j["result"], dict): return True, None
        if j["result"] is False: return False, self._err(j)
        return None, "ردّ غير حاسم من الموقع"

    def deposit(self, pid, amount):
        if self.mock:
            p = self._mock_by_id(pid)
            if not p: return False, "لاعب غير موجود"
            p["bal"] += amount; return True, None
        return self._move("depositToPlayer", pid, amount)

    def withdraw(self, pid, amount):
        if self.mock:
            p = self._mock_by_id(pid)
            if not p or p["bal"] < amount: return False, "رصيد غير كاف"
            p["bal"] -= amount; return True, None
        return self._move("withdrawFromPlayer", pid, -amount)
