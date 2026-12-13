"""بوت تيليغرام (Test): نفس وظائف البوت الأصلي بتصميم مختلف."""
from urllib.parse import quote
import os, re, html, asyncio, logging, random, string, math
from telegram import Update, InlineKeyboardButton as B, InlineKeyboardMarkup as M, BotCommand, KeyboardButton, ReplyKeyboardMarkup
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler, MessageHandler,
                          ConversationHandler as CH, ContextTypes, filters)
import db, ops
from ichancy import Ichancy

log = logging.getLogger("bot")
api = Ichancy()
ADMIN_ID = int(os.getenv("ADMIN_TELEGRAM_ID", "0") or 0)
ADMIN_CHAT = int(os.getenv("ADMIN_CHAT_ID", "0") or 0) or ADMIN_ID   # مجموعة اختيارية لاستقبال الطلبات
TITLE = os.getenv("BOT_TITLE", "Mrbean ichancy")
END = CH.END
METHODS = ops.METHODS

def b(text, data): return B(text, callback_data=data)
BACK = M([[b("🏠 القائمة الرئيسية", "menu")]])

# ---------------------------------------------------------------- واجهات
def menu_kb():
    return M([[b("📥 شحن البوت", "deposit")], [b("🏆 استخدام أكواد الجوائز", "reseive_gift")],
              [b("⚡️ حساب Ichancy", "ichancy"), b("📤 سحب رصيد", "withdrawal")],
              [b("💰 نظام الإحالات", "referral"), b("🎁 إهداء رصيد", "send_gift")],
              [b("📨 رسالة للأدمن", "admin_message"), b("✉️ تواصل معنا", "contact_us")],
              [b("📜 السجل", "log"), b("📝 الشروحات", "guides")],
              [b("📌 الشروط والأحكام", "terms_and_conditions")]])

def welcome(u):
    return (f"👋 مرحباً بكم في بوت {html.escape(TITLE)}\nشكراً لكم على اختياركم الانضمام إلينا.\n"
            f"<blockquote>🔹 القائمة الرئيسية:</blockquote>\nرصيدك في البوت: {u['wallet']:g}$\nرقم الايدي الخاص بك: <code>{u['tg_id']}</code>")

def contact_kb():
    return ReplyKeyboardMarkup([[KeyboardButton("📩 مشاركة معلومات التواصل", request_contact=True)]], resize_keyboard=True, is_persistent=True)

def first_step():
    links = []
    fb, ch = db.get("facebook_url"), db.get("required_channel")
    if fb: links.append(f'📱 <a href="{html.escape(fb)}">صفحتنا على الفيسبوك</a>')
    if ch: links.append(f'📢 <a href="https://t.me/{ch.lstrip("@")}">قناتنا على التلغرام</a>')
    return ("<blockquote>1️⃣ الخطوة الأولى</blockquote>\nيجب عليك شحن رصيدك أولاً.\nأو يمكنك الشحن عن طريق كود هدية تحصل عليه من الأدمن "
            "أو من صفحتنا أو قناتنا.\n\n" + "\n".join(links))

def methods_kb(prefix, only_configured=False):
    """only_configured: لا تعرض إلا الطرق التي أُدخل لها رقم استلام (للشحن)."""
    items = [(k, v) for k, v in METHODS.items() if not only_configured or db.get(v[2])]
    return M([[b(v[0], f"{prefix}_{k}")] for k, v in items] + [[b("🏠 القائمة الرئيسية", "menu")]])

async def say(update, text, kb=None, h=False):
    """من زر: يعدّل الرسالة نفسها. من رسالة نصية: يرسل رسالة جديدة."""
    pm = "HTML" if h else None
    q = update.callback_query
    if q:
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode=pm); return
        except Exception: pass
    await update.effective_chat.send_message(text, reply_markup=kb, parse_mode=pm)

async def is_member(tg_bot, ch, uid):
    try: return (await tg_bot.get_chat_member(ch, uid)).status in ("member", "administrator", "creator")
    except Exception as e:
        log.warning("تحقق القناة (هل البوت أدمن فيها؟): %s", e); return False

async def send_rules(update, ch):
    kb = [[B("انضم الى القناة", url=f"https://t.me/{ch.lstrip('@')}")], [b("✅ انضممت، تحقق", "menu")]]
    await update.effective_chat.send_message(f"<blockquote>{html.escape(db.get('welcome_rules'))}</blockquote>",
                                             reply_markup=M(kb), parse_mode="HTML")

async def gate(update, ctx=None):
    eu = update.effective_user
    ref = None
    if ctx is not None and getattr(ctx, "args", None) and ctx.args[0].startswith("ref_"):
        try: ref = int(ctx.args[0][4:])
        except ValueError: pass
    u = db.upsert_user(eu.id, eu.username, ref)
    if u["banned"]:
        await update.effective_chat.send_message("⛔ تم تقييد حسابك. تواصل مع الدعم."); return None
    if db.get("maintenance") == "1" and eu.id != ADMIN_ID:
        await update.effective_chat.send_message("🛠 البوت في صيانة مؤقتة، حاول لاحقاً."); return None
    ch = db.get("required_channel")
    if ch and eu.id != ADMIN_ID and not await is_member(update.get_bot(), ch, eu.id):
        await send_rules(update, ch); return None
    return u

async def notify_admin(ctx, text, kb=None):
    if ADMIN_CHAT:
        try: await ctx.bot.send_message(ADMIN_CHAT, text, reply_markup=kb)
        except Exception as e: log.warning("notify_admin: %s", e)

def fresh(u): return db.get_user(u["tg_id"])

# ---------------------------------------------------------------- الأوامر
async def start(update: Update, ctx):
    u = await gate(update, ctx)
    if u:
        await update.effective_chat.send_message(first_step(), parse_mode="HTML", reply_markup=contact_kb())
        await update.effective_chat.send_message(welcome(u), parse_mode="HTML", reply_markup=menu_kb())
    return END

async def balance_cmd(update: Update, ctx):
    u = await gate(update)
    if u: await say(update, f"<blockquote>💰 معلومات الرصيد</blockquote>\nرصيدك في محفظة البوت: <code>{u['wallet']:g}</code>$", BACK, h=True)
    return END

async def profile_cmd(update: Update, ctx):
    u = await gate(update)
    if u: await say(update, f"👤 ملفي\n\n🆔 معرّفك: <code>{u['tg_id']}</code>\n🎮 حساب Ichancy: {html.escape(u['game_login'] or 'لم يُنشأ بعد')}\n💼 المحفظة: {u['wallet']:.2f}$", BACK, h=True)
    return END

async def help_cmd(update: Update, ctx):
    await update.effective_chat.send_message("يرجى مشاركة معلومات التواصل لكي نتواصل معك، فقط اضغط زر المشاركة.", reply_markup=contact_kb())
    return END

async def got_contact(update: Update, ctx):
    u, c = db.upsert_user(update.effective_user.id, update.effective_user.username), update.message.contact
    if c.user_id != u["tg_id"]: return
    text = f"📞 طلب مساعدة: +{c.phone_number.lstrip('+')} @{u['tg_username'] or '—'}"
    db.x("INSERT INTO messages(tg_id,text) VALUES(?,?)", (u["tg_id"], text))
    await notify_admin(ctx, f"{text}\nالمعرّف: {u['tg_id']}")
    await update.message.reply_text("✅ وصلت معلوماتك، سنتواصل معك.")

# ---------------------------------------------------------------- مركز حساب Ichancy
async def hub(update, ctx, u):
    if not u["game_login"]:
        await say(update, "⚡️ <b>حساب Ichancy</b>\n\nليس لديك حساب بعد. أنشئ حسابك الآن:",
                  M([[b("إنشاء حساب جديد ➕", "create_account")], [b("🏠 القائمة الرئيسية", "menu")]]), h=True)
        return
    if not ops.manual(): u = await ensure_pid(u)
    bal = None if ops.manual() else await asyncio.to_thread(api.player_balance, u["player_id"])
    pw = ops.dec(u["pw_enc"]) or "غير محفوظة"
    await say(update,
              "⚡️ <b>حساب Ichancy</b>\n\n🌐 https://www.ichancy.com/ar\n"
              f"👤 الدخول: <code>{html.escape(u['game_login'])}</code>\n📧 الإيميل: <code>{html.escape(u['email'] or '—')}</code>\n"
              f"🔒 كلمة السر: <code>{html.escape(pw)}</code>\n🆔 رقم اللاعب: <code>{'—' if u['player_id'] == 'manual' else u['player_id']}</code>\n\n"
              f"🎰 رصيد الحساب: {'تجده في الموقع' if bal is None else f'{int(bal):,} NSP'}\n💼 رصيد المحفظة: {u['wallet']:.2f}$\n"
              f"💱 سعر الصرف: 1$ = {db.site_rate():,.0f} NSP",
              M([[b("سحب من الحساب 📤", "withdrawal_account"), b("شحن الحساب 📥", "deposit_account")],
                 [b("🏠 القائمة الرئيسية", "menu")]]), h=True)

async def account_cmd(update: Update, ctx):
    u = await gate(update, ctx)
    if u: await hub(update, ctx, u)
    return END

# ---------------------------------------------------------------- الأزرار البسيطة
GUIDES = {
 "1": ("ما هو موقع Ichancy؟", "Ichancy منصة ترفيهية تقدم المراهنات الرياضية وألعاب السلوت والكازينو وألعاباً متنوعة، مع نظام آلي لاحتساب الأرباح بحسب النسب.\n\n"
       "الأقسام:\n• الرياضة: المراهنة على أحداث رياضية بنسب متغيرة.\n• السلوت: ألعاب حظ بآليات دوران بسيطة.\n• الكازينو: روليت وبلاك جاك وبوكر وغيرها.\n• الألعاب: ألعاب حظ ومهارة وتحديات سريعة.\n\nالموقع الرسمي: https://ichancy.com"),
 "2": ("كيفية شحن رصيد البوت", "1. اضغط «شحن رصيد» من القائمة.\n2. اختر طريقة الدفع.\n3. حوّل المبلغ إلى الرقم الظاهر (الحد الأدنى {min_dep:g}$).\n"
       "4. أدخل رقم عملية التحويل ثم المبلغ الذي أرسلته.\n5. راجع الملخص واضغط «تأكيد».\n✅ بعد مراجعة الإدارة يُضاف الرصيد إلى محفظتك وتصلك رسالة."),
 "3": ("كيفية إنشاء حساب Ichancy", "1. اضغط «حساب Ichancy» ثم «إنشاء حساب جديد».\n2. أدخل اسم المستخدم (إنجليزي وأرقام، 5 أحرف فأكثر).\n"
       "3. أدخل كلمة مرور لا تقل عن 8 أحرف.\n4. انتظر بضع ثوانٍ حتى تتم المعالجة.\n✅ يظهر لك اسم الدخول وكلمة السر ورقم اللاعب، وتجدها دائماً في «حساب Ichancy»."),
 "4": ("كيفية سحب الرصيد من البوت", "1. اضغط «سحب رصيد» من القائمة.\n2. اختر طريقة الاستلام.\n3. أدخل رقم حسابك المستلم بدقة.\n4. أدخل المبلغ بالدولار (الحد الأدنى {min_wd:g}$).\n"
       "5. راجع الملخص واضغط «تأكيد».\n✅ يُحجز المبلغ فوراً من محفظتك، ويُرسل إليك بعد مراجعة الإدارة. إن رُفض الطلب يعود المبلغ تلقائياً."),
 "5": ("كيفية شحن حساب Ichancy", "1. اضغط «حساب Ichancy» ثم «شحن الحساب».\n2. أدخل المبلغ المطلوب بالليرة السورية (NSP).\n3. يُخصم ما يعادله من محفظتك بالدولار.\n"
       "✅ يُضاف المبلغ إلى حسابك خلال ثوانٍ. الحد الأدنى {min_dep:g}$."),
 "6": ("كيفية سحب رصيد من حساب Ichancy", "1. اضغط «حساب Ichancy» ثم «سحب من الحساب».\n2. أدخل المبلغ المطلوب بالليرة السورية (NSP).\n"
       "✅ يُسحب المبلغ من حسابك ويُضاف ما يعادله بالدولار إلى محفظتك. الحد الأدنى {min_wd:g}$."),
}

async def simple_cb(update: Update, ctx):
    q = update.callback_query; await q.answer()
    u = await gate(update)
    if not u: return
    d = q.data
    if d == "menu": await say(update, welcome(u), menu_kb(), h=True)
    elif d == "ichancy": await hub(update, ctx, u)
    elif d == "terms_and_conditions": await say(update, db.get("terms_text"), BACK)
    elif d == "guides":
        await say(update, "📝 الشروحات", M([[b(f"{v[0]}", f"guide_{k}")] for k, v in GUIDES.items()] + [[b("🏠 القائمة الرئيسية", "menu")]]))
    elif d.startswith("guide_"):
        t, body = GUIDES[d[6:]]
        await say(update, f"{t}\n\n" + body.format(min_dep=db.getf("min_deposit"), min_wd=db.getf("min_withdraw")),
                  M([[b("رجوع للشروحات", "guides")]]))
    elif d == "contact_us":
        await say(update, "✉️ الدعم", M([[b("مشكلة تقنية ضمن البوت", "problem_bot")], [b("مشكلة تقنية ضمن الموقع", "problem_site")],
                                         [b("🏠 القائمة الرئيسية", "menu")]]))
    elif d == "problem_bot":
        s = db.get("support_username")
        await say(update, f"للمشاكل التقنية في البوت تواصل مع الدعم: {s}" if s else "استخدم زر «رسالة للأدمن» لإرسال مشكلتك.", M([[b("رجوع", "contact_us")]]))
    elif d == "problem_site": await say(update, db.get("site_support_text"), M([[b("رجوع", "contact_us")]]))
    elif d == "log":
        rows = db.q("SELECT * FROM tx WHERE tg_id=? ORDER BY id DESC LIMIT 10", (u["tg_id"],))
        t = "\n".join(f"{r['created_at'][5:16]}  {db.KIND_AR.get(r['kind'], r['kind'])}  {r['usd']:+.2f}$" + (f" / {r['nsp']:,} NSP" if r['nsp'] else "") for r in rows)
        await say(update, "📜 آخر العمليات:\n\n" + (t or "لا توجد عمليات بعد."), BACK)
    elif d == "referral":
        link = f"https://t.me/{(await ctx.bot.get_me()).username}?start=ref_{u['tg_id']}"
        n = db.q("SELECT count(*) c FROM users WHERE referrer=?", (u["tg_id"],), one=True)["c"]
        e = db.q("SELECT coalesce(sum(usd),0) s FROM tx WHERE tg_id=? AND kind='referral'", (u["tg_id"],), one=True)["s"]
        need = int(db.getf("referral_min_active"))
        stats = (f"👥 المُحالون: {n} | ✅ النشطون: {ops.active_referrals(u['tg_id'])} | 💵 أرباحك: {e:.2f}$" if n else
                 "🚫 لم تقم بأي إحالات حتى الآن.\n🎯 شارك رابطك مع أصدقائك لتبدأ بجمع المكافآت.")
        await say(update, f"<b>نظام الإحالات الخاص بـ Mrbean</b>\n<b>نسبة الربح:</b> {db.getf('referral_percent'):g}% من رابط الإحالة.\n"
                          f"شرط الحصول على الجوائز هو وجود {need} إحالات نشطة على الأقل.\n\n{stats}\n\n<code>{link}</code>",
                  M([[B("🔗 شارك رابط الإحالة الخاص بك", url=f"https://t.me/share/url?url={quote(link)}")], [b("🔄 العودة إلى القائمة", "menu")]]), h=True)

# ---------------------------------------------------------------- إنشاء حساب
S_USER, S_PASS = range(2)
async def create_entry(update: Update, ctx):
    await update.callback_query.answer()
    u = await gate(update)
    if not u: return END
    if u["game_login"]:
        await hub(update, ctx, u); return END
    pre = ""
    await say(update, pre + "🔐 <b>إنشاء حساب Ichancy</b>\n\nأدخل اسم المستخدم الذي تريده.\n\n📌 الشروط:\n"
                           "• 5 أحرف أو أرقام على الأقل\n• حروف إنجليزية وأرقام فقط\n• بلا رموز خاصة أو أحرف عربية", BACK, h=True)
    return S_USER

async def got_username(update: Update, ctx):
    name = update.message.text.strip()
    if not re.fullmatch(r"[A-Za-z0-9]{5,20}", name):
        await update.message.reply_text("❌ الاسم غير صالح: 5 إلى 20 حرفاً إنجليزياً أو أرقاماً فقط. حاول مجدداً:"); return S_USER
    ctx.user_data["login"] = name
    await update.message.reply_text("🔑 أدخل كلمة المرور (8 أحرف على الأقل، بلا مسافات):")
    return S_PASS

async def got_password(update: Update, ctx):
    pw, base = update.message.text.strip(), ctx.user_data.get("login")
    try: await update.message.delete()
    except Exception: pass
    if len(pw) < 8 or " " in pw:
        await say(update, "❌ كلمة المرور يجب ألا تقل عن 8 أحرف وبلا مسافات. أدخلها مجدداً:"); return S_PASS
    if ops.manual():
        u = db.get_user(update.effective_user.id)
        if u["game_login"] or pending_req(u["tg_id"], "acc"):
            await say(update, "لديك حساب أو طلب إنشاء قيد التنفيذ.", BACK); return END
        if db.q("SELECT 1 FROM users WHERE lower(game_login)=lower(?) UNION SELECT 1 FROM requests WHERE kind='acc' AND status='pending' AND lower(ref)=lower(?)", (base, base), one=True):
            await say(update, "❌ الاسم محجوز، أدخل اسماً آخر:"); return S_USER
        db.x("UPDATE users SET pw_enc=? WHERE tg_id=?", (ops.enc(pw), u["tg_id"]))
        rid = await manual_req(ctx, u, "acc", 0, 0, base, f"أنشئ حساباً:\nالدخول: {base}\nكلمة السر: {pw}\nالإيميل: {base}@{api.domain}")
        ctx.user_data.clear()
        await say(update, f"⏳ استلمنا طلب إنشاء الحساب #{rid}. سيصلك إشعار عند جاهزيته.", BACK); return END
    login, err = base, None
    for attempt in range(8):  # عند تكرار الاسم نضيف لاحقة عشوائية كما في البوت الأصلي
        ok, err = await asyncio.to_thread(api.register, login, pw)
        if ok or "Duplicate" not in str(err): break
        login = base + "".join(random.choices(string.ascii_letters + string.digits, k=3))
    if not ok:
        await say(update, f"❌ فشل إنشاء الحساب: {err}\n\nأدخل اسم مستخدم آخر:"); return S_USER
    pid = await asyncio.to_thread(api.find_player_id, login)
    if not pid:
        await notify_admin(ctx, f"⚠️ حساب {login} أُنشئ لكن تعذر جلب player_id (المستخدم {update.effective_user.id})")
        await say(update, "تم إنشاء الحساب لكن تعذر ربطه تلقائياً. تواصل مع الدعم."); return END
    email = f"{login}@{api.domain}"
    db.set_account(update.effective_user.id, login, pid, email, ops.enc(pw))
    ctx.user_data.clear()
    await say(update, f"✅ <b>تم إنشاء الحساب بنجاح!</b>\n\n👤 الدخول: <code>{html.escape(login)}</code>\n🔒 كلمة السر: <code>{html.escape(pw)}</code>\n"
                      f"📧 الإيميل: <code>{html.escape(email)}</code>\n🆔 رقم اللاعب: <code>{pid}</code>\n🌐 https://www.ichancy.com/ar\n\n"
                      "تجد هذه البيانات دائماً في «حساب Ichancy».", M([[b("⚡️ حساب Ichancy", "ichancy")], [b("🏠 القائمة الرئيسية", "menu")]]), h=True)
    return END

# ---------------------------------------------------------------- محادثات بخطوة واحدة
TXT = filters.TEXT & ~filters.COMMAND

def one_step(state, prompt, fn, numeric=True, need_account=True):
    async def entry(update, ctx):
        await update.callback_query.answer()
        u = await gate(update)
        if not u: return END
        if need_account and not u["game_login"]:
            await say(update, "أنشئ حساب Ichancy أولاً.", M([[b("إنشاء حساب جديد ➕", "create_account")], [b("🏠 القائمة الرئيسية", "menu")]])); return END
        await say(update, prompt() if callable(prompt) else prompt, BACK); return state
    async def recv(update, ctx):
        u = await gate(update)
        if not u: return END
        val = update.message.text.strip()
        if numeric:
            try: val = float(val.replace(",", ""))
            except ValueError:
                await update.message.reply_text("أدخل رقماً صحيحاً."); return state
            if not math.isfinite(val) or val <= 0:
                await update.message.reply_text("المبلغ يجب أن يكون أكبر من صفر."); return state
        await say(update, await fn(ctx, u, val), welcome_kb(u))
        return END
    return entry, recv

def welcome_kb(u): return M([[b("⚡️ حساب Ichancy", "ichancy")], [b("🏠 القائمة الرئيسية", "menu")]])

def pending_req(tg, kind):
    return db.q("SELECT id FROM requests WHERE tg_id=? AND kind=? AND status='pending'", (tg, kind), one=True)

async def manual_req(ctx, u, kind, amount, usd, ref, details):
    rid = db.x("INSERT INTO requests(tg_id,kind,method,amount,usd,ref) VALUES(?,?,'manual',?,?,?)", (u["tg_id"], kind, amount, usd, ref))[1]
    if kind == "gdep": db.log(u["tg_id"], "deposit_game", -usd, int(amount), "pending", note=f"#{rid}")
    try:
        await ctx.bot.send_message(ADMIN_ID, f"🛎 طلب {ops.KINDS[kind]} #{rid}\nالمستخدم: {u['tg_id']}\n{details}\n\nنفّذه من لوحة الكاشير ثم اضغط موافقة.",
                                   reply_markup=M([[b("✅ تم التنفيذ", f"approve_{rid}"), b("❌ رفض", f"reject_{rid}")]]))
    except Exception as e: log.warning("notify admin: %s", e)
    return rid

async def ensure_pid(u):
    """حسابات أُنشئت يدوياً: نجلب رقم اللاعب عند العودة للوضع التلقائي."""
    if u["player_id"] != "manual": return u
    pid = await asyncio.to_thread(api.find_player_id, u["game_login"])
    if pid: db.x("UPDATE users SET player_id=? WHERE tg_id=?", (pid, u["tg_id"]))
    return db.get_user(u["tg_id"])

async def do_deposit(ctx, u, nsp):
    nsp, rate = int(nsp), db.site_rate()
    if rate <= 0: return "⚠️ سعر الصرف غير مضبوط، تواصل مع الإدارة."
    usd = math.ceil(nsp / rate * 100 - 1e-6) / 100
    if usd < db.getf("min_deposit"): return f"❌ أقل مبلغ للشحن {db.getf('min_deposit'):g}$ (≈ {math.ceil(db.getf('min_deposit') * rate):,} NSP)"
    if ops.manual() and pending_req(u["tg_id"], "gdep"): return "⏳ لديك طلب شحن قيد التنفيذ، انتظر إتمامه."
    if not ops.manual():
        u = await ensure_pid(u)
        if u["player_id"] == "manual": return "❌ تعذر ربط حسابك، تواصل مع الدعم."
    if not db.wallet_take(u["tg_id"], usd): return f"❌ رصيدك غير كافٍ. المطلوب {usd}$ ورصيدك {fresh(u)['wallet']:.2f}$"
    if ops.manual():
        rid = await manual_req(ctx, u, "gdep", nsp, usd, u["game_login"], f"اشحن الحساب {u['game_login']} بمبلغ {nsp:,} NSP")
        return f"⏳ استلمنا طلبك #{rid}. خُصم {usd}$ وسيصلك إشعار عند الشحن."
    tid = db.log(u["tg_id"], "deposit_game", -usd, nsp, "pending")  # يُسجَّل قبل الطلب
    ok, err = await asyncio.to_thread(api.deposit, u["player_id"], nsp)
    if ok:
        db.x("UPDATE tx SET status='done' WHERE id=?", (tid,))
        return f"✅ تمت العملية بنجاح: {nsp:,} NSP في حسابك (خُصم {usd}$)."
    if ok is False:
        db.wallet_add(u["tg_id"], usd); db.x("UPDATE tx SET status='failed', usd=0, note=? WHERE id=?", (err, tid))
        await notify_admin(ctx, f"⚠️ فشل إيداع {nsp} NSP للمستخدم {u['tg_id']}: {err}")
        return "❌ فشلت العملية وأُعيد رصيدك كاملاً."
    return await unknown(ctx, u, tid, "إيداع", nsp, err)

async def unknown(ctx, u, tid, what, nsp, err):
    db.x("UPDATE tx SET status='unknown', note=? WHERE id=?", (err, tid))
    await notify_admin(ctx, f"❗ {what} مجهول النتيجة #{tid}: {nsp} NSP للمستخدم {u['tg_id']}. تحقق من الموقع ثم احسمه من الداشبورد ← المعاملات.")
    return "⏳ لم يصلنا تأكيد من الموقع. عمليتك قيد المراجعة ولا تعِد المحاولة."

async def do_withdraw(ctx, u, nsp):
    nsp, rate = int(nsp), db.site_rate()
    if rate <= 0: return "⚠️ سعر الصرف غير مضبوط، تواصل مع الإدارة."
    if nsp / rate < db.getf("min_withdraw"): return f"❌ أقل مبلغ للسحب {db.getf('min_withdraw'):g}$ (≈ {math.ceil(db.getf('min_withdraw') * rate):,} NSP)"
    if ops.manual():
        if pending_req(u["tg_id"], "gwd"): return "⏳ لديك طلب سحب قيد التنفيذ، انتظر إتمامه."
        usd = math.floor(nsp / rate * 100 + 1e-6) / 100
        rid = await manual_req(ctx, u, "gwd", nsp, usd, u["game_login"], f"اسحب {nsp:,} NSP من الحساب {u['game_login']}")
        return f"⏳ استلمنا طلبك #{rid}. يُضاف {usd}$ إلى محفظتك بعد تنفيذ السحب."
    u = await ensure_pid(u)
    bal = await asyncio.to_thread(api.player_balance, u["player_id"])
    if bal is None: return "❌ تعذر الاتصال بالخدمة، حاول لاحقاً."
    if bal < nsp: return f"❌ رصيد حسابك {int(bal):,} NSP فقط."
    usd = math.floor(nsp / rate * 100 + 1e-6) / 100
    tid = db.log(u["tg_id"], "withdraw_game", usd, -nsp, "pending")
    ok, err = await asyncio.to_thread(api.withdraw, u["player_id"], nsp)
    if ok:
        db.wallet_add(u["tg_id"], usd); db.x("UPDATE tx SET status='done' WHERE id=?", (tid,))
        return f"✅ تم سحب {nsp:,} NSP وإضافة {usd}$ إلى محفظتك."
    if ok is False:
        db.x("UPDATE tx SET status='failed', usd=0, note=? WHERE id=?", (err, tid))
        await notify_admin(ctx, f"⚠️ فشل سحب {nsp} NSP للمستخدم {u['tg_id']}: {err}")
        return "❌ تعذر تنفيذ السحب. حاول لاحقاً."
    return await unknown(ctx, u, tid, "سحب", nsp, err)

async def do_gift_redeem(ctx, u, code):
    amt = db.redeem_gift(code, u["tg_id"])
    return f"🎉 تمت إضافة {amt:.2f}$ إلى محفظتك." if amt else "❌ الكود غير صحيح، أو مستخدم، أو ليس مخصصاً لحسابك."

# ---------------------------------------------------------------- شحن المحفظة (يدوي بموافقة الأدمن)
T_METHOD, T_REF, T_AMT, T_OK = range(10, 14)
def req_text(rid):
    r = db.q("SELECT r.*, u.game_login, u.tg_username FROM requests r LEFT JOIN users u USING(tg_id) WHERE r.id=?", (rid,), one=True)
    name, cur, _ = METHODS[r["method"]]
    lines = [f"🆕 طلب {'شحن' if r['kind'] == 'topup' else 'سحب'} #{rid}", f"👤 العضو: {r['tg_id']} @{r['tg_username'] or '—'} ({r['game_login'] or '—'})",
             f"📌 الطريقة: {name}", f"💰 المبلغ: {r['amount']:,.0f} {cur} (≈ {r['usd']}$)",
             f"{'🔢 رقم العملية' if r['kind'] == 'topup' else '📲 الحساب المستلم'}: {r['ref']}", f"📅 {r['created_at']}"]
    return "\n".join(lines)

async def send_request_to_admin(ctx, rid):
    await notify_admin(ctx, req_text(rid), M([[b("✅ تأكيد", f"approve_{rid}"), b("❌ رفض", f"reject_{rid}")]]))

async def tp_start(update: Update, ctx):
    await update.callback_query.answer()
    if not await gate(update): return END
    if not any(db.get(v[2]) for v in METHODS.values()):
        await say(update, "الشحن غير متاح حالياً. تواصل مع الدعم.", BACK); return END
    u = db.get_user(update.effective_user.id)
    await say(update, f"<blockquote>شحن رصيد البوت</blockquote>\n💰 الرصيد الخاص بك: {u['wallet']:g}$\n\nاشحن رصيدك في البوت عن طريق إحدى وسائل الدفع.\n\nحدود الشحن الخاصة بكل طريقة تظهر عند اختيارها.",
              methods_kb("tp", True), h=True); return T_METHOD

async def tp_method(update: Update, ctx):
    q = update.callback_query; await q.answer()
    k = q.data.split("_")[1]; name, cur, key = METHODS[k]
    addr = db.get(key)
    if not addr:
        await say(update, "هذه الطريقة غير متاحة حالياً.", BACK); return END
    ctx.user_data["tp"] = k
    mn, rate = db.getf("min_deposit"), db.getf("exchange_rate")
    lim = f"{mn:g}$" + (f" (≈ {math.ceil(mn * rate):,} SYP)" if cur == "SYP" else "")
    await say(update, f"{name}\n\nأرسل المبلغ إلى:\n<code>{html.escape(addr)}</code>\n\nأقل قيمة للشحن {lim}. أي قيمة أقل لا يمكن شحنها أو استرجاعها.\n\n"
                      "ثم أدخل <b>رقم عملية التحويل</b> 👇", BACK, h=True)
    return T_REF

async def tp_ref(update: Update, ctx):
    ref = update.message.text.strip()[:64]
    if db.q("SELECT 1 FROM requests WHERE kind='topup' AND ref=? AND status!='rejected'", (ref,), one=True):
        await update.message.reply_text("❌ رقم العملية مستخدم سابقاً. تحقق منه وأعد إدخاله:"); return T_REF
    ctx.user_data["tp_ref"] = ref
    cur = METHODS[ctx.user_data["tp"]][1]
    await update.message.reply_text(f"أدخل المبلغ الذي أرسلته ({'بالليرة السورية' if cur == 'SYP' else 'بالدولار'}):"); return T_AMT

async def tp_amount(update: Update, ctx):
    k = ctx.user_data["tp"]; name, cur, _ = METHODS[k]
    try: amt = float(update.message.text.replace(",", "").strip())
    except ValueError:
        await update.message.reply_text("أدخل رقماً صحيحاً."); return T_AMT
    rate = db.getf("exchange_rate")
    if not math.isfinite(amt): amt = 0
    usd = round(amt if cur == "USD" else amt / rate, 2) if rate > 0 else 0
    if usd < db.getf("min_deposit"):
        await update.message.reply_text(f"❌ أقل قيمة للشحن {db.getf('min_deposit'):g}$. أدخل مبلغاً أكبر:"); return T_AMT
    ctx.user_data.update(tp_amt=amt, tp_usd=usd)
    await update.message.reply_text(f"📋 ملخص الطلب\n\n{name}\nرقم العملية: {ctx.user_data['tp_ref']}\nالمبلغ: {amt:,.0f} {cur}\nيعادل: {usd}$",
                                    reply_markup=M([[b("تأكيد ✅", "tp_ok"), b("إلغاء", "tp_no")]]))
    return T_OK

async def tp_confirm(update: Update, ctx):
    q = update.callback_query; await q.answer()
    u = await gate(update)
    if not u: return END
    if q.data == "tp_no":
        ctx.user_data.clear(); await say(update, "تم إلغاء الطلب.", BACK); return END
    d = ctx.user_data
    if "tp_ref" not in d or "tp_usd" not in d:
        await say(update, "انتهت صلاحية الطلب. ابدأ من جديد.", BACK); return END
    if db.q("SELECT 1 FROM requests WHERE kind='topup' AND ref=? AND status!='rejected'", (d["tp_ref"],), one=True):
        await say(update, "❌ رقم العملية مستخدم سابقاً.", BACK); return END
    rid = db.x("INSERT INTO requests(tg_id,kind,method,amount,usd,ref) VALUES(?,?,?,?,?,?)", (u["tg_id"], "topup", d["tp"], d["tp_amt"], d["tp_usd"], d["tp_ref"]))[1]
    await send_request_to_admin(ctx, rid)
    d.clear()
    await say(update, f"✅ تم إرسال طلبك #{rid} للمراجعة. سيتم إشعارك عند الموافقة أو الرفض.", BACK); return END

# ---------------------------------------------------------------- سحب الرصيد (يدوي بموافقة الأدمن)
P_METHOD, P_DEST, P_AMT, P_OK = range(20, 24)
async def po_start(update: Update, ctx):
    await update.callback_query.answer()
    if not await gate(update): return END
    await say(update, "📤 سحب رصيد\n\nاختر طريقة الاستلام:", methods_kb("po")); return P_METHOD

async def po_method(update: Update, ctx):
    q = update.callback_query; await q.answer()
    k = q.data.split("_")[1]; ctx.user_data["po"] = k
    hint = {"syr": "رقم سيريتل كاش الذي تريد استلام أرباحك عليه", "shs": "معرّف حساب شام كاش المستلم", "shu": "معرّف حساب شام كاش المستلم", "usdt": "عنوان محفظتك USDT على شبكة TRC20"}[k]
    await say(update, f"{METHODS[k][0]}\n\nأرسل {hint}:", BACK); return P_DEST

async def po_dest(update: Update, ctx):
    ctx.user_data["po_dest"] = update.message.text.strip()[:64]
    u = db.get_user(update.effective_user.id)
    await update.message.reply_text(f"💼 رصيد محفظتك: {u['wallet']:.2f}$\nأدخل المبلغ المراد سحبه بالدولار (الحد الأدنى {db.getf('min_withdraw'):g}$):"); return P_AMT

async def po_amount(update: Update, ctx):
    u = db.get_user(update.effective_user.id); k = ctx.user_data["po"]; name, cur, _ = METHODS[k]
    try: usd = round(float(update.message.text.replace(",", "").strip()), 2)
    except ValueError:
        await update.message.reply_text("أدخل رقماً صحيحاً."); return P_AMT
    if usd < db.getf("min_withdraw"):
        await update.message.reply_text(f"❌ أقل مبلغ للسحب {db.getf('min_withdraw'):g}$."); return P_AMT
    if usd > u["wallet"]:
        await update.message.reply_text(f"❌ رصيدك {u['wallet']:.2f}$ فقط."); return P_AMT
    amt = usd if cur == "USD" else round(usd * db.getf("exchange_rate"))
    ctx.user_data.update(po_usd=usd, po_amt=amt)
    await update.message.reply_text(f"📋 ملخص السحب\n\n{name}\nالحساب المستلم: {ctx.user_data['po_dest']}\nالمبلغ: {usd}$\nستستلم ≈ {amt:,.0f} {cur}",
                                    reply_markup=M([[b("تأكيد ✅", "po_ok"), b("إلغاء", "po_no")]])); return P_OK

async def po_confirm(update: Update, ctx):
    q = update.callback_query; await q.answer()
    u = await gate(update)
    if not u: return END
    d = ctx.user_data
    if q.data == "po_no":
        d.clear(); await say(update, "تم إلغاء الطلب.", BACK); return END
    if "po_usd" not in d or "po_dest" not in d:
        await say(update, "انتهت صلاحية الطلب. ابدأ من جديد.", BACK); return END
    if not db.wallet_take(u["tg_id"], d["po_usd"]):
        await say(update, "❌ رصيدك غير كافٍ.", BACK); return END
    rid = db.x("INSERT INTO requests(tg_id,kind,method,amount,usd,ref) VALUES(?,?,?,?,?,?)", (u["tg_id"], "payout", d["po"], d["po_amt"], d["po_usd"], d["po_dest"]))[1]
    db.log(u["tg_id"], "payout", -d["po_usd"], 0, "pending", f"#{rid}")
    await send_request_to_admin(ctx, rid)
    usd = d["po_usd"]; d.clear()
    await say(update, f"✅ تم استلام طلب السحب #{rid} وحُجز {usd}$ من محفظتك.\nتتم المعالجة خلال مدة أقصاها نصف ساعة.", BACK); return END

# ---------------------------------------------------------------- قبول/رفض الأدمن من تيليغرام
async def admin_decide(update: Update, ctx):
    q = update.callback_query
    if update.effective_user.id != ADMIN_ID:
        await q.answer("غير مصرّح لك.", show_alert=True); return
    action, rid = q.data.split("_"); await q.answer()
    st, r = ops.decide(int(rid), action)
    if st == "missing": await q.edit_message_text("❌ الطلب غير موجود."); return
    if st == "already": await q.edit_message_reply_markup(None); await q.message.reply_text(f"سبق البتّ في الطلب #{rid}."); return
    await q.edit_message_text(q.message.text + ("\n\n✅ تمت الموافقة" if action == "approve" else "\n\n❌ تم الرفض"))
    try: await ctx.bot.send_message(r["tg_id"], ops.user_message(r, action))
    except Exception as e: log.warning("notify user: %s", e)

# ---------------------------------------------------------------- إهداء الرصيد
G_TO, G_AMT = range(30, 32)
async def gift_start(update: Update, ctx):
    await update.callback_query.answer()
    u = await gate(update)
    if not u: return END
    n = db.q("SELECT count(*) FROM tx WHERE tg_id=? AND kind='gift_send' AND date(created_at)=date('now','localtime')", (u["tg_id"],), one=True)[0] + 1
    await say(update, f"🎁 إهداء رصيد\n\nهذه العملية رقم {n} لليوم، وتُقتطع عمولة {db.getf('gift_fee_percent'):g}% من المبلغ المرسل.\n\n"
                      f"معرّفك: {u['tg_id']}\nأرسل معرّف تيليغرام (رقم) للشخص الذي تريد إهداءه.\nيجد المستخدم معرّفه بالأمر /balance", BACK)
    return G_TO

async def gift_to(update: Update, ctx):
    t = update.message.text.strip()
    if not t.isdigit() or int(t) == update.effective_user.id:
        await update.message.reply_text("❌ أدخل معرّفاً رقمياً صحيحاً لشخص آخر."); return G_TO
    if fresh(db.get_user(update.effective_user.id))["wallet"] <= 0:
        await say(update, "ليس لديك رصيد للإهداء.", BACK); return END
    ctx.user_data["gift_to"] = int(t)
    await update.message.reply_text("أدخل المبلغ المراد إهداؤه بالدولار:"); return G_AMT

async def gift_amount(update: Update, ctx):
    u = db.get_user(update.effective_user.id)
    try: amt = round(float(update.message.text.replace(",", "").strip()), 2)
    except ValueError: amt = 0
    if not math.isfinite(amt) or amt <= 0:
        await update.message.reply_text("أدخل مبلغاً صحيحاً."); return G_AMT
    if not db.wallet_take(u["tg_id"], amt):
        await say(update, "❌ ليس معك رصيد كافٍ. يرجى تعبئة الرصيد.", BACK); return END
    fee = round(amt * db.getf("gift_fee_percent") / 100, 2)
    code = db.create_gift(round(amt - fee, 2), u["tg_id"], ctx.user_data["gift_to"])
    db.log(u["tg_id"], "gift_send", -amt, note=f"إلى {ctx.user_data['gift_to']}")
    ctx.user_data.clear()
    await say(update, f"✅ تمت العملية بنجاح!\n\nكود الهدية:\n<code>{code}</code>\n\nيستطيع المستلم وحده استخدامه من «كود هدية».", BACK, h=True)
    return END

# ---------------------------------------------------------------- رسالة للأدمن (نص أو صورة)
MSG = 40
async def msg_start(update: Update, ctx):
    await update.callback_query.answer()
    if not await gate(update): return END
    await say(update, "📨 اكتب رسالتك للإدارة، أو أرسل صورة (مع تعليق إن أردت):", BACK); return MSG

async def msg_recv(update: Update, ctx):
    u = await gate(update)
    if not u: return END
    m = update.message
    if m.photo:
        text = "📷 صورة" + (f": {m.caption}" if m.caption else "")
        mid = db.x("INSERT INTO messages(tg_id,text) VALUES(?,?)", (u["tg_id"], text[:2000]))[1]
        try: await ctx.bot.send_photo(ADMIN_CHAT, m.photo[-1].file_id, caption=f"📨 رسالة #{mid} من {u['tg_id']} (@{u['tg_username']})\n{m.caption or ''}"[:1000])
        except Exception as e: log.warning("send_photo: %s", e)
    else:
        mid = db.x("INSERT INTO messages(tg_id,text) VALUES(?,?)", (u["tg_id"], m.text[:2000]))[1]
        await notify_admin(ctx, f"📨 رسالة #{mid} من {u['tg_id']} (@{u['tg_username']}):\n{m.text[:800]}")
    await say(update, "✅ وصلت رسالتك للإدارة وسنرد عليك هنا.", BACK); return END

# ---------------------------------------------------------------- الأخطاء + التجميع
async def on_error(update, ctx):
    log.error("خطأ غير متوقع", exc_info=ctx.error)
    if isinstance(update, Update) and update.effective_chat:
        try: await update.effective_chat.send_message("⚠️ حدث خطأ غير متوقع. حاول مرة أخرى، وإن تكرر تواصل مع الدعم.")
        except Exception: pass

def build() -> Application:
    app = Application.builder().token(os.environ["BOT_TOKEN"]).post_init(_post_init).build()
    cq, msg = CallbackQueryHandler, MessageHandler
    async def leave(update, ctx):
        await simple_cb(update, ctx); return END
    entries = [cq(create_entry, pattern="^create_account$"), cq(tp_start, pattern="^deposit$"), cq(po_start, pattern="^withdrawal$"),
               cq(gift_start, pattern="^send_gift$"), cq(msg_start, pattern="^admin_message$")]
    states = {S_USER: [msg(TXT, got_username)], S_PASS: [msg(TXT, got_password)],
              T_METHOD: [cq(tp_method, pattern="^tp_")], T_REF: [msg(TXT, tp_ref)], T_AMT: [msg(TXT, tp_amount)], T_OK: [cq(tp_confirm, pattern="^tp_(ok|no)$")],
              P_METHOD: [cq(po_method, pattern="^po_")], P_DEST: [msg(TXT, po_dest)], P_AMT: [msg(TXT, po_amount)], P_OK: [cq(po_confirm, pattern="^po_(ok|no)$")],
              G_TO: [msg(TXT, gift_to)], G_AMT: [msg(TXT, gift_amount)], MSG: [msg(TXT | filters.PHOTO, msg_recv)]}
    for state, data, args in ((50, "deposit_account", (lambda: f"📥 أدخل المبلغ (NSP) المراد تحويله إلى حسابك.\nللتوضيح: 10,000 NSP = {10000 * db.getf('syp_per_nsp'):,.0f} ليرة.", do_deposit)),
                              (51, "withdrawal_account", ("📤 أدخل المبلغ (NSP) المراد سحبه من حسابك:", do_withdraw)),
                              (52, "reseive_gift", ("🔑 أدخل كود الهدية:", do_gift_redeem, False, False))):
        entry, recv = one_step(state, *args)
        entries.append(cq(entry, pattern=f"^{data}$")); states[state] = [msg(TXT, recv)]
    cmds = [CommandHandler(n, f) for n, f in (("start", start), ("cancel", start), ("balance", balance_cmd),
                                               ("profile", profile_cmd), ("help", help_cmd), ("account", account_cmd))]
    app.add_handler(msg(filters.CONTACT, got_contact))
    app.add_handler(CH(entry_points=entries, states=states, allow_reentry=True, conversation_timeout=900,
                       fallbacks=cmds + [cq(leave, pattern=r"^(?!(approve|reject)_)")]))
    for h in cmds: app.add_handler(h)
    app.add_handler(cq(admin_decide, pattern=r"^(approve|reject)_\d+$"))
    app.add_handler(cq(simple_cb))
    app.add_error_handler(on_error)
    return app

async def _post_init(app):
    try: await app.bot.set_my_name(TITLE)
    except Exception as e: log.warning("set_my_name: %s", e)
    await app.bot.set_my_commands([BotCommand("start", "بدء"), BotCommand("balance", "الأرصدة"),
                                   BotCommand("help", "مساعدة"), BotCommand("profile", "ملفي")])
