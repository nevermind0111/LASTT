import sqlite3
import logging
import asyncio
from datetime import datetime, timedelta
from threading import Thread
import os

from flask import Flask, render_template, request, jsonify
from aiogram import Bot, Dispatcher, Router, F
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.client.default import DefaultBotProperties

TOKEN = "8733448156:AAFkVO59emlRIazwOVXGewwK0UGeEb5SAos"
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://fitness-miniapp.onrender.com")
ADMIN_IDS = [601663687]

logging.basicConfig(level=logging.INFO)

bot = Bot(
    token=TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)

dp = Dispatcher()
router = Router()
dp.include_router(router)

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "bookings.db")

conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_date TEXT,
    booking_time TEXT,
    full_name TEXT,
    username TEXT,
    comment TEXT,
    user_id INTEGER
)
""")

try:
    cursor.execute("ALTER TABLE bookings ADD COLUMN user_id INTEGER")
except:
    pass

conn.commit()


def cleanup_old():
    now = datetime.now()

    cursor.execute("SELECT id, booking_date, booking_time FROM bookings")

    rows = cursor.fetchall()

    for booking_id, d, t in rows:
        try:
            dt = datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M")

            if dt <= now:
                cursor.execute(
                    "DELETE FROM bookings WHERE id=?",
                    (booking_id,)
                )
        except:
            pass

    conn.commit()


def booked_slots():
    cleanup_old()

    cursor.execute("SELECT booking_date, booking_time FROM bookings")

    return [f"{x[0]}|{x[1]}" for x in cursor.fetchall()]


def create_dates_keyboard():
    builder = InlineKeyboardBuilder()

    for i in range(7):
        d = datetime.now() + timedelta(days=i)

        builder.button(
            text=f"✨ {d.strftime('%d.%m')}",
            callback_data=f"date|{d.strftime('%Y-%m-%d')}"
        )

    builder.adjust(2)

    return builder.as_markup()


def create_slots_keyboard(date_str):
    builder = InlineKeyboardBuilder()

    booked = booked_slots()

    for hour in range(10, 21):
        slot = f"{hour}:00"

        dt = datetime.strptime(
            f"{date_str} {slot}",
            "%Y-%m-%d %H:%M"
        )

        if dt <= datetime.now():
            continue

        key = f"{date_str}|{slot}"

        if key in booked:
            continue

        builder.button(
            text=f"🤍 {slot}",
            callback_data=f"book|{date_str}|{slot}"
        )

    builder.adjust(3)

    return builder.as_markup()


async def send_admin_notification(text):
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, text)
        except Exception as e:
            print(e)


@router.message(Command("start"))
async def start(message: Message):
    keyboard_buttons = [
        [
            InlineKeyboardButton(
                text="✨ Mini App",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ],
        [
            InlineKeyboardButton(
                text="📅 Запис через Telegram",
                callback_data="tg_booking"
            )
        ],
        [
            InlineKeyboardButton(
                text="🗓 Мої бронювання",
                callback_data="my_bookings"
            )
        ]
    ]

    if message.from_user.id in ADMIN_IDS:
        keyboard_buttons.append([
            InlineKeyboardButton(
                text="📋 Перевірити резервації",
                callback_data="admin_bookings"
            )
        ])

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

    await message.answer_photo(
        photo="https://images.unsplash.com/photo-1517836357463-d25dfeac3438?q=80&w=1400",
        caption=(
            "✨ <b>Онлайн запис на тренування</b>\n\n"
            "🤍 Wellness • Fitness • Stretching\n\n"
            "Оберіть формат запису ✨"
        ),
        reply_markup=keyboard
    )


@router.callback_query(F.data == "tg_booking")
async def tg_booking(callback: CallbackQuery):
    await callback.message.answer(
        "📅 <b>Оберіть дату тренування</b>",
        reply_markup=create_dates_keyboard()
    )


@router.callback_query(F.data == "my_bookings")
async def my_bookings(callback: CallbackQuery):
    cursor.execute(
        """
        SELECT id, booking_date, booking_time
        FROM bookings
        WHERE user_id=?
        ORDER BY booking_date, booking_time
        """,
        (callback.from_user.id,)
    )

    bookings = cursor.fetchall()

    if not bookings:
        await callback.message.answer("❌ У вас немає активних бронювань")
        return

    for booking_id, booking_date, booking_time in bookings:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[[ 
                InlineKeyboardButton(
                    text="❌ Скасувати бронювання",
                    callback_data=f"cancel_booking|{booking_id}"
                )
            ]]
        )

        await callback.message.answer(
            f"📅 {booking_date}\n⏰ {booking_time}",
            reply_markup=keyboard
        )


@router.callback_query(F.data == "admin_bookings")
async def admin_bookings(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return

    cleanup_old()

    cursor.execute(
        """
        SELECT id, booking_date, booking_time, full_name, username, comment
        FROM bookings
        ORDER BY booking_date, booking_time
        """
    )

    bookings = cursor.fetchall()

    if not bookings:
        await callback.message.answer("📭 Немає активних резервацій")
        return

    text = "📋 <b>Активні резервації</b>\n\n"

    for booking in bookings:
        booking_id, booking_date, booking_time, full_name, username, comment = booking

        text += (
            f"🆔 #{booking_id}\n"
            f"👤 {full_name}\n"
            f"📱 @{username}\n"
            f"📅 {booking_date}\n"
            f"⏰ {booking_time}\n"
            f"💬 {comment}\n\n"
        )

    await callback.message.answer(text)


@router.callback_query(F.data.startswith("date|"))
async def choose_date(callback: CallbackQuery):
    _, date_str = callback.data.split("|")

    await callback.message.answer(
        f"⏰ <b>Вільний час на {date_str}</b>",
        reply_markup=create_slots_keyboard(date_str)
    )


@router.callback_query(F.data.startswith("book|"))
async def make_booking(callback: CallbackQuery):
    _, booking_date, booking_time = callback.data.split("|")

    full_name = callback.from_user.full_name
    username = callback.from_user.username or "no_username"
    user_id = callback.from_user.id

    key = f"{booking_date}|{booking_time}"

    if key in booked_slots():
        await callback.message.answer("❌ Цей час вже зайнятий")
        return

    cursor.execute("""
        INSERT INTO bookings (
            booking_date,
            booking_time,
            full_name,
            username,
            comment,
            user_id
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        booking_date,
        booking_time,
        full_name,
        username,
        "Telegram booking",
        user_id
    ))

    booking_id = cursor.lastrowid

    conn.commit()

    notify_text = (
        f"✨ <b>Нова бронь</b>\n\n"
        f"👤 <b>{full_name}</b>\n"
        f"📱 @{username}\n"
        f"📅 {booking_date}\n"
        f"⏰ {booking_time}\n\n"
        f"❌ Скасування:\n"
        f"/cancel_{booking_id}"
    )

    await send_admin_notification(notify_text)

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[[ 
            InlineKeyboardButton(
                text="❌ Скасувати бронювання",
                callback_data=f"cancel_booking|{booking_id}"
            )
        ]]
    )

    await callback.message.answer(
        "🤍 Ви успішно записані",
        reply_markup=keyboard
    )


@router.callback_query(F.data.startswith("cancel_booking|"))
async def cancel_booking_button(callback: CallbackQuery):
    booking_id = int(callback.data.split("|")[1])

    cursor.execute(
        "SELECT user_id FROM bookings WHERE id=?",
        (booking_id,)
    )

    booking = cursor.fetchone()

    if not booking:
        await callback.message.answer("❌ Бронювання не знайдено")
        return

    if callback.from_user.id != booking[0] and callback.from_user.id not in ADMIN_IDS:
        await callback.message.answer("⛔ Ви не можете скасувати чуже бронювання")
        return

    cursor.execute(
        "DELETE FROM bookings WHERE id=?",
        (booking_id,)
    )

    conn.commit()

    await callback.message.answer("🤍 Ваш запис скасовано")


@router.message(F.text.startswith("/cancel_"))
async def cancel_booking(message: Message):
    try:
        booking_id = int(message.text.replace("/cancel_", ""))
    except:
        return

    cursor.execute(
        "DELETE FROM bookings WHERE id=?",
        (booking_id,)
    )

    conn.commit()

    await message.answer("🤍 Ваш запис скасовано")


@app.route("/")
def home():
    cleanup_old()

    return render_template(
        "index.html",
        booked_slots=booked_slots()
    )


@app.route("/api/book", methods=["POST"])
def api_book():
    cleanup_old()

    data = request.json
    print("BOOKING DATA:", data)

    booking_date = data["date"]
    booking_time = data["time"]
    full_name = data["name"]
    username = data.get("username", "no_username").replace("@", "")
    comment = data.get("comment", "Mini app booking")
    telegram_user_id = data.get("telegram_user_id")

    key = f"{booking_date}|{booking_time}"

    if key in booked_slots():
        return jsonify({"success": False})

    cursor.execute("""
        INSERT INTO bookings (
            booking_date,
            booking_time,
            full_name,
            username,
            comment,
            user_id
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        booking_date,
        booking_time,
        full_name,
        username,
        comment,
        telegram_user_id
    ))

    booking_id = cursor.lastrowid

    conn.commit()

    notify_text = (
        f"✨ <b>Нова бронь через Mini App</b>\n\n"
        f"🆔 #{booking_id}\n"
        f"👤 <b>{full_name}</b>\n"
        f"📱 @{username}\n"
        f"📅 {booking_date}\n"
        f"⏰ {booking_time}\n"
        f"💬 {comment}\n\n"
        f"❌ Скасування:\n"
        f"/cancel_{booking_id}"
    )

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(send_admin_notification(notify_text))
        loop.close()
    except Exception as e:
        print(e)

    return jsonify({"success": True})


def run_flask():
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)


async def main():
    Thread(target=run_flask).start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    print(f"Mini App URL: {WEBAPP_URL}")
    asyncio.run(main())
