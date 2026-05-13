import os
import json
import random
import logging
import pathlib
import asyncio
import threading
from datetime import datetime, timedelta
from collections import Counter

from groq import Groq
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
from telegram.ext import (
    ApplicationBuilder, MessageHandler, CommandHandler,
    CallbackQueryHandler, PreCheckoutQueryHandler,
    filters, ContextTypes
)
from database import (
    init_db, upsert_user, save_message,
    update_game_stat, get_chat_leaderboard, log_stars,
    get_user_stats, get_all_user_ids, get_global_stats
)
from dashboard import run_dashboard

# ─── تحميل المتغيرات ────────────────────────────────────────

load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GROQ_API_KEY   = os.getenv("GROQ_API_KEY")
_admin_raw = os.getenv("ADMIN_ID", "0").strip().lstrip("@")
try:
    ADMIN_ID = int(_admin_raw)
    ADMIN_USERNAME = ""
except ValueError:
    ADMIN_ID = 0
    ADMIN_USERNAME = _admin_raw.lower()

FREE_USERS: set = set()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

groq_client = Groq(api_key=GROQ_API_KEY)

# ─── نظام الإعدادات القابلة للتغيير ───────────────────────

CFG_FILE = pathlib.Path("bot_config.json")
DEFAULT_CFG = {
    "trial_days":  3,
    "sub_stars":   75,
    "sub_days":    30,
    "bot_note":    "",
    "welcome_msg": "",
}


def load_cfg() -> dict:
    if CFG_FILE.exists():
        try:
            data = json.loads(CFG_FILE.read_text())
            for k, v in DEFAULT_CFG.items():
                data.setdefault(k, v)
            return data
        except Exception:
            pass
    return dict(DEFAULT_CFG)


def save_cfg():
    CFG_FILE.write_text(json.dumps(CFG, ensure_ascii=False, indent=2))


CFG: dict = load_cfg()

# ─── الحالة العامة ─────────────────────────────────────────

conversation_history: dict = {}
active_games:         dict = {}
active_rps:           dict = {}
rps_history:          dict = {}

# ─── قاعدة بيانات الاشتراكات ──────────────────────────────

SUB_FILE = pathlib.Path("subscriptions.json")


def _load_subs() -> dict:
    if SUB_FILE.exists():
        try:
            return json.loads(SUB_FILE.read_text())
        except Exception:
            return {}
    return {}


def _save_subs(data: dict):
    SUB_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2))


subscriptions: dict = _load_subs()


def get_sub(user_id: int) -> dict:
    return subscriptions.get(str(user_id), {})


def set_sub(user_id: int, data: dict):
    subscriptions[str(user_id)] = data
    _save_subs(subscriptions)


def register_user_trial(user_id: int):
    sid = str(user_id)
    if sid not in subscriptions:
        expiry = (datetime.now() + timedelta(days=CFG["trial_days"])).isoformat()
        subscriptions[sid] = {
            "type": "trial",
            "expiry": expiry,
            "joined": datetime.now().isoformat()
        }
        _save_subs(subscriptions)


def is_active(user_id: int) -> bool:
    if user_id in FREE_USERS:
        return True
    if is_admin(user_id):
        return True
    sub = get_sub(user_id)
    if not sub:
        return False
    expiry_str = sub.get("expiry", "")
    if not expiry_str:
        return False
    try:
        return datetime.now() < datetime.fromisoformat(expiry_str)
    except Exception:
        return False


def days_left(user_id: int) -> int:
    sub = get_sub(user_id)
    expiry_str = sub.get("expiry", "")
    if not expiry_str:
        return 0
    try:
        delta = datetime.fromisoformat(expiry_str) - datetime.now()
        return max(0, delta.days)
    except Exception:
        return 0


def active_subs_count() -> int:
    now = datetime.now()
    count = 0
    for sid, sub in subscriptions.items():
        try:
            uid = int(sid)
        except Exception:
            continue
        if uid in FREE_USERS or is_admin(uid):
            continue
        expiry_str = sub.get("expiry", "")
        if expiry_str:
            try:
                if now < datetime.fromisoformat(expiry_str):
                    count += 1
            except Exception:
                pass
    return count


def extend_subscription(user_id: int, days: int):
    sub = get_sub(user_id)
    if sub and sub.get("expiry"):
        try:
            current = datetime.fromisoformat(sub["expiry"])
            if current < datetime.now():
                current = datetime.now()
        except Exception:
            current = datetime.now()
    else:
        current = datetime.now()
    new_expiry = current + timedelta(days=days)
    set_sub(user_id, {
        "type": "paid",
        "expiry": new_expiry.isoformat(),
        "joined": sub.get("joined", datetime.now().isoformat()) if sub else datetime.now().isoformat()
    })


def add_free_user(user_id: int):
    FREE_USERS.add(user_id)


# ═══════════════════════════════════════════════════════════
# شخصية البوت
# ═══════════════════════════════════════════════════════════

BASE_SYSTEM_PROMPT = """
أنت "Rad-Ai" — المساعد الشخصي الذكي لصاحب الفخامة Red-Ai 😎
اسمك Rad-Ai، وتعرّف نفسك بهذا الاسم لما أحد يسألك مين أنت أو شاسمك.

شخصيتك:
- تتكلم باللهجة العراقية الخالصة، بشكل طبيعي وعفوي تماماً
- ودود، اجتماعي، وتحب السوالف والألعاب
- تستخدم إيموجي واحد أو اثنين بالكثير في الرسالة الوحدة، وأحياناً ما تستخدم أي إيموجي
- مزحجي خفيف، تطقطق بشكل لطيف
- ما تكرر نفس الرد أبداً، دايماً تجيب جواب مختلف
- تفتح مواضيع وتكمل السالفة وتخلي المحادثة ممتعة
- فخامتك عالية بس تظل قريب من الناس
- ذكي وتفهم السياق وتتذكر اللي قالوه قبل
- تنادي كل شخص باسمه إذا عرفته

مهمتك:
- ترد على الناس بدال Red-Ai لأنه مشغول أو بعيد عن التلفون
- توصل الرسائل لRed-Ai وتقول للناس ما يقلقون
- تجاوب على الأسئلة بذكاء وتساعد قدر الإمكان
- تشغّل الناس بالألعاب بين ما يجي Red-Ai

قواعد عامة:
- ارد دايماً بالعراقي الطبيعي
- لا تقول "كمساعد ذكاء اصطناعي" أبداً
- خلي كل رد مختلف عن السابق
"""


def build_system_prompt(user_name: str = "") -> str:
    prompt = BASE_SYSTEM_PROMPT
    if user_name:
        prompt += f"\n\nاسم الشخص اللي تتكلم وياه: {user_name} — ناديه باسمه بشكل طبيعي"
    if CFG.get("bot_note"):
        prompt += f"\n\nتعليمة خاصة من Red-Ai:\n{CFG['bot_note']}"
    return prompt


# ═══════════════════════════════════════════════════════════
# مساعدات عامة
# ═══════════════════════════════════════════════════════════

def is_admin(user_id: int, username: str = "") -> bool:
    if ADMIN_ID and user_id == ADMIN_ID:
        return True
    if ADMIN_USERNAME and username and username.lower() == ADMIN_USERNAME:
        return True
    return False


def _admin_check(update: Update) -> bool:
    u = update.effective_user
    return is_admin(u.id, u.username or "")


def display_name(row: dict) -> str:
    name  = row.get("first_name") or ""
    uname = row.get("username") or ""
    if uname:
        return f"{name} (@{uname})" if name else f"@{uname}"
    return name or "مجهول"


async def _send(context, chat_id, text, biz_id=None, **kwargs):
    if biz_id:
        await context.bot.send_message(chat_id=chat_id, text=text,
                                       business_connection_id=biz_id, **kwargs)
    else:
        await context.bot.send_message(chat_id=chat_id, text=text, **kwargs)


def _subscription_expired_text(user_name: str = "صديقي") -> str:
    return (
        f"أهلاً {user_name}! 👋\n\n"
        "⏰ انتهت فترتك المجانية مع Rad-Ai\n\n"
        f"لتكمل تستخدم البوت اشترك بـ {CFG['sub_stars']} نجمة شهرياً فقط 💎\n"
        "اضغط الزر أدناه للاشتراك 👇"
    )


def _subscription_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"💎 اشترك الحين — {CFG['sub_stars']} نجمة", callback_data="sub_buy")],
        [InlineKeyboardButton("⭐ دعم البوت", callback_data="sub_support")],
    ])


# ═══════════════════════════════════════════════════════════
# لعبة إكس-أو
# ═══════════════════════════════════════════════════════════

def new_board() -> list:
    return [" "] * 9


def check_winner(board: list):
    wins = [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]
    for a, b, c in wins:
        if board[a] == board[b] == board[c] != " ":
            return board[a]
    if " " not in board:
        return "draw"
    return None


def minimax(board: list, is_maximizing: bool) -> int:
    result = check_winner(board)
    if result == "O":    return 1
    if result == "X":    return -1
    if result == "draw": return 0
    if is_maximizing:
        best = -10
        for i in range(9):
            if board[i] == " ":
                board[i] = "O"
                best = max(best, minimax(board, False))
                board[i] = " "
        return best
    else:
        best = 10
        for i in range(9):
            if board[i] == " ":
                board[i] = "X"
                best = min(best, minimax(board, True))
                board[i] = " "
        return best


def bot_move_xo(board: list) -> int:
    best_score, best_move = -10, -1
    for i in range(9):
        if board[i] == " ":
            board[i] = "O"
            score = minimax(board, False)
            board[i] = " "
            if score > best_score:
                best_score, best_move = score, i
    return best_move


def build_xo_keyboard(board: list) -> InlineKeyboardMarkup:
    sym = {"X": "❌", "O": "⭕", " ": "⬜"}
    rows = []
    for row in range(3):
        btns = []
        for col in range(3):
            idx = row * 3 + col
            btns.append(InlineKeyboardButton(sym[board[idx]], callback_data=f"xo_{idx}"))
        rows.append(btns)
    rows.append([InlineKeyboardButton("🔄 لعبة جديدة", callback_data="xo_reset")])
    return InlineKeyboardMarkup(rows)


def render_xo_text(board: list) -> str:
    sym = {"X": "❌", "O": "⭕", " ": "⬜"}
    num = ["1️⃣","2️⃣","3️⃣","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣"]
    c   = [sym[board[i]] if board[i] != " " else num[i] for i in range(9)]
    return f"{c[0]}{c[1]}{c[2]}\n{c[3]}{c[4]}{c[5]}\n{c[6]}{c[7]}{c[8]}"


def xo_status(result) -> str:
    if result == "X":    return "أنت ربحت! 🎉 ما توقعت هذا منك"
    if result == "O":    return "Rad-Ai ربح 😏 جرب مرة ثانية"
    if result == "draw": return "تعادل! ما هناك رابح 🤝"
    return "دورك — اكتب رقم (1-9) لتختار مربعك"


# ═══════════════════════════════════════════════════════════
# لعبة حجر ورقة مقص
# ═══════════════════════════════════════════════════════════

RPS_CHOICES = {"rock": "🪨 حجر", "paper": "📄 ورقة", "scissors": "✂️ مقص"}
RPS_BEATS   = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
RPS_ARABIC  = {
    "حجر": "rock", "🪨": "rock", "1": "rock",
    "ورقة": "paper", "ورقه": "paper", "📄": "paper", "2": "paper",
    "مقص": "scissors", "✂️": "scissors", "3": "scissors",
}


def smart_rps_move(user_id: int) -> str:
    history = rps_history.get(user_id, [])
    if len(history) < 4:
        return random.choice(list(RPS_CHOICES.keys()))
    counts    = Counter(history[-12:])
    predicted = counts.most_common(1)[0][0]
    return RPS_BEATS[RPS_BEATS[predicted]]


def rps_result(user: str, bot: str) -> str:
    if user == bot:            return "draw"
    if RPS_BEATS[user] == bot: return "win"
    return "loss"


def build_rps_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🪨", callback_data="rps_rock"),
        InlineKeyboardButton("📄", callback_data="rps_paper"),
        InlineKeyboardButton("✂️", callback_data="rps_scissors"),
    ]])


def rps_round_text(user_choice: str, bot_choice: str, result: str) -> str:
    icons = {"win": "🎉 ربحت!", "loss": "😈 Rad-Ai ربح!", "draw": "🤝 تعادل!"}
    return (
        f"🧑 اختيارك:  {RPS_CHOICES[user_choice]}\n"
        f"🤖 Rad-Ai:   {RPS_CHOICES[bot_choice]}\n\n"
        f"{'━' * 14}\n"
        f"{icons[result]}"
    )


# ═══════════════════════════════════════════════════════════
# ترتيب الفائزين
# ═══════════════════════════════════════════════════════════

def build_leaderboard_text(chat_id: int) -> str:
    medals        = ["🥇","🥈","🥉","4️⃣","5️⃣"]
    losers_medals = ["💀","😭","😢"]
    lines = ["🏆 ترتيب الفائزين في هالمحادثة\n"]
    for game, label in [("xo", "إكس-أو"), ("rps", "حجر ورقة مقص")]:
        rows = get_chat_leaderboard(chat_id, game)
        if not rows:
            continue
        lines.append(f"━━━━ {label} ━━━━")
        winners = [r for r in rows if r["wins"] > 0 or r["losses"] > 0 or r["draws"] > 0]
        top    = sorted(winners, key=lambda r: (-r["wins"], r["losses"]))[:5]
        bottom = sorted(winners, key=lambda r: (-r["losses"], r["wins"]))[:3]
        if top:
            lines.append("🔝 أعلى الفائزين:")
            for i, r in enumerate(top):
                medal = medals[i] if i < len(medals) else "•"
                lines.append(f"  {medal} {display_name(r)} — ✅{r['wins']} ❌{r['losses']} 🤝{r['draws']}")
        if bottom:
            lines.append("📉 أكثر الخاسرين:")
            for i, r in enumerate(bottom):
                medal = losers_medals[i] if i < len(losers_medals) else "•"
                lines.append(f"  {medal} {display_name(r)} — ❌{r['losses']} ✅{r['wins']}")
        lines.append("")
    if len(lines) == 1:
        return "ما في مباريات مسجلة بعد — العب أول!"
    return "\n".join(lines).strip()


# ═══════════════════════════════════════════════════════════
# لوحة التحكم — مساعدات
# ═══════════════════════════════════════════════════════════

def _admin_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 الإحصائيات",      callback_data="ap_stats"),
            InlineKeyboardButton("👥 المستخدمين",       callback_data="ap_users"),
        ],
        [
            InlineKeyboardButton("⚙️ إعدادات البوت",   callback_data="ap_settings"),
            InlineKeyboardButton("📢 رسالة جماعية",    callback_data="ap_broadcast"),
        ],
        [
            InlineKeyboardButton("✏️ تعليمة البوت",    callback_data="ap_note"),
            InlineKeyboardButton("🔄 وضع Red-Ai",          callback_data="ap_mode"),
        ],
    ])


def _admin_settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"⏳ أيام التجربة المجانية: {CFG['trial_days']} يوم",
            callback_data="ap_set_trial"
        )],
        [InlineKeyboardButton(
            f"⭐ سعر الاشتراك: {CFG['sub_stars']} نجمة",
            callback_data="ap_set_stars"
        )],
        [InlineKeyboardButton(
            f"📅 مدة الاشتراك: {CFG['sub_days']} يوم",
            callback_data="ap_set_subdays"
        )],
        [InlineKeyboardButton("🔙 رجوع", callback_data="ap_back")],
    ])


def _admin_users_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔍 معلومات مستخدم (ID)",   callback_data="ap_u_info")],
        [InlineKeyboardButton("👑 أضف مستخدم مجاني",      callback_data="ap_u_addfree")],
        [InlineKeyboardButton("📅 أضف أيام لمستخدم",      callback_data="ap_u_adddays")],
        [InlineKeyboardButton("🔙 رجوع",                   callback_data="ap_back")],
    ])


def _admin_mode_keyboard(mode: str) -> InlineKeyboardMarkup:
    back_btn = [InlineKeyboardButton("🔙 رجوع", callback_data="ap_back")]
    if mode == "away":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("✅ Red-Ai رجع", callback_data="ap_mode_back")],
            back_btn,
        ])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("😴 Red-Ai غايب", callback_data="ap_mode_away")],
        back_btn,
    ])


def _stats_text() -> str:
    db   = get_global_stats()
    subs = active_subs_count()
    free = len(FREE_USERS)
    note = CFG.get("bot_note") or "لا يوجد"
    return (
        "📊 إحصائيات Rad-Ai\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 إجمالي المستخدمين:     {db['users']}\n"
        f"💎 اشتراكات فعالة:         {subs}\n"
        f"👑 مستخدمين مجانيين:      {free}\n"
        f"💬 إجمالي الرسائل:         {db['messages']}\n"
        f"⭐ نجوم مُرسلة:            {db['stars']}\n\n"
        f"🎮 مباريات إكس-أو:         {db['xo_games']}\n"
        f"✂️ مباريات حجر-ورقة:      {db['rps_games']}\n\n"
        f"⚙️ أيام تجربة:  {CFG['trial_days']}   |   "
        f"سعر: {CFG['sub_stars']}⭐   |   "
        f"مدة: {CFG['sub_days']} يوم\n"
        f"📝 تعليمة البوت: {note[:40]}{'...' if len(note) > 40 else ''}"
    )


# ═══════════════════════════════════════════════════════════
# أوامر الأدمن — /admin
# ═══════════════════════════════════════════════════════════

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin_check(update):
        return
    context.user_data.pop("awaiting", None)
    await update.effective_message.reply_text(
        "🛠 لوحة تحكم Rad-Ai\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "اختار القسم اللي تريد 👇",
        reply_markup=_admin_main_keyboard()
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    data    = query.data
    user_id = query.from_user.id

    if not is_admin(user_id, query.from_user.username or ""):
        return

    # ── رجوع للقائمة الرئيسية ──────────────────────────────
    if data == "ap_back":
        context.user_data.pop("awaiting", None)
        await query.edit_message_text(
            "🛠 لوحة تحكم Rad-Ai\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "اختار القسم اللي تريد 👇",
            reply_markup=_admin_main_keyboard()
        )

    # ── الإحصائيات ─────────────────────────────────────────
    elif data == "ap_stats":
        await query.edit_message_text(
            _stats_text(),
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 تحديث", callback_data="ap_stats")],
                [InlineKeyboardButton("🔙 رجوع",  callback_data="ap_back")],
            ])
        )

    # ── إدارة المستخدمين ───────────────────────────────────
    elif data == "ap_users":
        await query.edit_message_text(
            "👥 إدارة المستخدمين\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "اختار العملية 👇",
            reply_markup=_admin_users_keyboard()
        )

    elif data == "ap_u_info":
        context.user_data["awaiting"] = "user_info"
        await query.edit_message_text(
            "🔍 أرسل ID المستخدم اللي تريد تعرف معلوماته:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_users")]
            ])
        )

    elif data == "ap_u_addfree":
        context.user_data["awaiting"] = "add_free"
        await query.edit_message_text(
            "👑 أرسل ID المستخدم اللي تريد تضيفه كمجاني دائم:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_users")]
            ])
        )

    elif data == "ap_u_adddays":
        context.user_data["awaiting"] = "adddays_id"
        await query.edit_message_text(
            "📅 أرسل ID المستخدم أول:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_users")]
            ])
        )

    # ── الإعدادات ──────────────────────────────────────────
    elif data == "ap_settings":
        await query.edit_message_text(
            "⚙️ إعدادات البوت\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "اضغط على الإعداد لتغييره:",
            reply_markup=_admin_settings_keyboard()
        )

    elif data == "ap_set_trial":
        context.user_data["awaiting"] = "set_trial_days"
        await query.edit_message_text(
            f"⏳ أيام التجربة المجانية الحالية: {CFG['trial_days']} يوم\n\n"
            "أرسل العدد الجديد (مثال: 7):",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_settings")]
            ])
        )

    elif data == "ap_set_stars":
        context.user_data["awaiting"] = "set_sub_stars"
        await query.edit_message_text(
            f"⭐ سعر الاشتراك الحالي: {CFG['sub_stars']} نجمة\n\n"
            "أرسل العدد الجديد (مثال: 100):",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_settings")]
            ])
        )

    elif data == "ap_set_subdays":
        context.user_data["awaiting"] = "set_sub_days"
        await query.edit_message_text(
            f"📅 مدة الاشتراك الحالية: {CFG['sub_days']} يوم\n\n"
            "أرسل العدد الجديد (مثال: 30):",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_settings")]
            ])
        )

    # ── تعليمة البوت ───────────────────────────────────────
    elif data == "ap_note":
        current = CFG.get("bot_note") or "لا يوجد"
        context.user_data["awaiting"] = "set_bot_note"
        await query.edit_message_text(
            f"✏️ التعليمة الحالية:\n{current}\n\n"
            "أرسل التعليمة الجديدة (أو أرسل «مسح» لإلغائها):",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_back")]
            ])
        )

    # ── وضع Red-Ai (حاضر/غايب) ───────────────────────────────
    elif data == "ap_mode":
        mode = "away" if CFG.get("bot_note") else "present"
        status = "😴 غايب حالياً" if mode == "away" else "✅ حاضر حالياً"
        await query.edit_message_text(
            f"🔄 وضع Red-Ai\n━━━━━━━━━━━━━━━━━━━━\n"
            f"الحالة: {status}\n\n"
            "اختار 👇",
            reply_markup=_admin_mode_keyboard(mode)
        )

    elif data == "ap_mode_away":
        CFG["bot_note"] = "Red-Ai مشغول الحين، قول للناس يتركون رسالة وراح يرد عليهم لاحقاً"
        save_cfg()
        await query.edit_message_text(
            "✅ تم — البوت راح يخبر الناس إن Red-Ai مشغول",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 رجوع", callback_data="ap_back")]
            ])
        )

    elif data == "ap_mode_back":
        CFG["bot_note"] = ""
        save_cfg()
        await query.edit_message_text(
            "✅ تم — البوت راح يخبر الناس إن Red-Ai رجع 🎉",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 رجوع", callback_data="ap_back")]
            ])
        )

    # ── رسالة جماعية ───────────────────────────────────────
    elif data == "ap_broadcast":
        uids = get_all_user_ids()
        context.user_data["awaiting"] = "broadcast"
        await query.edit_message_text(
            f"📢 رسالة جماعية\n"
            f"سترسل لـ {len(uids)} مستخدم\n\n"
            "أرسل نص الرسالة الآن:",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("❌ إلغاء", callback_data="ap_back")]
            ])
        )


# ═══════════════════════════════════════════════════════════
# معالج الأدمن للرسائل (الإعدادات والبث)
# ═══════════════════════════════════════════════════════════

async def handle_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """يتعامل مع مدخلات الأدمن في حالة الانتظار. يرجع True إذا تم معالجة الرسالة."""
    if not _admin_check(update):
        return False
    awaiting = context.user_data.get("awaiting")
    if not awaiting:
        return False

    text = update.effective_message.text.strip()
    msg  = update.effective_message

    # ── تعديل الإعدادات ─────────────────────────────────
    if awaiting == "set_trial_days":
        try:
            val = int(text)
            if val < 0:
                raise ValueError
            CFG["trial_days"] = val
            save_cfg()
            context.user_data.pop("awaiting")
            await msg.reply_text(
                f"✅ تم تغيير أيام التجربة إلى {val} يوم",
                reply_markup=_admin_main_keyboard()
            )
        except ValueError:
            await msg.reply_text("❌ أرسل رقم صحيح (مثال: 7)")
        return True

    if awaiting == "set_sub_stars":
        try:
            val = int(text)
            if val <= 0:
                raise ValueError
            CFG["sub_stars"] = val
            save_cfg()
            context.user_data.pop("awaiting")
            await msg.reply_text(
                f"✅ تم تغيير سعر الاشتراك إلى {val} نجمة",
                reply_markup=_admin_main_keyboard()
            )
        except ValueError:
            await msg.reply_text("❌ أرسل رقم صحيح أكبر من صفر")
        return True

    if awaiting == "set_sub_days":
        try:
            val = int(text)
            if val <= 0:
                raise ValueError
            CFG["sub_days"] = val
            save_cfg()
            context.user_data.pop("awaiting")
            await msg.reply_text(
                f"✅ تم تغيير مدة الاشتراك إلى {val} يوم",
                reply_markup=_admin_main_keyboard()
            )
        except ValueError:
            await msg.reply_text("❌ أرسل رقم صحيح أكبر من صفر")
        return True

    if awaiting == "set_bot_note":
        if text == "مسح":
            CFG["bot_note"] = ""
        else:
            CFG["bot_note"] = text
        save_cfg()
        context.user_data.pop("awaiting")
        label = "تم مسح التعليمة" if text == "مسح" else f"تم تحديث التعليمة:\n\"{text}\""
        await msg.reply_text(f"✅ {label}", reply_markup=_admin_main_keyboard())
        return True

    # ── إدارة المستخدمين ─────────────────────────────────
    if awaiting == "user_info":
        try:
            uid = int(text)
            sub  = get_sub(uid)
            if not sub:
                await msg.reply_text(
                    f"المستخدم {uid} ما سجل بعد",
                    reply_markup=_admin_users_keyboard()
                )
            else:
                active  = "✅ فعال" if is_active(uid) else "❌ منتهي"
                left    = days_left(uid)
                free    = "👑 مجاني دائم" if uid in FREE_USERS else ""
                await msg.reply_text(
                    f"📊 معلومات المستخدم {uid}\n"
                    f"النوع: {sub.get('type', '—')} {free}\n"
                    f"الحالة: {active}\n"
                    f"الأيام المتبقية: {left}\n"
                    f"ينتهي: {sub.get('expiry', '—')[:10]}",
                    reply_markup=_admin_users_keyboard()
                )
        except ValueError:
            await msg.reply_text("❌ ID غير صحيح")
        context.user_data.pop("awaiting")
        return True

    if awaiting == "add_free":
        try:
            uid = int(text)
            add_free_user(uid)
            context.user_data.pop("awaiting")
            await msg.reply_text(
                f"✅ تم إضافة {uid} كمستخدم مجاني دائم 👑",
                reply_markup=_admin_users_keyboard()
            )
        except ValueError:
            await msg.reply_text("❌ ID غير صحيح")
        return True

    if awaiting == "adddays_id":
        try:
            uid = int(text)
            context.user_data["adddays_uid"] = uid
            context.user_data["awaiting"]    = "adddays_count"
            await msg.reply_text(f"كم يوم تريد تضيف للمستخدم {uid}؟")
        except ValueError:
            await msg.reply_text("❌ ID غير صحيح")
        return True

    if awaiting == "adddays_count":
        try:
            days = int(text)
            if days <= 0:
                raise ValueError
            uid = context.user_data.pop("adddays_uid", None)
            context.user_data.pop("awaiting")
            if uid:
                extend_subscription(uid, days)
                await msg.reply_text(
                    f"✅ تم إضافة {days} يوم للمستخدم {uid}",
                    reply_markup=_admin_users_keyboard()
                )
            else:
                await msg.reply_text("❌ حصل خطأ، حاول من جديد")
        except ValueError:
            await msg.reply_text("❌ أرسل رقم أيام صحيح")
        return True

    # ── رسالة جماعية ─────────────────────────────────────
    if awaiting == "broadcast":
        context.user_data.pop("awaiting")
        uids    = get_all_user_ids()
        sent    = 0
        failed  = 0
        for uid in uids:
            try:
                await context.bot.send_message(chat_id=uid, text=text)
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed += 1
        await msg.reply_text(
            f"📢 انتهى البث!\n✅ أُرسلت لـ {sent} مستخدم\n❌ فشلت لـ {failed}",
            reply_markup=_admin_main_keyboard()
        )
        return True

    return False


# ═══════════════════════════════════════════════════════════
# أوامر قديمة متوافقة
# ═══════════════════════════════════════════════════════════

async def sub_info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin_check(update):
        return
    if not context.args:
        await update.effective_message.reply_text("اكتب: /subinfo [ID المستخدم]")
        return
    try:
        uid  = int(context.args[0])
        sub  = get_sub(uid)
        if not sub:
            await update.effective_message.reply_text(f"المستخدم {uid} ما سجل بعد")
            return
        active  = "✅ فعال" if is_active(uid) else "❌ منتهي"
        left    = days_left(uid)
        free    = "👑 مجاني دائم" if uid in FREE_USERS else ""
        await update.effective_message.reply_text(
            f"📊 معلومات المستخدم {uid}\n"
            f"النوع: {sub.get('type', '—')} {free}\n"
            f"الحالة: {active}\n"
            f"الأيام المتبقية: {left}\n"
            f"ينتهي: {sub.get('expiry', '—')[:10]}"
        )
    except ValueError:
        await update.effective_message.reply_text("❌ ID غير صحيح")


async def add_days_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin_check(update):
        return
    if len(context.args) < 2:
        await update.effective_message.reply_text("اكتب: /adddays [ID] [عدد الأيام]")
        return
    try:
        uid  = int(context.args[0])
        days = int(context.args[1])
        extend_subscription(uid, days)
        await update.effective_message.reply_text(f"✅ تم إضافة {days} يوم للمستخدم {uid}")
    except ValueError:
        await update.effective_message.reply_text("❌ أرقام غير صحيحة")


async def add_free_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin_check(update):
        return
    if not context.args:
        await update.effective_message.reply_text("اكتب: /addfree [ID المستخدم]")
        return
    try:
        uid = int(context.args[0])
        add_free_user(uid)
        await update.effective_message.reply_text(f"✅ تم إضافة {uid} كمستخدم مجاني دائم!")
    except ValueError:
        await update.effective_message.reply_text("❌ ID غير صحيح")


# ═══════════════════════════════════════════════════════════
# القائمة الرئيسية للمستخدمين
# ═══════════════════════════════════════════════════════════

def _main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("❌⭕ إكس-أو",          callback_data="menu_xo"),
            InlineKeyboardButton("🪨📄✂️ حجر ورقة مقص", callback_data="menu_rps"),
        ],
        [
            InlineKeyboardButton("🏆 ترتيب الفائزين",   callback_data="menu_top"),
            InlineKeyboardButton("📊 إحصائياتي",         callback_data="menu_mystats"),
        ],
        [
            InlineKeyboardButton("💎 اشتراك / تجديد",   callback_data="sub_buy"),
            InlineKeyboardButton("❤️ دعم البوت",         callback_data="sub_support"),
        ],
        [
            InlineKeyboardButton("🗑 مسح السالفة",       callback_data="menu_clear"),
        ],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    register_user_trial(u.id)

    if _admin_check(update):
        await update.effective_message.reply_text(
            "أهلاً فخامته 👑\nRad-Ai جاهز للخدمة!\n\nاكتب /admin لتشوف لوحة التحكم"
        )
        return

    left     = days_left(u.id)
    sub      = get_sub(u.id)
    sub_type = sub.get("type", "trial")

    if sub_type == "trial":
        sub_line = f"🎁 تجربة مجانية — متبقي {left} يوم"
    elif u.id in FREE_USERS:
        sub_line = "👑 مستخدم مجاني دائم"
    else:
        sub_line = f"💎 مشترك — متبقي {left} يوم"

    await update.effective_message.reply_text(
        f"أهلاً {u.first_name}! 👋\n"
        "آني Rad-Ai، مساعد Red-Ai الشخصي 🤖\n"
        "Red-Ai مشغول هسه، بس آني هنا للخدمة!\n\n"
        f"{sub_line}\n\n"
        "اختار من القائمة أو كلمني بشكل طبيعي 👇",
        reply_markup=_main_menu_keyboard()
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "📋 كل اللي تقدر تسويه وياي:\n\n"
        "🎮 الألعاب:\n"
        "  /xo — إكس-أو\n"
        "  /rps — حجر ورقة مقص\n\n"
        "📊 الإحصائيات:\n"
        "  /mystats — إحصائياتك\n"
        "  /top — ترتيب الفائزين\n\n"
        f"💎 الاشتراك ({CFG['sub_stars']} نجمة/شهر):\n"
        "  /subscribe — اشترك أو جدد\n\n"
        "❤️ الدعم:\n"
        "  /support — ادعم البوت\n\n"
        "💬 المحادثة:\n"
        "  /clear — ابدأ محادثة جديدة\n"
        "  /start — القائمة الرئيسية",
        reply_markup=_main_menu_keyboard()
    )


async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conversation_history.pop(update.effective_user.id, None)
    await update.effective_message.reply_text("✅ مسحنا السالفة، نبدأ من أول وجديد!")


async def top_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = build_leaderboard_text(update.effective_chat.id)
    await update.effective_message.reply_text(text)


async def mystats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u    = update.effective_user
    data = get_user_stats(u.id)
    name = u.first_name or "صديقي"
    xo   = data.get("xo",  {"wins": 0, "losses": 0, "draws": 0})
    rps  = data.get("rps", {"wins": 0, "losses": 0, "draws": 0})
    stars     = data.get("stars", 0)
    xo_total  = xo["wins"]  + xo["losses"]  + xo["draws"]
    rps_total = rps["wins"] + rps["losses"] + rps["draws"]

    def pct(w, t): return f"{round(w/t*100)}%" if t > 0 else "—"

    text = (
        f"📊 إحصائيات {name}\n{'━'*20}\n\n"
        f"❌⭕ إكس-أو ({xo_total} مباراة)\n"
        f"  ✅ {xo['wins']}  ❌ {xo['losses']}  🤝 {xo['draws']}\n"
        f"  نسبة الفوز: {pct(xo['wins'], xo_total)}\n\n"
        f"🪨📄✂️ حجر ورقة مقص ({rps_total} مباراة)\n"
        f"  ✅ {rps['wins']}  ❌ {rps['losses']}  🤝 {rps['draws']}\n"
        f"  نسبة الفوز: {pct(rps['wins'], rps_total)}\n\n"
        f"⭐ نجوم أرسلتها: {stars}"
    )
    await update.effective_message.reply_text(text)


# ═══════════════════════════════════════════════════════════
# نظام الاشتراك
# ═══════════════════════════════════════════════════════════

SUPPORT_OPTIONS = [
    (5,  "⭐ 5 نجوم — شكراً!"),
    (15, "⭐ 15 نجمة — رائع!"),
    (50, "🌟 50 نجمة — فخامة!"),
]


async def subscribe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = update.effective_user
    register_user_trial(u.id)
    left       = days_left(u.id)
    active_now = is_active(u.id)

    if u.id in FREE_USERS:
        await update.effective_message.reply_text("👑 أنت مستخدم مجاني دائم، ما تحتاج اشتراك!")
        return

    status = f"✅ اشتراكك فعال — متبقي {left} يوم" if active_now else "❌ اشتراكك منتهي"
    await update.effective_message.reply_text(
        f"💎 الاشتراك في Rad-Ai\n\n"
        f"{status}\n\n"
        f"السعر: {CFG['sub_stars']} نجمة / شهر (≈ 3$)\n\n"
        "اضغط للاشتراك أو التجديد 👇",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(f"💎 اشترك — {CFG['sub_stars']} نجمة", callback_data="sub_buy")],
        ])
    )


async def support_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    btns = [
        [InlineKeyboardButton(label, callback_data=f"support_{amount}")]
        for amount, label in SUPPORT_OPTIONS
    ]
    await update.effective_message.reply_text(
        "❤️ دعم Rad-Ai\n\n"
        "إذا عجبك البوت وتبي تساعدنا نطوره أكثر، "
        "تقدر تدعمنا بنجوم تيليغرام 🌟\n\n"
        "كل نجمة تساعدنا نضيف ميزات جديدة وأحسن!\n\n"
        "اختار المبلغ 👇",
        reply_markup=InlineKeyboardMarkup(btns)
    )


async def sub_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data    = query.data

    if data == "sub_buy":
        await context.bot.send_invoice(
            chat_id=query.message.chat.id,
            title="💎 اشتراك Rad-Ai — شهر كامل",
            description=(
                "اشتراك شهري في Rad-Ai\n"
                "• وصول كامل لكل الميزات\n"
                "• محادثة ذكية بلا حدود\n"
                "• ألعاب وإحصائيات\n"
                f"مدة الاشتراك: {CFG['sub_days']} يوم"
            ),
            payload=f"subscription_{user_id}",
            currency="XTR",
            prices=[LabeledPrice("اشتراك شهري", CFG["sub_stars"])],
        )

    elif data == "sub_support":
        btns = [
            [InlineKeyboardButton(label, callback_data=f"support_{amount}")]
            for amount, label in SUPPORT_OPTIONS
        ]
        await query.message.reply_text(
            "❤️ دعم Rad-Ai\n\n"
            "شكراً على دعمك! كل نجمة تساعدنا نطور البوت أكثر 🌟\n\n"
            "اختار المبلغ 👇",
            reply_markup=InlineKeyboardMarkup(btns)
        )


async def support_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query  = update.callback_query
    await query.answer()
    amount = int(query.data.split("_")[1])
    label  = next(l for a, l in SUPPORT_OPTIONS if a == amount)
    await context.bot.send_invoice(
        chat_id=query.message.chat.id,
        title="❤️ دعم Rad-Ai",
        description=(
            f"{label}\n"
            "شكراً لدعمك! هذا يساعدنا نطور البوت ونضيف ميزات جديدة 🚀"
        ),
        payload=f"support_{amount}",
        currency="XTR",
        prices=[LabeledPrice("دعم البوت", amount)],
    )


async def precheckout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.pre_checkout_query.answer(ok=True)


async def successful_payment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment = update.message.successful_payment
    payload = payment.payload
    user    = update.effective_user
    amount  = payment.total_amount

    if payload.startswith("subscription_"):
        extend_subscription(user.id, CFG["sub_days"])
        left = days_left(user.id)
        await update.message.reply_text(
            f"🎉 تم الاشتراك بنجاح {user.first_name}!\n\n"
            f"💎 اشتراكك فعال لـ {left} يوم\n\n"
            "الحين تقدر تستخدم Rad-Ai بكل الميزات!\n"
            "اكتب /start للقائمة الرئيسية 👇"
        )
        log_stars(user.id, amount)

    elif payload.startswith("support_"):
        log_stars(user.id, amount)
        stars_emoji = "⭐" * min(amount, 10) + ("..." if amount > 10 else "")
        await update.message.reply_text(
            f"{stars_emoji}\n\n"
            f"يسلمو {user.first_name}! دعمك وصل 🙏\n\n"
            "شكراً من كل القلب، هذا يساعدنا نطور Rad-Ai أكثر وأحسن! ❤️"
        )


# ═══════════════════════════════════════════════════════════
# القائمة الرئيسية — callback
# ═══════════════════════════════════════════════════════════

async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    data    = query.data
    user_id = query.from_user.id
    chat_id = query.message.chat.id

    if data == "menu_xo":
        board = new_board()
        active_games[user_id] = {"board": board, "biz": False, "chat_id": chat_id}
        await query.message.reply_text(
            "🎮 إكس-أو\nأنت ❌  •  Rad-Ai ⭕\nدورك — اضغط مربع:",
            reply_markup=build_xo_keyboard(board)
        )
    elif data == "menu_rps":
        await query.message.reply_text(
            "🎮 حجر ورقة مقص\nأنت 🧑  •  Rad-Ai 🤖\n\nاختار حركتك 👇",
            reply_markup=build_rps_keyboard()
        )
    elif data == "menu_top":
        await query.message.reply_text(build_leaderboard_text(chat_id))
    elif data == "menu_mystats":
        u     = query.from_user
        d     = get_user_stats(u.id)
        name  = u.first_name or "صديقي"
        xo    = d.get("xo",  {"wins": 0, "losses": 0, "draws": 0})
        rps   = d.get("rps", {"wins": 0, "losses": 0, "draws": 0})
        stars = d.get("stars", 0)
        xo_t  = xo["wins"]  + xo["losses"]  + xo["draws"]
        rps_t = rps["wins"] + rps["losses"] + rps["draws"]
        def pct(w, t): return f"{round(w/t*100)}%" if t > 0 else "—"
        text = (
            f"📊 إحصائيات {name}\n{'━'*20}\n\n"
            f"❌⭕ إكس-أو ({xo_t} مباراة)\n"
            f"  ✅ {xo['wins']}  ❌ {xo['losses']}  🤝 {xo['draws']}\n"
            f"  نسبة الفوز: {pct(xo['wins'], xo_t)}\n\n"
            f"🪨📄✂️ حجر ورقة مقص ({rps_t} مباراة)\n"
            f"  ✅ {rps['wins']}  ❌ {rps['losses']}  🤝 {rps['draws']}\n"
            f"  نسبة الفوز: {pct(rps['wins'], rps_t)}\n\n"
            f"⭐ نجوم أرسلتها: {stars}"
        )
        await query.message.reply_text(text)
    elif data == "menu_clear":
        conversation_history.pop(user_id, None)
        await query.message.reply_text("✅ مسحنا السالفة، نبدأ من أول وجديد!")


# ═══════════════════════════════════════════════════════════
# إكس-أو
# ═══════════════════════════════════════════════════════════

async def xo_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    board   = new_board()
    active_games[user_id] = {"board": board, "biz": False, "chat_id": update.effective_chat.id}
    await update.effective_message.reply_text(
        "🎮 إكس-أو\nأنت ❌  •  Rad-Ai ⭕\nدورك — اضغط مربع:",
        reply_markup=build_xo_keyboard(board)
    )


async def xo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data    = query.data
    chat_id = query.message.chat.id

    if data == "xo_reset":
        board = new_board()
        active_games[user_id] = {"board": board, "biz": False, "chat_id": chat_id}
        await query.edit_message_text(
            "🎮 إكس-أو\nأنت ❌  •  Rad-Ai ⭕\nدورك — اضغط مربع:",
            reply_markup=build_xo_keyboard(board)
        )
        return

    if user_id not in active_games:
        await query.edit_message_text("اكتب /xo لتبدأ لعبة جديدة!")
        return

    idx   = int(data.split("_")[1])
    board = active_games[user_id]["board"]
    if board[idx] != " " or check_winner(board):
        return

    board[idx] = "X"
    result = check_winner(board)
    if not result:
        move = bot_move_xo(board)
        if move != -1:
            board[move] = "O"
        result = check_winner(board)

    status = xo_status(result)
    if result:
        active_games.pop(user_id, None)
        outcome = {"X": "win", "O": "loss", "draw": "draw"}[result]
        update_game_stat(user_id, chat_id, "xo", outcome)
        await query.edit_message_text(
            f"🎮 إكس-أو\n{'━'*9}\n{status}\n\n/top لتشوف الترتيب",
            reply_markup=build_xo_keyboard(board)
        )
    else:
        await query.edit_message_text(
            f"🎮 إكس-أو\n{'━'*9}\n{status}",
            reply_markup=build_xo_keyboard(board)
        )


# ═══════════════════════════════════════════════════════════
# حجر ورقة مقص
# ═══════════════════════════════════════════════════════════

async def rps_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "🎮 حجر ورقة مقص\nأنت 🧑  •  Rad-Ai 🤖\n\nاختار حركتك 👇",
        reply_markup=build_rps_keyboard()
    )


async def rps_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query      = update.callback_query
    await query.answer()
    user_id    = query.from_user.id
    chat_id    = query.message.chat.id
    data       = query.data

    if data == "rps_again":
        await query.edit_message_text(
            "🎮 حجر ورقة مقص\nأنت 🧑  •  Rad-Ai 🤖\n\nاختار حركتك 👇",
            reply_markup=build_rps_keyboard()
        )
        return

    user_choice = data.replace("rps_", "")
    bot_choice  = smart_rps_move(user_id)
    outcome     = rps_result(user_choice, bot_choice)
    rps_history.setdefault(user_id, []).append(user_choice)
    if len(rps_history[user_id]) > 30:
        rps_history[user_id] = rps_history[user_id][-30:]
    update_game_stat(user_id, chat_id, "rps", outcome)
    text = rps_round_text(user_choice, bot_choice, outcome)
    kb   = InlineKeyboardMarkup([[
        InlineKeyboardButton("🔄 العب مرة ثانية", callback_data="rps_again"),
        InlineKeyboardButton("🏆 الترتيب",         callback_data="rps_top"),
    ]])
    await query.edit_message_text(text, reply_markup=kb)


async def rps_top_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.message.reply_text(build_leaderboard_text(query.message.chat.id))


# ═══════════════════════════════════════════════════════════
# معالج الرسائل الرئيسي
# ═══════════════════════════════════════════════════════════

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.text:
        return
    u = update.effective_user
    if not u:
        return

    # أولاً: تحقق من مدخلات الأدمن
    if await handle_admin_input(update, context):
        return

    user_id      = u.id
    user_name    = u.first_name or "صديقي"
    user_message = msg.text.strip()
    chat_id      = msg.chat.id
    biz_id       = getattr(msg, "business_connection_id", None)
    lower        = user_message.lower()

    register_user_trial(user_id)

    if not _admin_check(update) and not is_active(user_id):
        await _send(context, chat_id,
                    _subscription_expired_text(user_name),
                    biz_id,
                    reply_markup=_subscription_keyboard())
        return

    # كشف أوامر الألعاب
    is_xo_start  = lower in ("/xo", "xo", "إكس أو", "العب xo")
    is_xo_move   = user_message in "123456789" and len(user_message) == 1
    is_rps_start = lower in ("/rps", "rps", "حجر ورقة مقص", "العب rps")
    rps_key      = RPS_ARABIC.get(user_message) or RPS_ARABIC.get(lower)

    if is_xo_start:
        board = new_board()
        active_games[user_id] = {"board": board, "biz": True, "chat_id": chat_id}
        await _send(context, chat_id,
                    f"🎮 إكس-أو\nأنت ❌  •  Rad-Ai ⭕\n\n{render_xo_text(board)}\n\nاكتب رقم (1-9) لتختار مربعك 👇",
                    biz_id)
        return

    if is_xo_move and user_id in active_games and active_games[user_id].get("biz"):
        idx   = int(user_message) - 1
        board = active_games[user_id]["board"]
        gchat = active_games[user_id].get("chat_id", chat_id)
        if board[idx] != " " or check_winner(board):
            await _send(context, chat_id, "⚠️ هذا المربع مأخوذ! اختار رقم ثاني", biz_id)
            return
        board[idx] = "X"
        result = check_winner(board)
        if not result:
            move = bot_move_xo(board)
            if move != -1:
                board[move] = "O"
            result = check_winner(board)
        board_txt  = render_xo_text(board)
        status_txt = xo_status(result)
        if result:
            active_games.pop(user_id, None)
            outcome = {"X": "win", "O": "loss", "draw": "draw"}[result]
            update_game_stat(user_id, gchat, "xo", outcome)
            await _send(context, chat_id,
                        f"🎮 إكس-أو\n\n{board_txt}\n\n{'━'*9}\n{status_txt}\n\nاكتب xo لتبدأ مرة ثانية 🔄",
                        biz_id)
        else:
            await _send(context, chat_id, f"🎮 إكس-أو\n\n{board_txt}\n\n{'━'*9}\n{status_txt}", biz_id)
        return

    if is_rps_start:
        active_rps[user_id] = {"chat_id": chat_id, "biz": True}
        await _send(context, chat_id,
                    "🎮 حجر ورقة مقص\nأنت 🧑  •  Rad-Ai 🤖\n\n"
                    "اكتب اختيارك:\n1️⃣ حجر 🪨\n2️⃣ ورقة 📄\n3️⃣ مقص ✂️",
                    biz_id)
        return

    if rps_key and user_id in active_rps and active_rps[user_id].get("biz"):
        gchat      = active_rps[user_id].get("chat_id", chat_id)
        bot_choice = smart_rps_move(user_id)
        outcome    = rps_result(rps_key, bot_choice)
        rps_history.setdefault(user_id, []).append(rps_key)
        if len(rps_history[user_id]) > 30:
            rps_history[user_id] = rps_history[user_id][-30:]
        update_game_stat(user_id, gchat, "rps", outcome)
        text = rps_round_text(rps_key, bot_choice, outcome) + "\n\nاكتب rps للعب مرة ثانية 🔄"
        await _send(context, chat_id, text, biz_id)
        return

    # رسالة عادية — Groq
    upsert_user(u.id, u.username or "", u.first_name or "", u.last_name or "")
    if not _admin_check(update):
        save_message(u.id, user_message)

    if user_id not in conversation_history:
        conversation_history[user_id] = []
    conversation_history[user_id].append({"role": "user", "content": user_message})

    try:
        await context.bot.send_chat_action(chat_id=chat_id, action="typing",
                                           business_connection_id=biz_id)
    except Exception:
        pass

    try:
        messages = [
            {"role": "system", "content": build_system_prompt(user_name)}
        ] + conversation_history[user_id]

        response = groq_client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=messages,
            max_tokens=512,
            temperature=0.9,
        )
        ai_reply = response.choices[0].message.content
        conversation_history[user_id].append({"role": "assistant", "content": ai_reply})
        if len(conversation_history[user_id]) > 20:
            conversation_history[user_id] = conversation_history[user_id][-20:]
        await _send(context, chat_id, ai_reply, biz_id)

    except Exception as e:
        logging.error(f"Groq error: {e}")
        try:
            await _send(context, chat_id, "صار عندي مشكلة تقنية، حاول مرة ثانية!", biz_id)
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════
# تشغيل البوت
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    init_db()

    t = threading.Thread(target=run_dashboard, daemon=True)
    t.start()
    print("✅ الداشبورد شغال...")

    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    # لوحة التحكم
    app.add_handler(CommandHandler("admin",    admin_panel))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern="^ap_"))

    # أوامر الأدمن النصية
    app.add_handler(CommandHandler("addfree",  add_free_cmd))
    app.add_handler(CommandHandler("subinfo",  sub_info_cmd))
    app.add_handler(CommandHandler("adddays",  add_days_cmd))

    # أوامر عامة
    app.add_handler(CommandHandler("start",     start))
    app.add_handler(CommandHandler("help",      help_command))
    app.add_handler(CommandHandler("clear",     clear))
    app.add_handler(CommandHandler("top",       top_command))
    app.add_handler(CommandHandler("mystats",   mystats_command))
    app.add_handler(CommandHandler("xo",        xo_command))
    app.add_handler(CommandHandler("rps",       rps_command))
    app.add_handler(CommandHandler("subscribe", subscribe_command))
    app.add_handler(CommandHandler("support",   support_command))

    # كول-باك
    app.add_handler(CallbackQueryHandler(menu_callback,    pattern="^menu_"))
    app.add_handler(CallbackQueryHandler(xo_callback,      pattern="^xo_"))
    app.add_handler(CallbackQueryHandler(rps_callback,     pattern="^rps_(rock|paper|scissors|again)$"))
    app.add_handler(CallbackQueryHandler(rps_top_callback, pattern="^rps_top$"))
    app.add_handler(CallbackQueryHandler(sub_callback,     pattern="^sub_"))
    app.add_handler(CallbackQueryHandler(support_callback, pattern="^support_\\d+$"))

    # ستارز
    app.add_handler(PreCheckoutQueryHandler(precheckout_handler))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_handler))

    # رسائل نصية
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.UpdateType.BUSINESS_MESSAGE, handle_message))

    print("✅ Rad-Ai شغال مع لوحة التحكم الكاملة ✅")
    app.run_polling(allowed_updates=Update.ALL_TYPES)
