import logging
import os
import threading
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from flask import Flask
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from engine import TIMEFRAME_LABELS, TIMEFRAMES, Store
from markets import MARKET_LABELS, MARKETS

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("zain-signals")

BOT_NAME = os.getenv("BOT_NAME", "ZAIN SIGNALS").strip() or "ZAIN SIGNALS"
PKT = timezone(timedelta(hours=5))
PAGE_SIZE = 8

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.getenv("DATA_DIR", os.path.join(BASE_DIR, "data"))
STORE = Store(os.path.join(DATA_DIR, "store.json"), os.getenv("SIGNAL_SALT", "zain-signals-v1"))

flask_app = Flask(__name__)


def resolve_bot_token() -> str:
    for key in ("BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN", "TOKEN"):
        value = (os.getenv(key) or "").strip().strip('"').strip("'")
        if value:
            return value
    return ""


def env_admin_id() -> int:
    raw = (os.getenv("ADMIN_ID") or "").strip()
    return int(raw) if raw.isdigit() else 0


def env_admin_username() -> str:
    return (os.getenv("ADMIN_USERNAME") or "").strip().lstrip("@").lower()


def esc(value) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def display_name(user) -> str:
    return user.full_name or user.first_name or "User"


def is_admin(user) -> bool:
    if not user:
        return False
    configured = env_admin_id()
    if configured and user.id == configured:
        if STORE.get_admin() != user.id:
            STORE.set_admin(user.id)
        return True
    username = (user.username or "").lstrip("@").lower()
    if username and username == env_admin_username():
        if STORE.get_admin() != user.id:
            STORE.set_admin(user.id)
        return True
    saved = STORE.get_admin()
    return bool(saved and user.id == saved)


def is_allowed(user) -> bool:
    return bool(user) and (is_admin(user) or STORE.is_allowed_id(user.id))


def fmt_pkt(unix_ts: int) -> str:
    return datetime.fromtimestamp(unix_ts, PKT).strftime("%I:%M:%S %p")


def home_keyboard(user) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("OTC Market", callback_data="mkt:otc")],
        [InlineKeyboardButton("Live Market", callback_data="mkt:live")],
    ]
    if is_admin(user):
        pending = len(STORE.list_pending())
        label = f"Allowed Users ({pending} pending)" if pending else "Allowed Users"
        rows.append([InlineKeyboardButton(label, callback_data="users")])
    return InlineKeyboardMarkup(rows)


def home_text(user) -> str:
    role = "Admin" if is_admin(user) else "Allowed"
    return (
        f"<b>{esc(BOT_NAME)}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Access: <b>{role}</b>\n"
        f"Your ID: <code>{user.id}</code>\n\n"
        "1. Market choose karo\n"
        "2. Pair choose karo\n"
        "3. Timeframe choose karo\n"
        "4. <b>Generate Signal</b> dabao\n\n"
        "Ek candle ka signal lock rehta hai.\n"
        "Same pair + same entry time = same UP ya DOWN.\n"
        "5 second baad dobara dabane se direction change nahi hoti."
    )


def denied_text(user) -> str:
    return (
        f"<b>{esc(BOT_NAME)}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Is bot ka access sirf admin aur allowed users ke paas hai.\n\n"
        f"Aapka Telegram ID: <code>{user.id}</code>\n"
        "Neeche request bhejo. Admin Allow dabayega, us ke baad /start karo."
    )


def denied_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Request Access", callback_data="req")]]
    )


def pairs_keyboard(market: str, page: int) -> InlineKeyboardMarkup:
    pairs = MARKETS[market]
    start = page * PAGE_SIZE
    chunk = pairs[start : start + PAGE_SIZE]
    rows = []
    for offset in range(0, len(chunk), 2):
        row = []
        for extra in range(2):
            index = start + offset + extra
            if index < start + len(chunk):
                row.append(
                    InlineKeyboardButton(pairs[index], callback_data=f"pair:{market}:{index}")
                )
        rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("Previous", callback_data=f"list:{market}:{page - 1}"))
    if start + PAGE_SIZE < len(pairs):
        nav.append(InlineKeyboardButton("Next", callback_data=f"list:{market}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("Home", callback_data="home")])
    return InlineKeyboardMarkup(rows)


def setup_text(market: str, pair: str, timeframe: str | None) -> str:
    tf_line = TIMEFRAME_LABELS[timeframe] if timeframe else "abhi select nahi hui"
    return (
        f"<b>{esc(BOT_NAME)}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Market: <b>{esc(MARKET_LABELS[market])}</b>\n"
        f"Pair: <b>{esc(pair)}</b>\n"
        f"Timeframe: <b>{esc(tf_line)}</b>\n\n"
        "Timeframe choose karo, phir Generate Signal dabao.\n"
        "Signal agle candle ke open time ke liye lock hoga."
    )


def setup_keyboard(market: str, page: int, timeframe: str | None) -> InlineKeyboardMarkup:
    def tf_label(code: str) -> str:
        label = TIMEFRAME_LABELS[code]
        return f"✓ {label}" if timeframe == code else label

    rows = [
        [
            InlineKeyboardButton(tf_label("M1"), callback_data="tf:M1"),
            InlineKeyboardButton(tf_label("M5"), callback_data="tf:M5"),
            InlineKeyboardButton(tf_label("M15"), callback_data="tf:M15"),
        ]
    ]
    if timeframe:
        rows.append([InlineKeyboardButton("Generate Signal", callback_data="gen")])
    rows.append(
        [
            InlineKeyboardButton("Change Pair", callback_data=f"list:{market}:{page}"),
            InlineKeyboardButton("Home", callback_data="home"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def signal_text(signal: dict, now: datetime) -> str:
    remaining = max(0, int(signal["entry_unix"] - now.timestamp()))
    minutes, seconds = divmod(remaining, 60)
    lock_note = (
        "Yeh candle pehle signal de chuki hai.\nDirection lock hai, change nahi hogi."
        if signal["repeat"]
        else "Is entry time ke liye direction lock ho gayi hai."
    )
    arrow = "UP" if signal["direction"] == "UP" else "DOWN"
    return (
        f"<b>{esc(BOT_NAME)}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{esc(lock_note)}\n\n"
        f"Market: <b>{esc(MARKET_LABELS.get(signal['market'], signal['market']))}</b>\n"
        f"Pair: <b>{esc(signal['pair'])}</b>\n"
        f"Timeframe: <b>{esc(signal['timeframe'])}</b> ({esc(TIMEFRAME_LABELS[signal['timeframe']])})\n"
        f"Entry: <b>{esc(fmt_pkt(signal['entry_unix']))} PKT</b>\n"
        f"Time left: <b>{minutes:02d}:{seconds:02d}</b>\n"
        f"Direction: <b>{arrow}</b>\n\n"
        "Same pair + same entry time pe dobara Generate dabane se yahi direction milegi.\n"
        "Agli candle shuru hone ke baad naya signal banega."
    )


def signal_keyboard(market: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Generate Again", callback_data="gen")],
            [
                InlineKeyboardButton("Change Timeframe", callback_data="setup"),
                InlineKeyboardButton("Change Pair", callback_data=f"list:{market}:0"),
            ],
            [InlineKeyboardButton("Home", callback_data="home")],
        ]
    )


def users_text() -> str:
    allowed = STORE.list_allowed()
    pending = STORE.list_pending()
    lines = [
        f"<b>{esc(BOT_NAME)} — Access</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        f"Admin ID: <code>{STORE.get_admin() or env_admin_id() or 'not set'}</code>",
        "",
        "<b>Pending</b>",
    ]
    if pending:
        for uid, info in pending.items():
            uname = f"@{info.get('username')}" if info.get("username") else info.get("name") or "user"
            lines.append(f"• <code>{uid}</code> {esc(uname)}")
    else:
        lines.append("• koi request nahi")
    lines.append("")
    lines.append("<b>Allowed</b>")
    if allowed:
        for uid, info in allowed.items():
            uname = f"@{info.get('username')}" if info.get("username") else info.get("name") or "user"
            lines.append(f"• <code>{uid}</code> {esc(uname)}")
    else:
        lines.append("• abhi koi extra user nahi")
    lines.append("")
    lines.append("Command: <code>/allow 123456789</code>")
    lines.append("Command: <code>/remove 123456789</code>")
    return "\n".join(lines)


def users_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for uid in list(STORE.list_pending())[:8]:
        rows.append(
            [
                InlineKeyboardButton(f"Allow {uid}", callback_data=f"aok:{uid}"),
                InlineKeyboardButton("Deny", callback_data=f"ano:{uid}"),
            ]
        )
    for uid in list(STORE.list_allowed())[:8]:
        rows.append([InlineKeyboardButton(f"Remove {uid}", callback_data=f"rm:{uid}")])
    rows.append([InlineKeyboardButton("Home", callback_data="home")])
    return InlineKeyboardMarkup(rows)


async def show(query, text: str, markup: InlineKeyboardMarkup) -> None:
    try:
        await query.edit_message_text(text, parse_mode="HTML", reply_markup=markup)
    except BadRequest as exc:
        if "not modified" in str(exc).lower():
            return
        await query.message.reply_text(text, parse_mode="HTML", reply_markup=markup)


def remember_selection(context: ContextTypes.DEFAULT_TYPE, market: str, index: int) -> str:
    pair = MARKETS[market][index]
    context.user_data["market"] = market
    context.user_data["pair_index"] = index
    context.user_data["pair"] = pair
    return pair


def current_selection(context: ContextTypes.DEFAULT_TYPE):
    market = context.user_data.get("market")
    pair = context.user_data.get("pair")
    timeframe = context.user_data.get("timeframe")
    page = int(context.user_data.get("pair_index", 0)) // PAGE_SIZE
    if market not in MARKETS or not pair:
        return None
    if timeframe not in TIMEFRAMES:
        timeframe = None
    return market, pair, timeframe, page


async def send_access_request(bot, user) -> None:
    STORE.add_pending(user.id, display_name(user), user.username or "")
    admin_id = env_admin_id() or STORE.get_admin()
    if not admin_id:
        return
    uname = f"@{user.username}" if user.username else "no username"
    text = (
        f"<b>Access request</b>\n"
        f"Name: {esc(display_name(user))}\n"
        f"Username: {esc(uname)}\n"
        f"ID: <code>{user.id}</code>"
    )
    markup = InlineKeyboardMarkup(
        [[
            InlineKeyboardButton("Allow", callback_data=f"aok:{user.id}"),
            InlineKeyboardButton("Deny", callback_data=f"ano:{user.id}"),
        ]]
    )
    try:
        await bot.send_message(admin_id, text, parse_mode="HTML", reply_markup=markup)
    except Exception as exc:
        logger.warning("Could not notify admin %s: %s", admin_id, exc)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if is_allowed(user):
        await update.message.reply_text(
            home_text(user), parse_mode="HTML", reply_markup=home_keyboard(user)
        )
        return
    await update.message.reply_text(
        denied_text(user), parse_mode="HTML", reply_markup=denied_keyboard()
    )


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    await update.message.reply_text(f"Your Telegram ID: {user.id}")


async def allow_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_admin(user):
        await update.message.reply_text("Sirf admin user allow kar sakta hai.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("Use: /allow 123456789")
        return
    target = int(context.args[0])
    STORE.allow_user(target)
    await update.message.reply_text(f"Allowed: {target}\nWo ab /start karke bot use kar sakta hai.")


async def remove_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not is_admin(user):
        await update.message.reply_text("Sirf admin user hata sakta hai.")
        return
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("Use: /remove 123456789")
        return
    target = int(context.args[0])
    if target == (env_admin_id() or STORE.get_admin()):
        await update.message.reply_text("Admin ko remove nahi kiya ja sakta.")
        return
    if STORE.remove_user(target):
        await update.message.reply_text(f"Removed: {target}")
    else:
        await update.message.reply_text("Ye ID allowed list mein nahi thi.")


async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user):
        await update.message.reply_text("Sirf admin list dekh sakta hai.")
        return
    await update.message.reply_text(users_text(), parse_mode="HTML", reply_markup=users_keyboard())


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = query.from_user
    data = query.data or ""

    if data == "req":
        if is_allowed(user):
            await query.answer()
            await show(query, home_text(user), home_keyboard(user))
            return
        await query.answer("Request bhej di")
        await send_access_request(context.bot, user)
        await show(
            query,
            denied_text(user) + "\n\nRequest admin ko bhej di gayi hai.",
            denied_keyboard(),
        )
        return

    if data.startswith(("aok:", "ano:", "rm:")) or data == "users":
        if not is_admin(user):
            await query.answer("Sirf admin", show_alert=True)
            return
        await query.answer()
        action, _, raw_id = data.partition(":")
        if action == "aok" and raw_id.isdigit():
            STORE.allow_user(int(raw_id))
            try:
                await context.bot.send_message(
                    int(raw_id),
                    f"{BOT_NAME}: access mil gaya. /start dabao.",
                )
            except Exception:
                logger.info("Allowed user %s has not started the bot yet", raw_id)
        elif action == "ano" and raw_id.isdigit():
            STORE.remove_user(int(raw_id))
        elif action == "rm" and raw_id.isdigit():
            target = int(raw_id)
            if target != (env_admin_id() or STORE.get_admin()):
                STORE.remove_user(target)
        await show(query, users_text(), users_keyboard())
        return

    if not is_allowed(user):
        await query.answer("Access nahi hai", show_alert=True)
        await show(query, denied_text(user), denied_keyboard())
        return

    await query.answer()

    if data == "home":
        await show(query, home_text(user), home_keyboard(user))
        return

    if data.startswith("mkt:"):
        market = data.split(":", 1)[1]
        if market not in MARKETS:
            return
        context.user_data["market"] = market
        context.user_data.pop("pair", None)
        context.user_data.pop("timeframe", None)
        title = MARKET_LABELS[market]
        await show(
            query,
            f"<b>{esc(title)} market</b>\n\nPair choose karo.",
            pairs_keyboard(market, 0),
        )
        return

    if data.startswith("list:"):
        _, market, page_raw = data.split(":")
        if market not in MARKETS or not page_raw.isdigit():
            return
        await show(
            query,
            f"<b>{esc(MARKET_LABELS[market])} market</b>\n\nPair choose karo.",
            pairs_keyboard(market, int(page_raw)),
        )
        return

    if data.startswith("pair:"):
        _, market, index_raw = data.split(":")
        if market not in MARKETS or not index_raw.isdigit():
            return
        index = int(index_raw)
        if index >= len(MARKETS[market]):
            return
        pair = remember_selection(context, market, index)
        timeframe = context.user_data.get("timeframe")
        if timeframe not in TIMEFRAMES:
            timeframe = None
            context.user_data.pop("timeframe", None)
        page = index // PAGE_SIZE
        await show(query, setup_text(market, pair, timeframe), setup_keyboard(market, page, timeframe))
        return

    if data.startswith("tf:"):
        code = data.split(":", 1)[1]
        selected = current_selection(context)
        if not selected or code not in TIMEFRAMES:
            await show(query, home_text(user), home_keyboard(user))
            return
        market, pair, _, page = selected
        context.user_data["timeframe"] = code
        await show(query, setup_text(market, pair, code), setup_keyboard(market, page, code))
        return

    if data == "setup":
        selected = current_selection(context)
        if not selected:
            await show(query, home_text(user), home_keyboard(user))
            return
        market, pair, timeframe, page = selected
        await show(query, setup_text(market, pair, timeframe), setup_keyboard(market, page, timeframe))
        return

    if data == "gen":
        selected = current_selection(context)
        if not selected or not selected[2]:
            await show(
                query,
                "Pehle market, pair aur timeframe choose karo.",
                home_keyboard(user),
            )
            return
        market, pair, timeframe, _page = selected
        now = datetime.now(timezone.utc)
        signal = STORE.issue(market, pair, timeframe, now)
        await show(query, signal_text(signal, now), signal_keyboard(market))
        return


async def post_init(app: Application) -> None:
    await app.bot.delete_webhook(drop_pending_updates=True)
    me = await app.bot.get_me()
    logger.info("Online as @%s (%s)", me.username, me.first_name)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Handler error: %s", context.error)


def run_flask() -> None:
    port = int(os.environ.get("PORT", "8080"))
    flask_app.run(host="0.0.0.0", port=port, use_reloader=False)


@flask_app.get("/")
def status():
    token_ok = "yes" if resolve_bot_token() else "no"
    admin_ok = "yes" if env_admin_id() or env_admin_username() or STORE.get_admin() else "no"
    return (
        f"<h2>{esc(BOT_NAME)}</h2>"
        "<p>Web process is running.</p>"
        f"<p>Bot token configured: {token_ok}</p>"
        f"<p>Admin configured: {admin_ok}</p>"
    )


@flask_app.get("/health")
def health():
    return "ok"


def run_bot() -> None:
    token = resolve_bot_token()
    if not token:
        logger.error("BOT_TOKEN missing. Add it in Railway Variables. Web healthcheck will stay up.")
        threading.Event().wait()
        return

    application = Application.builder().token(token).post_init(post_init).build()
    application.add_error_handler(on_error)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("id", whoami))
    application.add_handler(CommandHandler("allow", allow_command))
    application.add_handler(CommandHandler("remove", remove_command))
    application.add_handler(CommandHandler("users", users_command))
    application.add_handler(CallbackQueryHandler(on_button))
    application.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    threading.Thread(target=run_flask, daemon=True).start()
    run_bot()
