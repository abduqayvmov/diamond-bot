import asyncio
import json
import logging
import os

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from aiohttp import web

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", 10000))
BALANCE_FILE = "balances.json"
START_BALANCE = 1000  # yangi foydalanuvchiga beriladigan boshlang'ich olmos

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


# ---------- Buyruqlar ----------

@router.message(CommandStart())
async def start_handler(message: Message):
    balance = get_balance(message.from_user.id)
    await message.answer(
        f"👋 Xush kelibsiz!\n"
        f"💎 Sizning balansingiz: {balance}\n\n"
        f"Birovga olmos xayriya qilish uchun, uning xabariga reply qilib:\n"
        f"<code>/give miqdor</code> deb yozing."
    )


@router.message(Command("balance"))
async def balance_handler(message: Message):
    balance = get_balance(message.from_user.id)
    await message.answer(f"💎 Sizning balansingiz: {balance}")


@router.message(Command("give"))
async def give_handler(message: Message):
    if not message.reply_to_message:
        await message.reply("❗️ Kimgadir reply qilib /give miqdor deb yozing.\nMasalan: /give 100")
        return

    args = message.text.split()
    if len(args) != 2 or not args[1].isdigit():
        await message.reply("❗️ To'g'ri format: /give 100")
        return

    amount = int(args[1])
    if amount <= 0:
        await message.reply("❗️ Miqdor musbat son bo'lishi kerak.")
        return

    sender = message.from_user
    receiver = message.reply_to_message.from_user

    if receiver.is_bot:
        await message.reply("❗️ Botga xayriya qila olmaysiz.")
        return

    if sender.id == receiver.id:
        await message.reply("❗️ O'zingizga o'zingiz xayriya qila olmaysiz.")
        return

    sender_balance = get_balance(sender.id)
    if sender_balance < amount:
        await message.reply(f"❗️ Balansingizda yetarli olmos yo'q. Balansingiz: {sender_balance}💎")
        return

    receiver_balance = get_balance(receiver.id)

    set_balance(sender.id, sender_balance - amount)
    set_balance(receiver.id, receiver_balance + amount)

    sender_name = sender.full_name
    receiver_name = receiver.full_name

    text = (
        f'<a href="tg://user?id={sender.id}">{sender_name}</a> '
        f'💎{amount} '
        f'<a href="tg://user?id={receiver.id}">{receiver_name}</a>-ga xayriya qildi!'
    )

    await message.answer(text)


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
