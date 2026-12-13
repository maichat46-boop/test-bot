"""فحص اتصال حساب الكاشير (دخول ورصيد فقط، دون أي حركة مال):  python check_ichancy.py"""
from dotenv import load_dotenv
load_dotenv(override=True)
from ichancy import Ichancy
api = Ichancy()
bal = api.agent_balance()
if bal is None: raise SystemExit("فشل: " + api.error)
if not api.parent: api.detect_parent()
print("نجح الاتصال. رصيد الكاشير:", bal, "NSP | PARENT_ID:", api.parent or "غير معروف، أدخله من الداشبورد")
