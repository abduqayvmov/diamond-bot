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
START_BALANCE = 1000  # yangi foydalanuvchiga beriladigan boshlang'ich olmos

router = Router()

# Faol "berish" (giveaway) xabarlarini xotirada saqlash uchun:
# key: message_id (str) -> {"amount": int, "sender_id": int, "claimed": set(user_id)}
active_giveaways: dict[str, dict] = {}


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

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    await start_web_server()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
