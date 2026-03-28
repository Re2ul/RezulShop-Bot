import asyncio
import sqlite3
import logging
import json
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F, Router
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# ============================================================================
# КОНФИГУРАЦИЯ (твои данные)
# ============================================================================

API_TOKEN = '8657827997:AAFkBgk7ZDQhFP29DvTiG2XrYrd2abzEZq8'
ADMIN_IDS = [6264038367]  # твой Telegram ID

ITEMS_PER_PAGE = 5

bot = Bot(token=API_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
router = Router()
dp.include_router(router)

# ============================================================================
# БАЗА ДАННЫХ
# ============================================================================

def init_database():
    conn = sqlite3.connect('rezulshop.db', check_same_thread=False, timeout=30)
    cursor = conn.cursor()
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        full_name TEXT,
        reg_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT,
        price INTEGER NOT NULL,
        photo_id TEXT,
        is_active INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        order_data TEXT,
        total_price INTEGER,
        status TEXT DEFAULT 'waiting_payment',
        admin_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        completed_at TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users (user_id)
    )
    ''')
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS cart (
        user_id INTEGER,
        product_id INTEGER,
        quantity INTEGER DEFAULT 1,
        added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, product_id)
    )
    ''')
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    ''')
    cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', ('sber_phone', '+7 918 014-39-38'))
    cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', ('bybit_uid', '551387077'))
    cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', ('bybit_currencies', 'USDT / TON'))
    cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', ('shop_name', 'RezulShop'))
    conn.commit()
    return conn

conn = init_database()
cursor = conn.cursor()

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def format_price(price: int) -> str:
    return f"{price:,}".replace(',', ' ')

def get_setting(key):
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    return row[0] if row else ''

def get_payment_text():
    sber = get_setting('sber_phone')
    bybit_uid = get_setting('bybit_uid')
    bybit_currencies = get_setting('bybit_currencies')
    shop = get_setting('shop_name')
    return (f"<b>💳 СПОСОБЫ ОПЛАТЫ | {shop}</b>\n\n"
            f"<b>1️⃣ Перевод по СБП (Сбербанк)</b>\n"
            f"• 📞 Номер телефона: {sber}\n"
            f"• 🏦 Получатель: {shop}\n"
            f"• ⚡ Мгновенное зачисление\n\n"
            f"<b>2️⃣ Bybit Pay (UID)</b>\n"
            f"• 🆔 UID: {bybit_uid}\n"
            f"• 💎 Принимаем: {bybit_currencies}\n"
            f"• 🔁 Перевод внутри Bybit, без комиссии\n\n"
            f"<b>📸 После оплаты пришлите скриншот администратору.</b>")

class AddProduct(StatesGroup):
    name = State()
    description = State()
    price = State()
    photo = State()

def get_main_keyboard(user_id: int):
    keyboard = [
        [types.KeyboardButton(text="🛍️ Каталог")],
        [types.KeyboardButton(text="🛒 Корзина"), types.KeyboardButton(text="📋 Мои заказы")],
        [types.KeyboardButton(text="💳 Способы оплаты"), types.KeyboardButton(text="ℹ️ Помощь")]
    ]
    if user_id in ADMIN_IDS:
        keyboard.append([types.KeyboardButton(text="👑 Админ-панель")])
    return types.ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)

@router.message(Command("start"))
async def cmd_start(message: Message):
    user_id = message.from_user.id
    username = message.from_user.username or ""
    full_name = message.from_user.full_name or ""
    cursor.execute('INSERT OR IGNORE INTO users (user_id, username, full_name) VALUES (?, ?, ?)',
                   (user_id, username, full_name))
    conn.commit()
    shop_name = get_setting('shop_name')
    await message.answer(
        f"🌟 <b>Добро пожаловать в {shop_name}!</b>\n\n"
        "🎮 Здесь вы можете приобрести донат для игр и приложений.\n"
        "👇 Используйте кнопки меню.",
        reply_markup=get_main_keyboard(user_id),
        parse_mode="HTML"
    )

@router.message(F.text == "ℹ️ Помощь")
async def help_command(message: Message):
    await message.answer(
        "<b>📖 Помощь</b>\n\n"
        "1. Выберите товар в каталоге и добавьте в корзину.\n"
        "2. Оформите заказ в корзине.\n"
        "3. Оплатите по реквизитам и нажмите «Я оплатил».\n"
        "4. Администратор подтвердит оплату и выдаст товар.",
        parse_mode="HTML"
    )

@router.message(F.text == "💳 Способы оплаты")
async def show_payment_methods(message: Message):
    await message.answer(get_payment_text(), parse_mode="HTML")

@router.message(F.text == "🛍️ Каталог")
async def show_catalog(message: Message, page: int = 0):
    cursor.execute("SELECT id, name, description, price, photo_id FROM products WHERE is_active = 1")
    products = cursor.fetchall()
    if not products:
        await message.answer("📭 Каталог пуст. Добавьте товары через админ-панель.")
        return

    total = len(products)
    pages = (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE
    if page >= pages:
        page = pages - 1
    if page < 0:
        page = 0

    start = page * ITEMS_PER_PAGE
    end = start + ITEMS_PER_PAGE
    page_products = products[start:end]

    nav_buttons = []
    if page > 0:
        nav_buttons.append(types.InlineKeyboardButton(text="◀️ Назад", callback_data=f"catalog_page_{page-1}"))
    if page < pages - 1:
        nav_buttons.append(types.InlineKeyboardButton(text="Вперед ▶️", callback_data=f"catalog_page_{page+1}"))

    for prod in page_products:
        prod_id, name, desc, price, photo_id = prod
        text = f"<b>{name}</b>\n\n{desc[:200]}\n\n💰 Цена: {format_price(price)} руб."
        keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(text="➕ В корзину", callback_data=f"add_to_cart_{prod_id}")],
            [types.InlineKeyboardButton(text="📦 Подробнее", callback_data=f"product_detail_{prod_id}")]
        ])
        if photo_id:
            try:
                await message.answer_photo(photo=photo_id, caption=text, parse_mode="HTML", reply_markup=keyboard)
            except:
                await message.answer(text, parse_mode="HTML", reply_markup=keyboard)
        else:
            await message.answer(text, parse_mode="HTML", reply_markup=keyboard)

    if nav_buttons:
        await message.answer(f"📄 Страница {page+1} из {pages}", reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[nav_buttons]))

@router.callback_query(F.data.startswith("catalog_page_"))
async def catalog_page_callback(callback: CallbackQuery):
    page = int(callback.data.split("_")[2])
    await show_catalog(callback.message, page)
    await callback.answer()

@router.callback_query(F.data.startswith("product_detail_"))
async def product_detail(callback: CallbackQuery):
    prod_id = int(callback.data.split("_")[2])
    cursor.execute("SELECT name, description, price, photo_id FROM products WHERE id = ?", (prod_id,))
    prod = cursor.fetchone()
    if not prod:
        await callback.answer("Товар не найден", show_alert=True)
        return
    name, desc, price, photo_id = prod
    text = f"<b>{name}</b>\n\n{desc}\n\n💰 Цена: {format_price(price)} руб."
    keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="➕ В корзину", callback_data=f"add_to_cart_{prod_id}")],
        [types.InlineKeyboardButton(text="◀️ Назад", callback_data="back_to_catalog")]
    ])
    if photo_id:
        await callback.message.answer_photo(photo=photo_id, caption=text, parse_mode="HTML", reply_markup=keyboard)
    else:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=keyboard)
    await callback.answer()

@router.callback_query(F.data == "back_to_catalog")
async def back_to_catalog(callback: CallbackQuery):
    await show_catalog(callback.message)
    await callback.answer()

@router.callback_query(F.data.startswith("add_to_cart_"))
async def add_to_cart(callback: CallbackQuery):
    user_id = callback.from_user.id
    prod_id = int(callback.data.split("_")[3])
    cursor.execute('''
        INSERT INTO cart (user_id, product_id, quantity) 
        VALUES (?, ?, 1) 
        ON CONFLICT(user_id, product_id) DO UPDATE SET quantity = quantity + 1
    ''', (user_id, prod_id))
    conn.commit()
    await callback.answer("✅ Товар добавлен в корзину!")

@router.message(F.text == "🛒 Корзина")
async def show_cart(message: Message):
    user_id = message.from_user.id
    cursor.execute('''
        SELECT c.product_id, p.name, p.price, c.quantity 
        FROM cart c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.user_id = ?
    ''', (user_id,))
    items = cursor.fetchall()
    if not items:
        await message.answer("🛒 Корзина пуста.")
        return

    total = 0
    text = "<b>🛒 Ваша корзина:</b>\n\n"
    for prod_id, name, price, qty in items:
        subtotal = price * qty
        total += subtotal
        text += f"• {name} x{qty} = {format_price(subtotal)} руб.\n"
    text += f"\n<b>Итого: {format_price(total)} руб.</b>"

    keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="📦 Оформить заказ", callback_data="checkout")],
        [types.InlineKeyboardButton(text="🗑 Очистить корзину", callback_data="clear_cart")]
    ])
    await message.answer(text, parse_mode="HTML", reply_markup=keyboard)

@router.callback_query(F.data == "clear_cart")
async def clear_cart(callback: CallbackQuery):
    user_id = callback.from_user.id
    cursor.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
    conn.commit()
    await callback.message.edit_text("🛒 Корзина очищена.")
    await callback.answer()

@router.callback_query(F.data == "checkout")
async def checkout(callback: CallbackQuery):
    user_id = callback.from_user.id
    cursor.execute('''
        SELECT c.product_id, p.name, p.price, c.quantity 
        FROM cart c 
        JOIN products p ON c.product_id = p.id 
        WHERE c.user_id = ?
    ''', (user_id,))
    items = cursor.fetchall()
    if not items:
        await callback.answer("Корзина пуста", show_alert=True)
        return

    total = sum(price * qty for _, _, price, qty in items)
    order_data = json.dumps([{"product_id": pid, "name": name, "price": price, "quantity": qty} for pid, name, price, qty in items])

    cursor.execute('''
        INSERT INTO orders (user_id, order_data, total_price, status) VALUES (?, ?, ?, ?)
    ''', (user_id, order_data, total, 'waiting_payment'))
    conn.commit()
    order_id = cursor.lastrowid

    cursor.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
    conn.commit()

    sber = get_setting('sber_phone')
    bybit_uid = get_setting('bybit_uid')
    bybit_currencies = get_setting('bybit_currencies')
    text = (
        f"<b>🛒 ЗАКАЗ #{order_id}</b>\n\n"
        f"<b>Сумма к оплате:</b> {format_price(total)} руб.\n\n"
        f"<b>💳 Реквизиты для оплаты:</b>\n"
        f"• СБП (Сбер): {sber}\n"
        f"• Bybit UID: {bybit_uid} ({bybit_currencies})\n\n"
        f"<b>📞 После оплаты нажмите кнопку ниже и пришлите скриншот.</b>"
    )
    keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"order_paid_{order_id}")]
    ])
    await callback.message.answer(text, parse_mode="HTML", reply_markup=keyboard)
    await callback.answer()

    user = callback.from_user
    admin_text = (
        f"🆕 <b>НОВЫЙ ЗАКАЗ #{order_id}</b>\n\n"
        f"👤 {user.full_name} (@{user.username})\n"
        f"💰 Сумма: {format_price(total)} руб.\n\n"
        f"<b>Состав заказа:</b>\n"
    )
    for _, name, price, qty in items:
        admin_text += f"• {name} x{qty} = {format_price(price * qty)} руб.\n"
    admin_text += f"\n<b>Статус:</b> ожидает оплаты"
    for admin_id in ADMIN_IDS:
        await bot.send_message(admin_id, admin_text, parse_mode="HTML")

@router.callback_query(F.data.startswith("order_paid_"))
async def order_paid(callback: CallbackQuery):
    order_id = int(callback.data.split("_")[2])
    user_id = callback.from_user.id
    cursor.execute("SELECT status FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id))
    row = cursor.fetchone()
    if not row:
        await callback.answer("Заказ не найден", show_alert=True)
        return
    status = row[0]
    if status != 'waiting_payment':
        await callback.answer(f"Статус заказа: {status}", show_alert=True)
        return

    for admin_id in ADMIN_IDS:
        await bot.send_message(admin_id,
            f"📢 <b>ПОКУПАТЕЛЬ ПОДТВЕРДИЛ ОПЛАТУ ЗАКАЗА #{order_id}</b>\n\n"
            f"👤 {callback.from_user.full_name} (@{callback.from_user.username})\n"
            f"✅ Нажмите кнопку ниже, чтобы подтвердить выдачу.",
            parse_mode="HTML",
            reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[
                [types.InlineKeyboardButton(text="✅ Подтвердить выдачу", callback_data=f"admin_confirm_{order_id}")],
                [types.InlineKeyboardButton(text="❌ Отменить заказ", callback_data=f"admin_cancel_{order_id}")]
            ])
        )
    await callback.answer("✅ Администратор уведомлён. Ожидайте подтверждения.")

@router.message(F.text == "👑 Админ-панель", F.from_user.id.in_(ADMIN_IDS))
async def admin_panel(message: Message):
    keyboard = types.ReplyKeyboardMarkup(
        keyboard=[
            [types.KeyboardButton(text="📦 Управление товарами")],
            [types.KeyboardButton(text="🔄 Ожидают выдачи"), types.KeyboardButton(text="📈 Все заказы")],
            [types.KeyboardButton(text="⚙️ Настройки магазина")],
            [types.KeyboardButton(text="🔙 Главное меню")]
        ],
        resize_keyboard=True
    )
    await message.answer("<b>👑 Панель администратора</b>", reply_markup=keyboard, parse_mode="HTML")

@router.message(F.text == "📦 Управление товарами", F.from_user.id.in_(ADMIN_IDS))
async def manage_products_menu(message: Message):
    cursor.execute("SELECT id, name, price, is_active FROM products ORDER BY id DESC")
    products = cursor.fetchall()
    if not products:
        await message.answer("📭 Товаров пока нет.")
    else:
        text = "<b>📦 Список товаров:</b>\n\n"
        for pid, name, price, active in products:
            status = "✅" if active else "❌"
            text += f"{status} {pid}. {name} — {format_price(price)} руб.\n"
        await message.answer(text, parse_mode="HTML")

    keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add_product")],
        [types.InlineKeyboardButton(text="✏️ Редактировать товар", callback_data="admin_edit_product")],
        [types.InlineKeyboardButton(text="🗑 Удалить товар", callback_data="admin_delete_product")],
        [types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back")]
    ])
    await message.answer("Выберите действие:", reply_markup=keyboard)

@router.callback_query(F.data == "admin_add_product", F.from_user.id.in_(ADMIN_IDS))
async def add_product_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AddProduct.name)
    await callback.message.answer("Введите название товара:")
    await callback.answer()

@router.message(AddProduct.name)
async def add_product_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await state.set_state(AddProduct.description)
    await message.answer("Введите описание товара:")

@router.message(AddProduct.description)
async def add_product_description(message: Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(AddProduct.price)
    await message.answer("Введите цену в рублях (только число):")

@router.message(AddProduct.price)
async def add_product_price(message: Message, state: FSMContext):
    try:
        price = int(message.text)
        await state.update_data(price=price)
        await state.set_state(AddProduct.photo)
        await message.answer("Отправьте фото товара (или слово 'пропустить')")
    except ValueError:
        await message.answer("❌ Введите целое число.")

@router.message(AddProduct.photo)
async def add_product_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photo_id = None
    if message.photo:
        photo_id = message.photo[-1].file_id
    elif message.text and message.text.lower() == 'пропустить':
        pass
    else:
        await message.answer("❌ Отправьте фото или напишите 'пропустить'")
        return

    cursor.execute('''
        INSERT INTO products (name, description, price, photo_id, is_active)
        VALUES (?, ?, ?, ?, ?)
    ''', (data['name'], data['description'], data['price'], photo_id, 1))
    conn.commit()
    await message.answer(f"✅ Товар «{data['name']}» добавлен!")
    await state.clear()

@router.callback_query(F.data == "admin_edit_product", F.from_user.id.in_(ADMIN_IDS))
async def edit_product_list(callback: CallbackQuery, state: FSMContext):
    cursor.execute("SELECT id, name FROM products")
    products = cursor.fetchall()
    if not products:
        await callback.message.answer("Нет товаров для редактирования.")
        await callback.answer()
        return
    buttons = []
    for pid, name in products:
        buttons.append([types.InlineKeyboardButton(text=name, callback_data=f"edit_prod_{pid}")])
    buttons.append([types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back")])
    await callback.message.answer("Выберите товар для редактирования:", reply_markup=types.InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()

@router.callback_query(F.data.startswith("edit_prod_"), F.from_user.id.in_(ADMIN_IDS))
async def edit_product_choose(callback: CallbackQuery, state: FSMContext):
    prod_id = int(callback.data.split("_")[2])
    await state.update_data(edit_id=prod_id)
    await state.set_state("edit_name")
    cursor.execute("SELECT name FROM products WHERE id = ?", (prod_id,))
    name = cursor.fetchone()[0]
    await callback.message.answer(f"Введите новое название (сейчас: {name}) или 'пропустить':")
    await callback.answer()

@router.message(state="edit_name")
async def edit_product_name(message: Message, state: FSMContext):
    data = await state.get_data()
    prod_id = data['edit_id']
    if message.text.lower() != 'пропустить':
        cursor.execute("UPDATE products SET name = ? WHERE id = ?", (message.text, prod_id))
        conn.commit()
    await state.set_state("edit_desc")
    cursor.execute("SELECT description FROM products WHERE id = ?", (prod_id,))
    desc = cursor.fetchone()[0]
    await message.answer(f"Введите новое описание (сейчас: {desc}) или 'пропустить':")

@router.message(state="edit_desc")
async def edit_product_desc(message: Message, state: FSMContext):
    data = await state.get_data()
    prod_id = data['edit_id']
    if message.text.lower() != 'пропустить':
        cursor.execute("UPDATE products SET description = ? WHERE id = ?", (message.text, prod_id))
        conn.commit()
    await state.set_state("edit_price")
    cursor.execute("SELECT price FROM products WHERE id = ?", (prod_id,))
    price = cursor.fetchone()[0]
    await message.answer(f"Введите новую цену (сейчас: {price}) или 'пропустить':")

@router.message(state="edit_price")
async def edit_product_price(message: Message, state: FSMContext):
    data = await state.get_data()
    prod_id = data['edit_id']
    if message.text.lower() != 'пропустить':
        try:
            price = int(message.text)
            cursor.execute("UPDATE products SET price = ? WHERE id = ?", (price, prod_id))
            conn.commit()
        except ValueError:
            await message.answer("❌ Введите число или 'пропустить'")
            return
    await state.set_state("edit_photo")
    await message.answer("Отправьте новое фото (или 'пропустить'):")

@router.message(state="edit_photo")
async def edit_product_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    prod_id = data['edit_id']
    if message.photo:
        photo_id = message.photo[-1].file_id
        cursor.execute("UPDATE products SET photo_id = ? WHERE id = ?", (photo_id, prod_id))
        conn.commit()
    elif message.text and message.text.lower() != 'пропустить':
        await message.answer("❌ Отправьте фото или 'пропустить'")
        return
    await state.clear()
    await message.answer(f"✅ Товар #{prod_id} обновлён!")

@router.callback_query(F.data == "admin_delete_product", F.from_user.id.in_(ADMIN_IDS))
async def delete_product_list(callback: CallbackQuery):
    cursor.execute("SELECT id, name FROM products")
    products = cursor.fetchall()
    if not products:
        await callback.message.answer("Нет товаров для удаления.")
        await callback.answer()
        return
    buttons = []
    for pid, name in products:
        buttons.append([types.InlineKeyboardButton(text=name, callback_data=f"del_prod_{pid}")])
    buttons.append([types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back")])
    await callback.message.answer("Выберите товар для удаления:", reply_markup=types.InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()

@router.callback_query(F.data.startswith("del_prod_"), F.from_user.id.in_(ADMIN_IDS))
async def delete_product_confirm(callback: CallbackQuery):
    prod_id = int(callback.data.split("_")[2])
    cursor.execute("DELETE FROM products WHERE id = ?", (prod_id,))
    conn.commit()
    await callback.message.answer(f"✅ Товар #{prod_id} удалён.")
    await callback.answer()

@router.message(F.text == "🔄 Ожидают выдачи", F.from_user.id.in_(ADMIN_IDS))
async def pending_orders(message: Message):
    cursor.execute('''
        SELECT o.id, u.full_name, u.username, o.total_price, o.created_at
        FROM orders o
        JOIN users u ON o.user_id = u.user_id
        WHERE o.status = 'waiting_payment'
        ORDER BY o.created_at DESC
    ''')
    orders = cursor.fetchall()
    if not orders:
        await message.answer("✅ Нет заказов, ожидающих оплаты.")
        return
    text = "<b>🔄 Ожидают оплаты:</b>\n\n"
    for oid, name, username, total, created in orders:
        text += f"🆔 #{oid} | {name} (@{username or '—'}) | {format_price(total)} руб. | {created}\n"
    await message.answer(text, parse_mode="HTML")

@router.message(F.text == "📈 Все заказы", F.from_user.id.in_(ADMIN_IDS))
async def all_orders(message: Message):
    cursor.execute('''
        SELECT o.id, u.full_name, u.username, o.total_price, o.status, o.created_at
        FROM orders o
        JOIN users u ON o.user_id = u.user_id
        ORDER BY o.created_at DESC
        LIMIT 20
    ''')
    orders = cursor.fetchall()
    if not orders:
        await message.answer("Нет заказов.")
        return
    text = "<b>📈 Последние 20 заказов:</b>\n\n"
    for oid, name, username, total, status, created in orders:
        status_icon = "✅" if status == 'completed' else "⏳" if status == 'waiting_payment' else "❌"
        text += f"{status_icon} #{oid} | {name} (@{username or '—'}) | {format_price(total)} руб. | {status}\n"
    await message.answer(text, parse_mode="HTML")

@router.message(F.text == "⚙️ Настройки магазина", F.from_user.id.in_(ADMIN_IDS))
async def settings_menu(message: Message):
    cursor.execute("SELECT key, value FROM settings")
    settings = cursor.fetchall()
    text = "<b>⚙️ Текущие настройки:</b>\n\n"
    for k, v in settings:
        text += f"• {k}: {v}\n"
    await message.answer(text, parse_mode="HTML")
    keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="✏️ Изменить СБП номер", callback_data="edit_setting_sber_phone")],
        [types.InlineKeyboardButton(text="✏️ Изменить Bybit UID", callback_data="edit_setting_bybit_uid")],
        [types.InlineKeyboardButton(text="✏️ Изменить валюты Bybit", callback_data="edit_setting_bybit_currencies")],
        [types.InlineKeyboardButton(text="✏️ Изменить название магазина", callback_data="edit_setting_shop_name")],
        [types.InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back")]
    ])
    await message.answer("Выберите параметр для изменения:", reply_markup=keyboard)

@router.callback_query(F.data.startswith("edit_setting_"), F.from_user.id.in_(ADMIN_IDS))
async def edit_setting(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split("_")[2]
    await state.update_data(setting_key=key)
    await state.set_state("edit_setting_value")
    await callback.message.answer(f"Введите новое значение для {key}:")
    await callback.answer()

@router.message(state="edit_setting_value")
async def save_setting(message: Message, state: FSMContext):
    data = await state.get_data()
    key = data['setting_key']
    value = message.text
    cursor.execute("UPDATE settings SET value = ? WHERE key = ?", (value, key))
    conn.commit()
    await message.answer(f"✅ {key} обновлён на: {value}")
    await state.clear()

@router.callback_query(F.data == "admin_back", F.from_user.id.in_(ADMIN_IDS))
async def admin_back(callback: CallbackQuery):
    await admin_panel(callback.message)
    await callback.answer()

@router.message(F.text == "🔙 Главное меню", F.from_user.id.in_(ADMIN_IDS))
async def back_to_main_from_admin(message: Message):
    await message.answer("Главное меню", reply_markup=get_main_keyboard(message.from_user.id))

@router.callback_query(F.data.startswith("admin_confirm_"), F.from_user.id.in_(ADMIN_IDS))
async def admin_confirm_order(callback: CallbackQuery):
    order_id = int(callback.data.split("_")[2])
    cursor.execute("SELECT user_id, total_price, order_data FROM orders WHERE id = ? AND status = 'waiting_payment'", (order_id,))
    row = cursor.fetchone()
    if not row:
        await callback.answer("Заказ не найден или уже обработан", show_alert=True)
        return
    user_id, total, order_data = row
    cursor.execute("UPDATE orders SET status = 'completed', admin_id = ?, completed_at = CURRENT_TIMESTAMP WHERE id = ?",
                   (callback.from_user.id, order_id))
    conn.commit()
    try:
        await bot.send_message(user_id,
            f"<b>🎉 ЗАКАЗ #{order_id} ПОДТВЕРЖДЁН!</b>\n\n"
            f"✅ Ваш товар выдан.\nСпасибо за покупку в {get_setting('shop_name')}!",
            parse_mode="HTML")
    except Exception as e:
        logger.error(f"Не удалось уведомить покупателя {user_id}: {e}")
    await callback.message.edit_text(f"✅ Заказ #{order_id} подтверждён и завершён.")
    await callback.answer()

@router.callback_query(F.data.startswith("admin_cancel_"), F.from_user.id.in_(ADMIN_IDS))
async def admin_cancel_order(callback: CallbackQuery):
    order_id = int(callback.data.split("_")[2])
    cursor.execute("SELECT user_id FROM orders WHERE id = ? AND status = 'waiting_payment'", (order_id,))
    row = cursor.fetchone()
    if not row:
        await callback.answer("Заказ не найден или уже обработан", show_alert=True)
        return
    user_id = row[0]
    cursor.execute("UPDATE orders SET status = 'cancelled', admin_id = ? WHERE id = ?",
                   (callback.from_user.id, order_id))
    conn.commit()
    try:
        await bot.send_message(user_id, f"❌ Заказ #{order_id} отменён администратором.")
    except:
        pass
    await callback.message.edit_text(f"❌ Заказ #{order_id} отменён.")
    await callback.answer()

@router.message(F.text == "📋 Мои заказы")
async def user_orders(message: Message):
    user_id = message.from_user.id
    cursor.execute('''
        SELECT id, total_price, status, created_at
        FROM orders
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT 10
    ''', (user_id,))
    orders = cursor.fetchall()
    if not orders:
        await message.answer("📭 У вас пока нет заказов.")
        return
    text = "<b>📋 Ваши заказы:</b>\n\n"
    for oid, total, status, created in orders:
        status_text = "✅ Завершён" if status == 'completed' else "⏳ Ожидает оплаты" if status == 'waiting_payment' else "❌ Отменён"
        text += f"🆔 #{oid} | {format_price(total)} руб. | {status_text} | {created}\n"
    await message.answer(text, parse_mode="HTML")

@router.message(Command("reset"))
async def reset_bot(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ У вас нет прав для этой команды.")
        return

    keyboard = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="✅ Да, сбросить всё", callback_data="confirm_reset")],
        [types.InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_reset")]
    ])
    await message.answer(
        "<b>⚠️ ВНИМАНИЕ!</b>\n\n"
        "Вы собираетесь полностью сбросить бота:\n"
        "• Все товары будут удалены\n"
        "• Все заказы будут удалены\n"
        "• Корзины пользователей будут очищены\n"
        "• Настройки магазина будут сброшены к значениям по умолчанию\n\n"
        "Это действие НЕОБРАТИМО.\n"
        "Вы уверены?",
        parse_mode="HTML",
        reply_markup=keyboard
    )

@router.callback_query(F.data == "confirm_reset")
async def confirm_reset(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Нет прав", show_alert=True)
        return

    try:
        cursor.execute("DELETE FROM products")
        cursor.execute("DELETE FROM orders")
        cursor.execute("DELETE FROM cart")
        cursor.execute("DELETE FROM users")
        cursor.execute("UPDATE settings SET value = ? WHERE key = ?", ('+7 918 014-39-38', 'sber_phone'))
        cursor.execute("UPDATE settings SET value = ? WHERE key = ?", ('551387077', 'bybit_uid'))
        cursor.execute("UPDATE settings SET value = ? WHERE key = ?", ('USDT / TON', 'bybit_currencies'))
        cursor.execute("UPDATE settings SET value = ? WHERE key = ?", ('RezulShop', 'shop_name'))
        conn.commit()
        await callback.message.edit_text("✅ Бот полностью сброшен. Все данные удалены, настройки восстановлены.")
        await callback.answer()
    except Exception as e:
        logger.error(f"Ошибка при сбросе: {e}")
        await callback.message.edit_text("❌ Произошла ошибка при сбросе.")
        await callback.answer()

@router.callback_query(F.data == "cancel_reset")
async def cancel_reset(callback: CallbackQuery):
    await callback.message.edit_text("❌ Сброс отменён.")
    await callback.answer()

async def main():
    print("🤖 Бот RezulShop запущен!")
    print(f"👑 Администраторы: {ADMIN_IDS}")
    await dp.start_polling(bot)

if __name__ == '__main__':
    asyncio.run(main())