"""ZecPay — accept private Zcash payments in Telegram.

/invoice 0.5 sneakers  -> ZIP-321 payment request + QR, order number in the encrypted memo
buyer opens the share link -> gets the same QR in their own chat
watcher (viewing key only) sees the shielded payment, matches the memo -> both sides get "PAID".
"""
import asyncio
import io
import logging
import os
import shlex
import time
from html import escape

import qrcode
from dotenv import load_dotenv
from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

from . import report, watcher
from .db import DB
from .pricing import fiat_label, parse_price, to_zat
from .zip321 import memo_for, payment_uri, zat_to_zec
from decimal import Decimal

load_dotenv()
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
log = logging.getLogger("zecpay")
logging.getLogger("httpx").setLevel(logging.WARNING)       # don't print the bot token in request URLs
logging.getLogger("apscheduler").setLevel(logging.WARNING)

TOKEN = os.environ["BOT_TOKEN"]
ADDRESS = os.environ["MERCHANT_ADDRESS"]                 # unified (u1… / utest1…) address of the shop
DEVTOOL = os.getenv("DEVTOOL_PATH", "zcash-devtool")
WALLET_DIR = os.getenv("WALLET_DIR", "./watch-wallet")
WALLET_DB = os.getenv("WALLET_DB", os.path.join(WALLET_DIR, "data.sqlite"))
SYNC_ARGS = shlex.split(os.getenv("SYNC_ARGS", ""))
POLL = int(os.getenv("POLL_SECONDS", "30"))
ADMINS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DEMO = os.getenv("DEMO_MODE", "0") == "1"
NETWORK = os.getenv("NETWORK", "testnet")
SHOP_NAME = os.getenv("SHOP_NAME", "ZecPay")              # shown to buyers in invoices and wallet labels

db = DB(os.getenv("DB_PATH", "zecpay.sqlite"))


def qr_png(data: str) -> io.BytesIO:
    img = qrcode.make(data, box_size=8, border=3, error_correction=qrcode.constants.ERROR_CORRECT_M)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def uri_for(inv) -> str:
    return payment_uri(ADDRESS, inv["amount_zat"], memo_for(inv["id"]), f"{SHOP_NAME} order #{inv['id']}: {inv['item']}")


UNIT = "TAZ" if NETWORK == "testnet" else "ZEC"


def price_line(inv) -> str:
    z = f"<b>{zat_to_zec(inv['amount_zat'])} {UNIT}</b>"
    if inv["fiat_cur"]:
        return f"<b>{fiat_label(Decimal(inv['fiat_amount']), inv['fiat_cur'])}</b> ≈ {z}"
    return z


def invoice_text(inv, uri: str) -> str:
    return (f"🧾 <b>Invoice #{inv['id']}</b>\n"
            f"{escape(inv['item'])} · {price_line(inv)}\n\n"
            f"Scan the QR with any Zcash wallet (Zodl, Zingo, Ywallet…).\n"
            f"🔒 Memo <code>{memo_for(inv['id'])}</code> is encrypted on-chain.\n\n"
            f"<code>{escape(uri)}</code>")


def is_owner(update: Update) -> bool:
    return not ADMINS or update.effective_user.id in ADMINS


async def send_invoice_to(chat_msg, inv, buyer_view: bool):
    uri = uri_for(inv)
    await chat_msg.reply_photo(qr_png(uri), caption=invoice_text(inv, uri), parse_mode=ParseMode.HTML)
    if buyer_view:
        await chat_msg.reply_text("I'll message you here as soon as your payment arrives. 👀")


# ---------------- commands ----------------
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    arg = ctx.args[0] if ctx.args else ""
    if arg.startswith("pay_") and arg[4:].isdigit():          # buyer opened a share link
        inv = db.get(int(arg[4:]))
        if not inv:
            await update.message.reply_text("This invoice doesn't exist.")
            return
        if inv["status"] == "paid":
            await update.message.reply_text(f"✅ Invoice #{inv['id']} is already paid.")
            return
        db.set_buyer(inv["id"], update.effective_chat.id)
        await send_invoice_to(update.message, inv, buyer_view=True)
        return
    if arg.startswith("buy_") and arg[4:].isdigit():          # buyer tapped "Buy" on a product card
        await buy(update, ctx, int(arg[4:]))
        return
    await update.message.reply_text(
        "👋 Hi! I'm ZecPay — get paid in private Zcash right here in Telegram.\n\n"
        "• /invoice 0.5 sneakers — one-off payment request\n"
        "• /invoice 25000 KZT sneakers — price in tenge, paid in ZEC\n"
        "• /product 25000 KZT Nike Air — a product card with a Buy button for your channel\n"
        "• /orders — your recent invoices\n"
        "• /report — sales report for you or your accountant\n"
        "• /help — how it works")


async def help_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "How it works:\n"
        "1. /invoice <amount> <item> creates a ZIP-321 payment request + QR.\n"
        "2. Send the buyer the share link.\n"
        "3. The buyer pays from a Zcash wallet; the order number travels in the encrypted memo.\n"
        "4. I watch the shop address with a VIEWING key only (I can see payments, never move money) "
        "and tell both of you when it's paid.")


async def invoice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        await update.message.reply_text("Only the shop owner can create invoices.")
        return
    try:
        amount, cur, item = parse_price(ctx.args)
    except ValueError:
        await update.message.reply_text("Usage: /invoice <price> [KZT|USD] <item>\n"
                                        "Examples:\n/invoice 0.5 sneakers\n/invoice 25000 KZT sneakers")
        return
    try:
        amount_zat, rate = await to_zat(amount, cur)
    except Exception as e:
        log.warning("rate: %s", e)
        await update.message.reply_text("Couldn't get the ZEC exchange rate right now — try again in a minute or price in ZEC.")
        return
    inv_id = db.create(update.effective_chat.id, item, amount_zat,
                       fiat_amount=amount if cur != "ZEC" else None, fiat_cur=cur if cur != "ZEC" else None)
    inv = db.get(inv_id)
    uri = uri_for(inv)
    link = f"https://t.me/{ctx.bot.username}?start=pay_{inv_id}"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("📤 Share with buyer", url=f"https://t.me/share/url?url={link}&text=Pay%20for%20order%20%23{inv_id}")]])
    await update.message.reply_photo(qr_png(uri), caption=invoice_text(inv, uri), parse_mode=ParseMode.HTML, reply_markup=kb)
    if rate:
        await update.message.reply_text(f"💱 Rate: 1 ZEC = {fiat_label(rate, cur)} (CoinGecko). Locked for this invoice.")
    log.info("invoice #%s %s zat for %r", inv_id, amount_zat, item)


async def product(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Create a product card with a Buy button — forward it to your shop channel."""
    if not is_owner(update):
        await update.message.reply_text("Only the shop owner can add products.")
        return
    try:
        amount, cur, item = parse_price(ctx.args)
    except ValueError:
        await update.message.reply_text("Usage: /product <price> [KZT|USD] <item>\nExample: /product 25000 KZT Nike Air Force 1")
        return
    pid = db.add_product(update.effective_chat.id, item, amount, cur)
    price = fiat_label(amount, cur) if cur != "ZEC" else f"{amount.normalize()} {UNIT}"
    link = f"https://t.me/{ctx.bot.username}?start=buy_{pid}"
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("💎 Buy with ZEC", url=link)]])
    await update.message.reply_text(
        f"🛍 <b>{escape(item)}</b>\n{escape(price)}\n\n"
        f"Pay privately with Zcash — tap <b>Buy</b>, you'll get your own invoice in a private chat.\n"
        f"<i>Nobody sees who bought or how much they paid.</i>",
        parse_mode=ParseMode.HTML, reply_markup=kb)
    await update.message.reply_text("☝️ Forward this card to your shop channel or group. "
                                    "Every buyer who taps Buy gets a separate invoice with its own order number.")


async def buy(update: Update, ctx: ContextTypes.DEFAULT_TYPE, pid: int):
    p = db.product(pid)
    if not p:
        await update.message.reply_text("This product no longer exists.")
        return
    amount, cur = Decimal(p["price"]), p["currency"]
    try:
        amount_zat, _ = await to_zat(amount, cur)
    except Exception as e:
        log.warning("rate: %s", e)
        await update.message.reply_text("Couldn't get the ZEC exchange rate right now — please try again in a minute.")
        return
    inv_id = db.create(p["seller_chat"], p["item"], amount_zat,
                       fiat_amount=amount if cur != "ZEC" else None, fiat_cur=cur if cur != "ZEC" else None,
                       product_id=pid, buyer_chat=update.effective_chat.id)
    inv = db.get(inv_id)
    await send_invoice_to(update.message, inv, buyer_view=True)
    who = escape(update.effective_user.first_name or "a buyer")
    await ctx.bot.send_message(p["seller_chat"], f"🛒 New order <b>#{inv_id}</b> · {escape(p['item'])} · {price_line(inv)}\n"
                                                 f"Buyer: {who} — waiting for payment ⏳", parse_mode=ParseMode.HTML)


async def orders(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    rows = db.by_seller(update.effective_chat.id)
    if not rows:
        await update.message.reply_text("No invoices yet. Try /invoice 0.5 sneakers")
        return
    icon = {"pending": "⏳", "paid": "✅", "underpaid": "⚠️"}
    lines = [f"{icon.get(r['status'], '•')} #{r['id']} {escape(r['item'])} — {zat_to_zec(r['amount_zat'])}" for r in rows]
    await update.message.reply_text("\n".join(lines))


async def report_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return
    rows = db.by_seller(update.effective_chat.id, limit=10000)
    if not rows:
        await update.message.reply_text("No sales yet. Try /invoice or /product first.")
        return
    await update.message.reply_text(report.summary(rows, UNIT), parse_mode=ParseMode.HTML)
    await update.message.reply_document(InputFile(report.csv_bytes(rows, UNIT), filename="zecpay-sales.csv"),
                                        caption="Full sales report (CSV) — opens in Excel / Google Sheets.")


async def simulate(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """DEMO_MODE only: pretend a payment arrived (for UI testing without the chain)."""
    if not DEMO or not ctx.args or not ctx.args[0].isdigit():
        return
    inv = db.get(int(ctx.args[0]))
    if inv:
        await settle(ctx.application, inv, inv["amount_zat"], "demo-simulated")


# ---------------- payment watcher ----------------
async def settle(app: Application, inv, paid_zat: int, txid: str):
    status = watcher.match(inv["amount_zat"], paid_zat)
    db.mark(inv["id"], status, paid_zat, txid)
    unit = UNIT
    if status == "paid":
        seller = (f"✅ <b>PAID</b> — {zat_to_zec(paid_zat)} {unit} received\n"
                  f"Order #{inv['id']} · {escape(inv['item'])} — ship it! 📦\n"
                  f"<i>Shielded transaction · memo matched</i>")
        buyer = f"✅ Payment received for order #{inv['id']} ({escape(inv['item'])}). Thank you!"
    else:
        seller = f"⚠️ Order #{inv['id']}: received only {zat_to_zec(paid_zat)} of {zat_to_zec(inv['amount_zat'])} {unit}."
        buyer = f"⚠️ Order #{inv['id']}: we received {zat_to_zec(paid_zat)} {unit}, less than the invoice."
    await app.bot.send_message(inv["seller_chat"], seller, parse_mode=ParseMode.HTML)
    if inv["buyer_chat"]:
        await app.bot.send_message(inv["buyer_chat"], buyer, parse_mode=ParseMode.HTML)
    log.info("invoice #%s -> %s (%s zat, tx %s)", inv["id"], status, paid_zat, txid)


async def notify_detected(app: Application, inv):
    await app.bot.send_message(inv["seller_chat"], f"⏳ Shielded payment detected for order #{inv['id']}… checking memo")


async def poll(ctx: ContextTypes.DEFAULT_TYPE):
    if not db.pending():
        return
    ok = await asyncio.to_thread(watcher.sync, DEVTOOL, WALLET_DIR, SYNC_ARGS)
    if not ok or not os.path.exists(WALLET_DB):
        return
    try:
        received = await asyncio.to_thread(watcher.read_received, WALLET_DB)
    except Exception as e:  # keep the bot alive; log for debugging
        log.warning("read_received: %s", e)
        return
    for r in received:
        if db.seen(r.key):
            continue
        db.mark_seen(r.key)
        if r.order_id is None:
            continue
        inv = db.get(r.order_id)
        if not inv or inv["status"] != "pending":
            continue
        await notify_detected(ctx.application, inv)
        await settle(ctx.application, inv, r.value_zat, r.txid)


def main():
    async def post_init(app: Application):
        await app.bot.set_my_commands([
            BotCommand("invoice", "Create a payment request"),
            BotCommand("product", "Product card with a Buy button"),
            BotCommand("orders", "Recent invoices"),
            BotCommand("report", "Sales report"),
            BotCommand("help", "How it works"),
        ])

    app = Application.builder().token(TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("invoice", invoice))
    app.add_handler(CommandHandler("orders", orders))
    app.add_handler(CommandHandler("product", product))
    app.add_handler(CommandHandler("report", report_cmd))
    if DEMO:
        app.add_handler(CommandHandler("simulate", simulate))
    app.job_queue.run_repeating(poll, interval=POLL, first=5)
    log.info("ZecPay bot started (network=%s, demo=%s, poll=%ss)", NETWORK, DEMO, POLL)
    app.run_polling()


if __name__ == "__main__":
    main()
