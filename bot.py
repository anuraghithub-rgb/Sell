import os
import json
import asyncio
import logging
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, MessageHandler, filters

# ========== CONFIG ==========
BOT_TOKEN = os.getenv("BOT_TOKEN")  # set this environment variable
ADMIN_PASSWORD = "OGGY@159357"      # change this (or get from env)
KEYS_FILE = "keys.json"
SETTINGS_FILE = "settings.json"

# ========== LOGGING ==========
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ========== DATA LOAD/SAVE ==========
def load_keys():
    try:
        with open(KEYS_FILE, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}

def save_keys(keys):
    with open(KEYS_FILE, 'w') as f:
        json.dump(keys, f, indent=4)

def load_settings():
    try:
        with open(SETTINGS_FILE, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        default = {
            "prices": {
                "5hr": 5,
                "1d": 10,
                "7d": 50,
                "15d": 100,
                "30d": 180,
                "60d": 300
            },
            "payment_details": "Pay to UPI: example@upi / Bank: 1234567890"
        }
        save_settings(default)
        return default

def save_settings(settings):
    with open(SETTINGS_FILE, 'w') as f:
        json.dump(settings, f, indent=4)

# Duration mapping (in seconds)
DURATION_SECONDS = {
    "5hr": 5 * 3600,
    "1d": 24 * 3600,
    "7d": 7 * 24 * 3600,
    "15d": 15 * 24 * 3600,
    "30d": 30 * 24 * 3600,
    "60d": 60 * 24 * 3600,
}

# ========== HELPER FUNCTIONS ==========
def get_available_key(duration):
    """Return an unused, non-expired key for given duration, or None"""
    keys = load_keys()
    now = datetime.now().timestamp()
    for key, data in keys.items():
        if not data.get("used", False) and data.get("duration") == duration:
            # Check expiry
            if data.get("expiry", 0) > now:
                # Mark used and return
                keys[key]["used"] = True
                save_keys(keys)
                return key
    return None

def add_key_manual(key, duration):
    """Add a new key with given duration, expiry set accordingly"""
    keys = load_keys()
    if key in keys:
        return False
    expiry = datetime.now() + timedelta(seconds=DURATION_SECONDS[duration])
    keys[key] = {
        "duration": duration,
        "expiry": expiry.timestamp(),
        "used": False
    }
    save_keys(keys)
    return True

def clean_expired_keys():
    """Remove expired keys (optional)"""
    keys = load_keys()
    now = datetime.now().timestamp()
    to_remove = [k for k, v in keys.items() if v.get("expiry", 0) < now]
    for k in to_remove:
        del keys[k]
    if to_remove:
        save_keys(keys)
    return len(to_remove)

# ========== BOT COMMANDS ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    settings = load_settings()
    prices = settings["prices"]
    msg = "🔥 *LOVELY ONLINE KEY BOT* 🔥\n\n"
    msg += "🎯 *Available Packs:*\n"
    for dur, price in prices.items():
        msg += f"• {dur}  →  ₹{price}\n"
    msg += "\nUse /buy to purchase a key."
    msg += "\n\n_Admin: /admin_"
    await update.message.reply_text(msg, parse_mode="Markdown")

async def buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    settings = load_settings()
    prices = settings["prices"]
    keyboard = []
    for dur, price in prices.items():
        keyboard.append([InlineKeyboardButton(f"{dur} - ₹{price}", callback_data=f"buy_{dur}")])
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Select your pack:", reply_markup=reply_markup)

async def buy_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    if not data.startswith("buy_"):
        return
    duration = data.split("_")[1]
    user_id = query.from_user.id
    # Generate a transaction ID
    txn_id = f"TXN{user_id}{datetime.now().strftime('%Y%m%d%H%M%S')}"
    context.user_data['buy_duration'] = duration
    context.user_data['txn_id'] = txn_id
    # Save txn mapping temporarily (in memory or persistent)
    # We'll store in context for simplicity, but for production use a separate file.
    # For now, we store in a dict in memory (lost on restart). Better use a file.
    # We'll use a simple file for pending txns.
    pending_file = "pending.json"
    try:
        with open(pending_file, 'r') as f:
            pending = json.load(f)
    except FileNotFoundError:
        pending = {}
    pending[txn_id] = {
        "user_id": user_id,
        "duration": duration,
        "status": "pending"
    }
    with open(pending_file, 'w') as f:
        json.dump(pending, f, indent=4)

    settings = load_settings()
    pay_details = settings.get("payment_details", "Pay to UPI: example@upi")
    msg = f"✅ *Transaction ID:* `{txn_id}`\n\n"
    msg += f"📦 *Pack:* {duration}\n"
    msg += f"💰 *Price:* ₹{settings['prices'][duration]}\n\n"
    msg += f"💳 *Payment Instructions:*\n{pay_details}\n\n"
    msg += "👉 After payment, send screenshot to admin.\n"
    msg += "Admin will verify using `/verify {txn_id}` and your key will be delivered."
    await query.edit_message_text(msg, parse_mode="Markdown")

async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Prompt for password
    await update.message.reply_text("🔑 Enter admin password:")
    context.user_data['admin_auth'] = True  # will check in next message

async def handle_admin_auth(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get('admin_auth'):
        return
    password = update.message.text
    if password != ADMIN_PASSWORD:
        await update.message.reply_text("❌ Wrong password.")
        context.user_data['admin_auth'] = False
        return
    context.user_data['admin_auth'] = False  # reset
    # Show admin menu
    keyboard = [
        [InlineKeyboardButton("➕ Add Key", callback_data="admin_addkey")],
        [InlineKeyboardButton("💰 Set Price", callback_data="admin_setprice")],
        [InlineKeyboardButton("✔️ Verify Payment", callback_data="admin_verify")],
        [InlineKeyboardButton("🧹 Clean Expired Keys", callback_data="admin_clean")],
        [InlineKeyboardButton("📊 Stats", callback_data="admin_stats")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("👑 *Admin Panel*", reply_markup=reply_markup, parse_mode="Markdown")

async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    if data == "admin_addkey":
        await query.edit_message_text("Send key in format:\n`/addkey <duration> <key>`\nExample: `/addkey 7d ABCD1234`")
    elif data == "admin_setprice":
        await query.edit_message_text("Send price update:\n`/setprice <duration> <price>`\nExample: `/setprice 30d 200`")
    elif data == "admin_verify":
        await query.edit_message_text("Send transaction ID to verify:\n`/verify <txn_id>`")
    elif data == "admin_clean":
        count = clean_expired_keys()
        await query.edit_message_text(f"🧹 Removed {count} expired keys.")
    elif data == "admin_stats":
        keys = load_keys()
        used = sum(1 for v in keys.values() if v.get("used"))
        total = len(keys)
        pending_file = "pending.json"
        try:
            with open(pending_file, 'r') as f:
                pending = json.load(f)
            pending_count = len([v for v in pending.values() if v.get("status")=="pending"])
        except:
            pending_count = 0
        msg = f"📊 *Stats*\nTotal keys: {total}\nUsed keys: {used}\nPending payments: {pending_count}"
        await query.edit_message_text(msg, parse_mode="Markdown")

async def add_key(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Only admin (we check password in a simple way: we expect admin to have authenticated)
    # For simplicity, we check if user is owner (hardcoded) - we'll use a simple check with password again? 
    # We'll just allow any user but we'll check if they have admin auth flag (but that expires after a while)
    # For robustness, we can check if user id is in a list of admins. We'll use a simple: user must have used /admin before.
    # But we'll allow any user to use these commands but we'll require password? Not practical.
    # Instead, we'll implement a simple role: only the user who triggered /admin and entered correct password can use admin commands within a session.
    # We'll store a flag in context.user_data['admin_authenticated'] = True
    # For this command, we check that flag.
    if not context.user_data.get('admin_authenticated'):
        await update.message.reply_text("🔒 Admin access required. Use /admin first.")
        return
    args = context.args
    if len(args) != 2:
        await update.message.reply_text("Usage: /addkey <duration> <key>")
        return
    duration, key = args[0], args[1]
    if duration not in DURATION_SECONDS:
        await update.message.reply_text("Invalid duration. Allowed: 5hr, 1d, 7d, 15d, 30d, 60d")
        return
    if add_key_manual(key, duration):
        await update.message.reply_text(f"✅ Key `{key}` added for {duration}.")
    else:
        await update.message.reply_text("❌ Key already exists or invalid.")

async def set_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get('admin_authenticated'):
        await update.message.reply_text("🔒 Admin access required. Use /admin first.")
        return
    args = context.args
    if len(args) != 2:
        await update.message.reply_text("Usage: /setprice <duration> <price>")
        return
    duration, price_str = args[0], args[1]
    try:
        price = float(price_str)
        if price < 0:
            raise ValueError
    except:
        await update.message.reply_text("Invalid price. Must be a number.")
        return
    settings = load_settings()
    if duration not in settings["prices"]:
        await update.message.reply_text(f"Duration {duration} not found.")
        return
    settings["prices"][duration] = price
    save_settings(settings)
    await update.message.reply_text(f"✅ Price for {duration} set to ₹{price}")

async def verify(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get('admin_authenticated'):
        await update.message.reply_text("🔒 Admin access required. Use /admin first.")
        return
    args = context.args
    if len(args) != 1:
        await update.message.reply_text("Usage: /verify <txn_id>")
        return
    txn_id = args[0]
    pending_file = "pending.json"
    try:
        with open(pending_file, 'r') as f:
            pending = json.load(f)
    except:
        pending = {}
    if txn_id not in pending or pending[txn_id].get("status") != "pending":
        await update.message.reply_text("❌ Transaction not found or already processed.")
        return
    txn = pending[txn_id]
    duration = txn["duration"]
    user_id = txn["user_id"]
    # Get an available key
    key = get_available_key(duration)
    if not key:
        await update.message.reply_text("❌ No available keys for this duration. Add keys first.")
        return
    # Mark transaction as done
    pending[txn_id]["status"] = "completed"
    with open(pending_file, 'w') as f:
        json.dump(pending, f, indent=4)
    # Send key to user
    try:
        await context.bot.send_message(chat_id=user_id, text=f"🎉 Your key for {duration} is:\n`{key}`\nEnjoy!", parse_mode="Markdown")
        await update.message.reply_text(f"✅ Key sent to user {user_id}.")
    except Exception as e:
        await update.message.reply_text(f"❌ Could not send to user: {str(e)}")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # If user sent a message and we're in admin auth mode, handle it
    if context.user_data.get('admin_auth'):
        await handle_admin_auth(update, context)
        return
    # Otherwise ignore

def main():
    if not BOT_TOKEN:
        print("ERROR: BOT_TOKEN environment variable not set.")
        return
    app = Application.builder().token(BOT_TOKEN).build()
    
    # Commands
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("buy", buy))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("addkey", add_key))
    app.add_handler(CommandHandler("setprice", set_price))
    app.add_handler(CommandHandler("verify", verify))
    # Callbacks
    app.add_handler(CallbackQueryHandler(buy_callback, pattern="^buy_"))
    app.add_handler(CallbackQueryHandler(admin_callback, pattern="^admin_"))
    # Message handler for admin auth
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print("🔥 OGGY_KILLER bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()