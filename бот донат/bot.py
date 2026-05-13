# bot.py
import asyncio
import logging
import sqlite3
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, LabeledPrice, PreCheckoutQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

import config

logging.basicConfig(level=logging.INFO)

bot = Bot(token=config.TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ======================= БАЗА ДАННЫХ =======================
conn = sqlite3.connect('donations.db', check_same_thread=False)
cur = conn.cursor()

cur.execute('''CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, username TEXT, full_name TEXT, joined_at TEXT)''')

cur.execute('''CREATE TABLE IF NOT EXISTS donations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, full_name TEXT, amount REAL,
                currency TEXT, method TEXT, date TEXT)''')

cur.execute('''CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY, value TEXT)''')

def init_prices():
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                ("rub_amounts", str(config.RUB_AMOUNTS)))
    cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                ("stars_amounts", str(config.STARS_AMOUNTS)))
    conn.commit()

init_prices()

def get_prices(key):
    cur.execute("SELECT value FROM settings WHERE key=?", (key,))
    result = cur.fetchone()
    return eval(result[0]) if result else []

def save_prices(key, price_list):
    cur.execute("REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(price_list)))
    conn.commit()

def save_user(user):
    cur.execute("INSERT OR IGNORE INTO users VALUES (?,?,?,?)",
                (user.id, user.username, user.full_name, datetime.now().isoformat()))
    conn.commit()

def save_donation(user_id, full_name, amount, currency, method):
    cur.execute("INSERT INTO donations (user_id, full_name, amount, currency, method, date) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, full_name, amount, currency, method, datetime.now().isoformat()))
    conn.commit()

# ======================= FSM =======================
class Form(StatesGroup):
    waiting_check = State()
    broadcast = State()
    custom_amount = State()
    edit_prices = State()

# ======================= Клавиатуры =======================
def main_menu(user_id: int):
    buttons = [
        [InlineKeyboardButton(text="💰 Донат в рублях", callback_data="rub")],
        [InlineKeyboardButton(text="⭐ Донат звёздами", callback_data="stars")]
    ]
    if user_id == config.ADMIN_ID:
        buttons.append([InlineKeyboardButton(text="📊 Админ панель", callback_data="admin")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def back_button():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="← Назад", callback_data="back")]])

# ======================= Старт =======================
@dp.message(Command("start"))
async def start(message: Message):
    save_user(message.from_user)
    await message.answer(
        "👋 Добро пожаловать!\n\n"
        "Это официальный бот донатов Донне Геле ❤️\n"
        "Выберите способ поддержки:",
        reply_markup=main_menu(message.from_user.id)
    )

# ======================= RUB =======================
@dp.callback_query(F.data == "rub")
async def rub_menu(call: CallbackQuery):
    prices = get_prices("rub_amounts")
    buttons = [[InlineKeyboardButton(text=f"{amt} ₽", callback_data=f"rub_{amt}")] for amt in prices]
    buttons.append([InlineKeyboardButton(text="🔸 Другая сумма", callback_data="rub_custom")])
    buttons.append([InlineKeyboardButton(text="← Назад", callback_data="back")])
    await call.message.edit_text("💰 Выберите сумму доната в рублях:", 
                                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

@dp.callback_query(F.data.startswith("rub_"))
async def process_rub(call: CallbackQuery, state: FSMContext):
    amount = int(call.data.split("_")[1])
    await state.update_data(amount=amount, currency="RUB")
    await call.message.edit_text(
        f"✅ Вы выбрали: <b>{amount} ₽</b>\n\n{config.REQUISITES}\n\nПришлите фото чека.",
        reply_markup=back_button(), parse_mode="HTML"
    )
    await state.set_state(Form.waiting_check)

@dp.callback_query(F.data == "rub_custom")
async def rub_custom(call: CallbackQuery, state: FSMContext):
    await call.message.edit_text("Введите свою сумму в рублях (от 1000 ₽):")
    await state.set_state(Form.custom_amount)
    await state.update_data(currency="RUB")

# ======================= STARS =======================
@dp.callback_query(F.data == "stars")
async def stars_menu(call: CallbackQuery):
    prices = get_prices("stars_amounts")
    buttons = [[InlineKeyboardButton(text=f"{amt} ⭐", callback_data=f"star_{amt}")] for amt in prices]
    buttons.append([InlineKeyboardButton(text="🔸 Другая сумма", callback_data="star_custom")])
    buttons.append([InlineKeyboardButton(text="← Назад", callback_data="back")])
    await call.message.edit_text("⭐ Выберите количество Telegram Stars:", 
                                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

@dp.callback_query(F.data.startswith("star_"))
async def process_stars(call: CallbackQuery):
    stars = int(call.data.split("_")[1])
    await bot.send_invoice(
        chat_id=call.from_user.id,
        title="Донат Донне Геле",
        description=f"Поддержка • {stars} Stars",
        payload="donate_stars",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="Донат", amount=stars)]
    )

@dp.callback_query(F.data == "star_custom")
async def star_custom(call: CallbackQuery, state: FSMContext):
    await call.message.edit_text("Введите количество Stars (от 1000):")
    await state.set_state(Form.custom_amount)
    await state.update_data(currency="STARS")

# ======================= Своя сумма =======================
@dp.message(Form.custom_amount)
async def process_custom(message: Message, state: FSMContext):
    try:
        amount = int(message.text)
        data = await state.get_data()
        if (data.get("currency") == "RUB" and amount < 1000) or (data.get("currency") == "STARS" and amount < 1000):
            await message.answer("❗ Минимум 1000")
            return

        await state.update_data(amount=amount)

        if data.get("currency") == "RUB":
            await message.answer(f"✅ Вы выбрали {amount} ₽\n\n{config.REQUISITES}\n\nПришлите фото чека.", 
                               parse_mode="HTML")
            await state.set_state(Form.waiting_check)
        else:
            await bot.send_invoice(
                chat_id=message.from_user.id,
                title="Донат Донне Геле",
                description=f"Поддержка • {amount} Stars",
                payload="donate_stars",
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label="Донат", amount=amount)]
            )
            await state.clear()
    except:
        await message.answer("Введите число!")

# ======================= Stars Payment =======================
@dp.message(F.successful_payment)
async def successful_payment(message: Message):
    amount = message.successful_payment.total_amount
    user = message.from_user
    save_user(user)
    save_donation(user.id, user.full_name, amount, "STARS", "Telegram Stars")

    await message.answer("✅ Спасибо! Оплата прошла успешно ❤️")

    await bot.send_message(
        config.ADMIN_ID,
        f"🔥 Новый донат Stars!\n👤 {user.full_name}\n⭐ Сумма: {amount} Stars",
        parse_mode="HTML"
    )

# ======================= Чек =======================
@dp.message(Form.waiting_check, F.photo)
async def handle_check(message: Message, state: FSMContext):
    data = await state.get_data()
    amount = data.get("amount")
    user = message.from_user
    save_donation(user.id, user.full_name, amount, "RUB", "ЮMoney")

    await bot.send_photo(
        config.ADMIN_ID,
        message.photo[-1].file_id,
        caption=f"💰 Новый донат ЮMoney!\n👤 {user.full_name}\n💵 {amount} ₽",
        parse_mode="HTML"
    )
    await message.answer("✅ Чек отправлен администратору. Спасибо!")
    await state.clear()

# ======================= АДМИН ПАНЕЛЬ =======================
@dp.callback_query(F.data == "admin")
async def admin_panel(call: CallbackQuery):
    if call.from_user.id != config.ADMIN_ID: return
    
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="👥 Пользователи", callback_data="admin_users")],
        [InlineKeyboardButton(text="📜 История донатов", callback_data="admin_history")],
        [InlineKeyboardButton(text="✉️ Рассылка", callback_data="broadcast")],
        [InlineKeyboardButton(text="💰 Изменить цены RUB", callback_data="edit_rub")],
        [InlineKeyboardButton(text="⭐ Изменить цены Stars", callback_data="edit_stars")],
        [InlineKeyboardButton(text="🔙 Главное меню", callback_data="back")]
    ])
    await call.message.edit_text("🛠 <b>Админ панель</b>", reply_markup=kb, parse_mode="HTML")

# ======================= НОВАЯ ФУНКЦИЯ — КОЛИЧЕСТВО ПОЛЬЗОВАТЕЛЕЙ =======================
@dp.callback_query(F.data == "admin_users")
async def admin_users(call: CallbackQuery):
    cur.execute("SELECT COUNT(*) FROM users")
    total_users = cur.fetchone()[0]
    
    cur.execute("SELECT COUNT(*) FROM users WHERE joined_at >= date('now', '-1 day')")
    today_users = cur.fetchone()[0]

    await call.message.edit_text(
        f"👥 <b>Пользователи бота</b>\n\n"
        f"Всего зарегистрировано: <b>{total_users}</b>\n"
        f"За сегодня: <b>{today_users}</b>",
        reply_markup=back_button(),
        parse_mode="HTML"
    )

# ======================= Остальные функции =======================
@dp.callback_query(F.data == "admin_stats")
async def admin_stats(call: CallbackQuery):
    cur.execute("SELECT SUM(amount) FROM donations WHERE currency='RUB'")
    rub = cur.fetchone()[0] or 0
    cur.execute("SELECT SUM(amount) FROM donations WHERE currency='STARS'")
    stars = cur.fetchone()[0] or 0
    await call.message.edit_text(
        f"📊 <b>Общий баланс</b>\n\n💰 Рубли: {rub} ₽\n⭐ Stars: {stars}",
        reply_markup=back_button(), parse_mode="HTML"
    )

@dp.callback_query(F.data == "admin_history")
async def admin_history(call: CallbackQuery):
    cur.execute("SELECT * FROM donations ORDER BY id DESC LIMIT 15")
    rows = cur.fetchall()
    text = "📜 <b>Последние донаты:</b>\n\n"
    for r in rows:
        text += f"• {r[3]} {r[4]} — {r[2]}\n"
    await call.message.edit_text(text or "Пока донатов нет", reply_markup=back_button(), parse_mode="HTML")

@dp.callback_query(F.data.in_(["edit_rub", "edit_stars"]))
async def edit_prices_start(call: CallbackQuery, state: FSMContext):
    key = "rub_amounts" if "rub" in call.data else "stars_amounts"
    current = get_prices(key)
    await call.message.edit_text(
        f"Текущие цены:\n<code>{current}</code>\n\n"
        "Отправьте новый список через запятую (например: 150, 300, 500, 1000)",
        parse_mode="HTML"
    )
    await state.update_data(edit_key=key)
    await state.set_state(Form.edit_prices)

@dp.message(Form.edit_prices)
async def save_new_prices(message: Message, state: FSMContext):
    try:
        new_list = [int(x.strip()) for x in message.text.split(",")]
        data = await state.get_data()
        save_prices(data["edit_key"], new_list)
        await message.answer("✅ Цены успешно обновлены!")
        await state.clear()
    except:
        await message.answer("❌ Ошибка. Введите числа через запятую.")

@dp.callback_query(F.data == "broadcast")
async def start_broadcast(call: CallbackQuery, state: FSMContext):
    await call.message.answer("Введите текст для рассылки:")
    await state.set_state(Form.broadcast)

@dp.message(Form.broadcast)
async def process_broadcast(message: Message, state: FSMContext):
    cur.execute("SELECT id FROM users")
    users = cur.fetchall()
    count = 0
    for (uid,) in users:
        try:
            await bot.send_message(uid, message.text)
            count += 1
        except:
            pass
    await message.answer(f"✅ Рассылка завершена!\nОтправлено: {count} пользователям")
    await state.clear()

@dp.callback_query(F.data == "back")
async def back(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text("Главное меню:", reply_markup=main_menu(call.from_user.id))

# ======================= Запуск =======================
async def main():
    print("✅ Бот запущен — добавлена статистика пользователей!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())