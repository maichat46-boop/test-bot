"""منطق مشترك بين البوت والداشبورد: قبول/رفض الطلبات، الإحالات، تشفير كلمات المرور."""
import os, base64, hashlib, logging
from cryptography.fernet import Fernet
import db

log = logging.getLogger("ops")

def _fernet():
    seed = os.getenv("SECRET_KEY") or "insecure-default-change-me"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest()))
def enc(text): return _fernet().encrypt(text.encode()).decode()
def dec(token):
    try: return _fernet().decrypt(token.encode()).decode() if token else None
    except Exception: return None

METHODS = {"syr": ("🔴 SYRIATEL Cash", "SYP", "syriatel_number"),
           "usdt": ("🟢 USDT", "USD", "usdt_address"),
           "shs": ("🔼 SHAM Cash (SYP)", "SYP", "sham_number"),
           "shu": ("🔼 SHAM Cash (USD)", "USD", "sham_number")}

def decide(rid, action, usd=None, note=""):
    """يبتّ في طلب معلّق. يعيد (الحالة, الطلب) والحالة: ok | missing | already."""
    r = db.q("SELECT * FROM requests WHERE id=?", (rid,), one=True)
    if not r: return "missing", None
    if r["status"] != "pending": return "already", r
    stamp = "decided_at=datetime('now','localtime')"
    if action == "approve":
        try: val = round(float(usd), 2) if usd not in (None, "") else r["usd"]
        except (TypeError, ValueError): val = r["usd"]
        if r["kind"] != "topup": val = r["usd"]
        if db.x(f"UPDATE requests SET status='approved', usd=?, note=?, {stamp} WHERE id=? AND status='pending'", (val, note, rid))[0] != 1:
            return "already", r
        if r["kind"] == "topup":
            db.wallet_add(r["tg_id"], val); db.log(r["tg_id"], "topup", val, 0, note=f"#{rid}")
            pay_referral(db.get_user(r["tg_id"]), val)
        elif r["kind"] == "acc":
            db.set_account(r["tg_id"], r["ref"], "manual", f"{r['ref']}@{os.getenv('EMAIL_DOMAIN', 'example.com')}", db.get_user(r["tg_id"])["pw_enc"])
        elif r["kind"] == "gdep":
            db.x("UPDATE tx SET status='done' WHERE kind='deposit_game' AND note=?", (f"#{rid}",))
        elif r["kind"] == "gwd":
            db.wallet_add(r["tg_id"], r["usd"]); db.log(r["tg_id"], "withdraw_game", r["usd"], -int(r["amount"]), note=f"#{rid}")
    else:
        if db.x(f"UPDATE requests SET status='rejected', note=?, {stamp} WHERE id=? AND status='pending'", (note, rid))[0] != 1:
            return "already", r
        if r["kind"] == "gdep":
            db.wallet_add(r["tg_id"], r["usd"]); db.x("UPDATE tx SET status='failed', usd=0 WHERE kind='deposit_game' AND note=?", (f"#{rid}",))
        if r["kind"] == "payout":
            db.wallet_add(r["tg_id"], r["usd"]); db.log(r["tg_id"], "payout_refund", r["usd"], 0, note=f"#{rid}")
    if r["kind"] == "payout":
        db.x("UPDATE tx SET status=? WHERE kind='payout' AND note=?", ("done" if action == "approve" else "failed", f"#{rid}"))
    return "ok", db.q("SELECT * FROM requests WHERE id=?", (rid,), one=True)

def user_message(r, action, note=""):
    what = f"طلب {KINDS[r['kind']]} #{r['id']}"
    if action == "approve":
        extra = {"topup": f"أُضيف إلى محفظتك: +{r['usd']}$", "acc": f"حسابك {r['ref']} جاهز، تجد بياناته في «حساب Ichancy».",
                 "gdep": f"أُضيف {r['amount']:,.0f} NSP إلى حسابك.", "gwd": f"أُضيف {r['usd']}$ إلى محفظتك.", "payout": "أُرسل المبلغ إلى حسابك."}[r["kind"]]
        return f"✅ تم تنفيذ {what}.\n{extra}"
    return (f"❌ تم رفض {what}." + (f"\nالسبب: {note}" if note else "") +
            ("\nأُعيد المبلغ إلى محفظتك." if r["kind"] in ("payout", "gdep") else "\nللاستفسار تواصل معنا."))

def active_referrals(tg):
    return db.q("""SELECT count(*) FROM users u WHERE u.referrer=? AND EXISTS(
        SELECT 1 FROM tx WHERE tx.tg_id=u.tg_id AND tx.kind='topup' AND tx.status='done')""", (tg,), one=True)[0]

def manual():
    return db.get("manual_mode") == "1"

KINDS = {"topup": "الشحن", "payout": "السحب", "acc": "إنشاء الحساب", "gdep": "شحن حساب Ichancy", "gwd": "السحب من حساب Ichancy"}

def resolve(txid, succeeded):
    """حسم عملية مجهولة بعد تأكد الأدمن من الموقع. تُنفَّذ مرة واحدة."""
    r = db.q("SELECT * FROM tx WHERE id=?", (txid,), one=True)
    if not r or r["kind"] not in ("deposit_game", "withdraw_game") or str(r["note"]).startswith("#"): return False
    usd = r["usd"] if succeeded else 0
    if db.x("UPDATE tx SET status=?, usd=? WHERE id=? AND (status='unknown' OR (status='pending' AND created_at<datetime('now','localtime','-5 minutes')))",
            ("done" if succeeded else "failed", usd, txid))[0] != 1: return False
    if r["kind"] == "withdraw_game" and succeeded: db.wallet_add(r["tg_id"], r["usd"])
    if r["kind"] == "deposit_game" and not succeeded: db.wallet_add(r["tg_id"], -r["usd"])
    return True

def pay_referral(user, usd):
    """عمولة الإحالة: فقط إذا بلغ المُحيل الحد الأدنى من الإحالات النشطة. يعيد (المُحيل, العمولة) أو None."""
    ref, pct = user["referrer"], db.getf("referral_percent")
    if not ref or pct <= 0 or active_referrals(ref) < db.getf("referral_min_active"): return None
    bonus = round(usd * pct / 100, 2)
    if bonus > 0 and db.wallet_add(ref, bonus):
        db.log(ref, "referral", bonus, 0, note=f"من {user['tg_id']}")
        return ref, bonus
