import asyncio
import json
import logging
import os

from aiogram import Bot, Dispatcher, Router, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiohttp import web

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", 10000))
BALANCE_FILE = "balances.json"
GIVEAWAYS_FILE = "giveaways.json"
START_BALANCE = 1000  # yangi foydalanuvchiga beriladigan boshlang'ich olmos

ADMIN_ID = 8518760214  # shu foydalanuvchiga cheksiz (juda katta) balans beriladi
UNLIMITED_BALANCE = 999_999_999_999

router = Router()


# ---------- Balans bilan ishlash ----------

def load_balances() -> dict:
    if not os.path.exists(BALANCE_FILE):
        return {}
    with open(BALANCE_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return {}


def save_balances(balances: dict) -> None:
    with open(BALANCE_FILE, "w", encoding="utf-8") as f:
        json.dump(balances, f, ensure_ascii=False, indent=2)


def get_balance(user_id: int) -> int:
    balances = load_balances()
    key = str(user_id)
    if key not in balances:
        balances[key] = START_BALANCE
        save_balances(balances)
        return START_BALANCE
    return balances[key]


def set_balance(user_id: int, amount: int) -> None:
    balances = load_balances()
    balances[str(user_id)] = amount
    save_balances(balances)


def add_balance(user_id: int, amount: int) -> int:
    new_balance = get_balance(user_id) + amount
    set_balance(user_id, new_balance)
    return new_balance


# ---------- Giveaway (tugma orqali berish) ma'lumotlarini saqlash ----------
# Diskka saqlanadi, shunda bot qayta ishga tushsa ham "muddati tugagan" bo'lib qolmaydi.

def load_giveaways() -> dict:
    if not os.path.exists(GIVEAWAYS_FILE):
        return {}
    with open(GIVEAWAYS_FILE, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return {}
    # claimed ro'yxatini set'ga o'giramiz (JSON list sifatida saqlanadi)
    for key, value in data.items():
        value["claimed"] = set(value.get("claimed", []))
    return data


def save_giveaways(giveaways: dict) -> None:
    serializable = {}
    for key, value in giveaways.items():
        serializable[key] = {
            "amount": value["amount"],
            "sender_id": value["sender_id"],
            "claimed": list(value["claimed"]),
        }
    with open(GIVEAWAYS_FILE, "w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False, indent=2)


active_giveaways: dict = load_giveaways()


# ---------- /give buyrug'i ----------

@router.message(Command("give"))
async def give_handler(message: Message):
    args = message.text.split()
    if len(args) != 2 or not args[1].isdigit():
        await message.reply("❗️ To'g'ri format: /give 100")
        return

    amount = int(args[1])
    if amount <= 0:
        await message.reply("❗️ Miqdor musbat son bo'lishi kerak.")
        return

    sender = message.from_user
    sender_name = sender.full_name

    # ---- HOLAT 1: Kimgadir reply qilingan bo'lsa -> to'g'ridan-to'g'ri o'tkazma ----
    if message.reply_to_message:
        receiver = message.reply_to_message.from_user

        if receiver.is_bot:
            await message.reply("❗️ Botga xayriya qila olmaysiz.")
            return

        if sender.id == receiver.id:
            await message.reply("❗️ O'zingizga o'zingiz xayriya qila olmaysiz.")
            return

        receiver_name = receiver.full_name

        add_balance(receiver.id, amount)

        text = (
            f'<a href="tg://user?id={sender.id}">{sender_name}</a> '
            f'💎{amount} '
            f'<a href="tg://user?id={receiver.id}">{receiver_name}</a>-ga xayriya qildi!'
        )

        await message.answer(text)
        return

    # ---- HOLAT 2: Reply qilinmagan bo'lsa -> tugma orqali hammaga bepul ----
    text = (
        f'<a href="tg://user?id={sender.id}">{sender_name}</a> baham ko\'rish '
        f'💎{amount} olmoslari!\n'
        f'💎{amount} ta olish uchun bosing!'
    )

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Bosing", callback_data=f"claim:{amount}")]
        ]
    )

    sent = await message.answer(text, reply_markup=keyboard)

    active_giveaways[str(sent.message_id)] = {
        "amount": amount,
        "sender_id": sender.id,
        "claimed": set(),
    }
    save_giveaways(active_giveaways)


@router.callback_query(F.data.startswith("claim:"))
async def claim_handler(callback: CallbackQuery):
    giveaway = active_giveaways.get(str(callback.message.message_id))

    if not giveaway:
        await callback.answer("❗️ Bu taklif muddati tugagan.", show_alert=True)
        return

    user_id = callback.from_user.id

    if user_id in giveaway["claimed"]:
        await callback.answer("❗️ Siz allaqachon olib bo'lgansiz!", show_alert=True)
        return

    amount = giveaway["amount"]
    giveaway["claimed"].add(user_id)
    save_giveaways(active_giveaways)
    add_balance(user_id, amount)

    await callback.answer("💎 Sizning hisobingizga qo'shildi!", show_alert=True)


# ---------- Render uchun web server (health check) ----------
# Render "Web Service" sifatida ishlashi uchun portni tinglashi kerak,
# aks holda deploy "port bind bo'lmadi" deb fail bo'ladi.

async def health(request):
    return web.Response(text="Bot ishlayapti ✅")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable topilmadi!")

    # Admin uchun har doim juda katta (amalda cheksiz) balans o'rnatiladi
    set_balance(ADMIN_ID, UNLIMITED_BALANCE)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    await start_web_server()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
