import requests, time, json, sqlite3, random, re
from datetime import datetime, time as dt_time

BOT_TOKEN = "8863096714:AAFI5K4dgd3U-GVaP37BKh_p5IiyoLqlIbg"
ADMIN_IDS = [8978403689, 8413061759]
CRYPTO_PAY_TOKEN = "601794:AAl10saZcWDdRndMLUsV1CFKgzfynNkacLU"
USDT_RUB_RATE = 72
CHANNEL_ID = -1003810268438

last_update_id = 0
bot_status = "work"

conn = sqlite3.connect("bot.db", check_same_thread=False)
c = conn.cursor()

# ===== ПЕРЕСОЗДАЁМ ТАБЛИЦУ orders (со всеми нужными колонками) =====
c.execute("DROP TABLE IF EXISTS orders")
c.execute("""CREATE TABLE orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT UNIQUE,
    user_id INTEGER,
    phones TEXT,
    price REAL,
    amount REAL,
    quantity INTEGER,
    status TEXT DEFAULT 'waiting',
    admin_id INTEGER,
    created_at TEXT,
    completed_at TEXT
)""")

# Остальные таблицы
c.execute("CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, balance REAL DEFAULT 0, reg_date TEXT)")
c.execute("CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT, price REAL, country TEXT, status TEXT DEFAULT 'available')")
c.execute("CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, account_id INTEGER, price REAL, date TEXT)")
c.execute("CREATE TABLE IF NOT EXISTS deposits(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount REAL, date TEXT)")
c.execute("CREATE TABLE IF NOT EXISTS payment_methods(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, card TEXT, phone TEXT, holder TEXT, bank TEXT)")
c.execute("CREATE TABLE IF NOT EXISTS country_prices(country_code TEXT PRIMARY KEY, country_name TEXT, price REAL)")
c.execute("CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, rating INTEGER, date TEXT, order_id TEXT)")
c.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")

# Добавляем колонку order_id в reviews, если её нет
try:
    c.execute("ALTER TABLE reviews ADD COLUMN order_id TEXT")
except:
    pass

# Добавляем country в accounts, если нет
try:
    c.execute("ALTER TABLE accounts ADD COLUMN country TEXT")
except:
    pass

# Добавляем reg_date в users, если нет
try:
    c.execute("ALTER TABLE users ADD COLUMN reg_date TEXT")
except:
    pass

for a in ADMIN_IDS:
    c.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (a,))
conn.commit()

# ========== ВСПОМОГАТЕЛЬНЫЕ ==========

def normalize_phone_ru(phone):
    phone = phone.strip()
    phone = re.sub(r'[ \-()]', '', phone)
    if not phone:
        return None
    if phone.startswith('8'):
        phone = '+7' + phone[1:]
    elif phone.startswith('7') and not phone.startswith('+7'):
        phone = '+7' + phone
    elif not phone.startswith('+'):
        phone = '+' + phone
    if phone.startswith('+7') and len(phone) >= 11:
        return phone
    return None

def get_country_by_phone(phone):
    return ('RU', '🇷🇺 Россия')

def get_country_price(country_code):
    c.execute("SELECT price FROM country_prices WHERE country_code=?", (country_code,))
    row = c.fetchone()
    return row[0] if row else 1.0

def set_country_price(country_code, new_price):
    c.execute("UPDATE country_prices SET price=? WHERE country_code=?", (new_price, country_code))
    if c.rowcount == 0:
        c.execute("INSERT INTO country_prices(country_code, country_name, price) VALUES (?, ?, ?)", (country_code, 'Россия', new_price))
    c.execute("UPDATE accounts SET price=? WHERE country=? AND status='available'", (new_price, country_code))
    conn.commit()
    return c.rowcount

def get_work_hours():
    c.execute("SELECT value FROM settings WHERE key='work_hours'")
    row = c.fetchone()
    return row[0] if row else None

def set_work_hours(hours):
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('work_hours', ?)", (hours,))
    conn.commit()

def is_online():
    hours = get_work_hours()
    if not hours:
        return None
    try:
        parts = hours.split('-')
        start_str = parts[0].strip()
        end_str = parts[1].strip()
        start = datetime.strptime(start_str, '%H:%M').time()
        end = datetime.strptime(end_str, '%H:%M').time()
        now = datetime.now().time()
        if start <= end:
            return start <= now <= end
        else:
            return now >= start or now <= end
    except:
        return None

def generate_order_id():
    chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    return ''.join(random.choice(chars) for _ in range(12))

def send(chat_id, text, kb=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    p = {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}
    if kb:
        p["reply_markup"] = json.dumps(kb)
    try:
        requests.post(url, json=p, timeout=30)
    except:
        time.sleep(2)
        try:
            requests.post(url, json=p, timeout=30)
        except:
            pass

def edit(chat_id, msg_id, text, kb=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/editMessageText"
    p = {"chat_id": chat_id, "message_id": msg_id, "text": text, "parse_mode": "Markdown"}
    if kb:
        p["reply_markup"] = json.dumps(kb)
    try:
        requests.post(url, json=p, timeout=30)
    except:
        time.sleep(2)
        try:
            requests.post(url, json=p, timeout=30)
        except:
            pass

def answer(cb_id, text=None, alert=False):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/answerCallbackQuery"
    p = {"callback_query_id": cb_id}
    if text:
        p["text"] = text
        p["show_alert"] = alert
    try:
        requests.post(url, json=p, timeout=30)
    except:
        pass

def get_updates(offset=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"
    p = {"timeout": 30}
    if offset:
        p["offset"] = offset
    try:
        r = requests.get(url, params=p, timeout=30)
        return r.json().get("result", [])
    except:
        return []

def create_invoice(amount):
    try:
        url = "https://pay.crypt.bot/api/createInvoice"
        headers = {"Crypto-Pay-API-Token": CRYPTO_PAY_TOKEN}
        payload = {"asset": "USDT", "amount": str(amount), "description": f"Пополнение на {amount} USDT"}
        r = requests.post(url, headers=headers, json=payload, timeout=30)
        if r.status_code == 200:
            data = r.json()
            if data.get("ok"):
                return {"order_id": data["result"]["invoice_id"], "pay_url": data["result"]["pay_url"], "amount": amount}
        return None
    except:
        return None

def check_payment(order_id):
    try:
        url = "https://pay.crypt.bot/api/getInvoices"
        headers = {"Crypto-Pay-API-Token": CRYPTO_PAY_TOKEN}
        payload = {"invoice_ids": order_id}
        r = requests.get(url, params=payload, headers=headers, timeout=30)
        if r.status_code == 200:
            data = r.json()
            if data.get("ok") and data["result"]["items"]:
                return data["result"]["items"][0].get("status")
        return None
    except:
        return None

def get_balance(user_id):
    c.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    r = c.fetchone()
    return r[0] if r else 0.0

def add_balance(user_id, amount):
    c.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))
    conn.commit()
    c.execute("INSERT INTO deposits(user_id, amount, date) VALUES (?, ?, ?)", (user_id, amount, datetime.now().isoformat()))
    conn.commit()

def reset_balance(user_id):
    c.execute("UPDATE users SET balance = 0 WHERE user_id=?", (user_id,))
    conn.commit()

def delete_account(acc_id):
    c.execute("DELETE FROM accounts WHERE id=?", (acc_id,))
    conn.commit()

def delete_accounts_by_ids(ids):
    ph = ",".join("?" for _ in ids)
    c.execute(f"DELETE FROM accounts WHERE id IN ({ph})", ids)
    conn.commit()
    return c.rowcount

def delete_all_accounts():
    c.execute("DELETE FROM accounts")
    conn.commit()
    return c.rowcount

def delete_all_sold():
    c.execute("DELETE FROM accounts WHERE status='sold'")
    conn.commit()
    return c.rowcount

def get_count_by_country(country_code=None):
    if country_code:
        c.execute("SELECT COUNT(*) FROM accounts WHERE status='available' AND country=?", (country_code,))
        return c.fetchone()[0]
    else:
        c.execute("SELECT country, COUNT(*) FROM accounts WHERE status='available' GROUP BY country ORDER BY COUNT(*) DESC")
        return c.fetchall()

def get_count():
    c.execute("SELECT COUNT(*) FROM accounts WHERE status='available'")
    return c.fetchone()[0]

def is_admin(user_id):
    return user_id in ADMIN_IDS

def register(user_id):
    c.execute("SELECT user_id FROM users WHERE user_id=?", (user_id,))
    if not c.fetchone():
        now = datetime.now().isoformat()
        c.execute("INSERT INTO users(user_id, balance, reg_date) VALUES (?, ?, ?)", (user_id, 0.0, now))
        conn.commit()
    else:
        c.execute("UPDATE users SET reg_date = COALESCE(reg_date, ?) WHERE user_id=?", (datetime.now().isoformat(), user_id))
        conn.commit()

def hide_phone(phone):
    if not phone:
        return "—"
    phone = phone.strip()
    if len(phone) >= 6:
        return phone[:2] + "х" * (len(phone)-4) + phone[-2:]
    return phone

def get_payment_methods():
    c.execute("SELECT id, name, card, phone, holder, bank FROM payment_methods")
    return c.fetchall()

def get_payment_method(method_id):
    c.execute("SELECT id, name, card, phone, holder, bank FROM payment_methods WHERE id=?", (method_id,))
    return c.fetchone()

def delete_payment_method(method_id):
    c.execute("DELETE FROM payment_methods WHERE id=?", (method_id,))
    conn.commit()

# ========== КЛАВИАТУРЫ ==========

def main_menu(user_id):
    count = get_count()
    bal = get_balance(user_id)
    c.execute("SELECT COUNT(*) FROM purchases WHERE user_id=?", (user_id,))
    count_row = c.fetchone()
    sold = count_row[0] if count_row[0] else 0
    c.execute("SELECT SUM(price) FROM purchases WHERE user_id=?", (user_id,))
    sum_row = c.fetchone()
    spent = sum_row[0] if sum_row[0] else 0.0
    kb = {
        "inline_keyboard": [
            [{"text": "🛒 КУПИТЬ АККАУНТ", "callback_data": "catalog"}],
            [{"text": "📋 ИСТОРИЯ", "callback_data": "history_menu"}, {"text": "💰 БАЛАНС", "callback_data": "balance"}],
            [{"text": "💳 ДЕПОЗИТ", "callback_data": "deposit"}, {"text": "🆘 ПОДДЕРЖКА", "callback_data": "support"}],
            [{"text": "❓ FAQ", "callback_data": "faq"}, {"text": "📜 ПРАВИЛА", "callback_data": "rules"}],
            [{"text": "👤 ПРОФИЛЬ", "callback_data": "profile"}, {"text": "⭐ ОТЗЫВЫ", "callback_data": "reviews"}]
        ]
    }
    if is_admin(user_id):
        kb["inline_keyboard"].append([{"text": "⚙️ АДМИН", "callback_data": "admin"}])
    return kb

def only_back_keyboard():
    return {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": "back"}]]}

def back_to_admin_keyboard():
    return {"inline_keyboard": [[{"text": "🔙 НАЗАД В АДМИНКУ", "callback_data": "admin"}]]}

def admin_panel():
    return {
        "inline_keyboard": [
            [{"text": "📊 СТАТИСТИКА", "callback_data": "admin_stats"}],
            [{"text": "➕ ДОБАВИТЬ ТОВАР", "callback_data": "admin_add"}],
            [{"text": "📋 СПИСОК", "callback_data": "admin_list"}],
            [{"text": "💰 ИЗМЕНИТЬ ЦЕНУ", "callback_data": "admin_price"}],
            [{"text": "🔄 ОБНУЛИТЬ БАЛАНС", "callback_data": "admin_reset"}],
            [{"text": "💳 ДОБАВИТЬ СПОСОБ ОПЛАТЫ", "callback_data": "admin_payment"}],
            [{"text": "📋 КОМАНДЫ", "callback_data": "admin_commands"}],
            [{"text": "🔙 НАЗАД", "callback_data": "back"}]
        ]
    }

def deposit_keyboard():
    kb = {"inline_keyboard": [[{"text": "💎 USDT (Crypto Pay)", "callback_data": "deposit_usdt"}]]}
    methods = get_payment_methods()
    row = []
    for m in methods:
        row.append({"text": f"🏦 СБП ({m[5]})", "callback_data": f"deposit_sbp_{m[0]}"})
        if len(row) == 2:
            kb["inline_keyboard"].append(row)
            row = []
    if row:
        kb["inline_keyboard"].append(row)
    kb["inline_keyboard"].append([{"text": "🔙 НАЗАД", "callback_data": "back"}])
    return kb

def deposit_keyboard_usdt():
    return {
        "inline_keyboard": [
            [{"text": "1 USDT", "callback_data": "pay_1"}, {"text": "5 USDT", "callback_data": "pay_5"}, {"text": "10 USDT", "callback_data": "pay_10"}],
            [{"text": "✏️ СВОЯ СУММА", "callback_data": "custom_pay"}],
            [{"text": "🔙 НАЗАД", "callback_data": "deposit"}]
        ]
    }

def history_submenu():
    return {
        "inline_keyboard": [
            [{"text": "💳 ИСТОРИЯ ПОПОЛНЕНИЙ", "callback_data": "history_deposit"}],
            [{"text": "🛒 ИСТОРИЯ ПОКУПОК", "callback_data": "history_buy"}],
            [{"text": "🔙 НАЗАД", "callback_data": "back"}]
        ]
    }

def payment_type_keyboard():
    return {
        "inline_keyboard": [
            [{"text": "🏦 СБП", "callback_data": "payment_sbp"}],
            [{"text": "🔙 НАЗАД", "callback_data": "admin"}]
        ]
    }

def bank_keyboard():
    return {
        "inline_keyboard": [
            [{"text": "🏦 СБЕРБАНК", "callback_data": "bank_sber"}],
            [{"text": "🏦 Т-БАНК", "callback_data": "bank_tbank"}],
            [{"text": "🏦 ОЗОН БАНК", "callback_data": "bank_ozon"}],
            [{"text": "🏦 ЯНДЕКС БАНК", "callback_data": "bank_yandex"}],
            [{"text": "🔙 НАЗАД", "callback_data": "admin"}]
        ]
    }

def country_selection_keyboard():
    rows = get_count_by_country()
    kb = {"inline_keyboard": []}
    if not rows:
        kb["inline_keyboard"].append([{"text": "❌ Нет доступных стран", "callback_data": "back"}])
    else:
        for country_code, count in rows:
            name = "🇷🇺 Россия"
            kb["inline_keyboard"].append([{"text": f"{name} [{count}]", "callback_data": f"country_{country_code}"}])
    kb["inline_keyboard"].append([{"text": "🔙 НАЗАД", "callback_data": "back"}])
    return kb

def country_price_selection_keyboard():
    rows = get_count_by_country()
    kb = {"inline_keyboard": []}
    if not rows:
        kb["inline_keyboard"].append([{"text": "❌ Нет аккаунтов", "callback_data": "admin"}])
    else:
        for country_code, count in rows:
            name = "🇷🇺 Россия"
            current_price = get_country_price(country_code)
            kb["inline_keyboard"].append([{"text": f"{name} (текущая: {current_price} USDT)", "callback_data": f"chprice_{country_code}"}])
    kb["inline_keyboard"].append([{"text": "🔙 НАЗАД", "callback_data": "admin"}])
    return kb

admin_state = {}

# ========== КОПИРОВАНИЕ ==========
def handle_copy(chat_id, msg_id, data):
    if data.startswith("copy_phone_"):
        phone = data.replace("copy_phone_", "")
        answer(None, "✅ Номер скопирован!", False)
        send(chat_id, f"📋 *Номер:* `{phone}`", only_back_keyboard())
    elif data.startswith("copy_id_"):
        uid = data.replace("copy_id_", "")
        answer(None, "✅ ID скопирован!", False)
        send(chat_id, f"📋 *ID:* `{uid}`", only_back_keyboard())
    else:
        answer(None, "❌ Ошибка копирования", True)

# ========== ОСНОВНЫЕ ФУНКЦИИ ==========

def handle_start(chat_id):
    register(chat_id)
    if bot_status != "work" and not is_admin(chat_id):
        send(chat_id, "🔧 Технические работы.", only_back_keyboard())
        return
    bal = get_balance(chat_id)
    c.execute("SELECT COUNT(*) FROM purchases WHERE user_id=?", (chat_id,))
    count_row = c.fetchone()
    sold = count_row[0] if count_row[0] else 0
    c.execute("SELECT SUM(price) FROM purchases WHERE user_id=?", (chat_id,))
    sum_row = c.fetchone()
    spent = sum_row[0] if sum_row[0] else 0.0
    c.execute("SELECT reg_date FROM users WHERE user_id=?", (chat_id,))
    reg_row = c.fetchone()
    reg_date = reg_row[0][:10] if reg_row and reg_row[0] else "—"
    if is_admin(chat_id):
        status = "👑 Администратор"
    else:
        status = "👤 Пользователь"
    text = f"""🛒 *МАРКЕТПЛЕЙС АККАУНТОВ*

🆔 *Ваш ID:* `{chat_id}`
📅 *Дата регистрации:* {reg_date}
📊 *Статус:* {status}

Привет!

📊 *Статистика:*
💰 Баланс: ${bal:.2f}
📦 Куплено: {sold}
💵 Потрачено: ${spent:.2f}

👇 *Выберите действие в меню ниже:*"""
    send(chat_id, text, main_menu(chat_id))

def handle_catalog(chat_id, msg_id):
    if bot_status != "work" and not is_admin(chat_id):
        edit(chat_id, msg_id, "🔧 Технические работы.", only_back_keyboard())
        return
    edit(chat_id, msg_id, "🌍 *ВЫБЕРИТЕ СТРАНУ*\n\n_Доступные аккаунты:_", country_selection_keyboard())

def handle_country_select(chat_id, msg_id, country_code):
    if bot_status != "work" and not is_admin(chat_id):
        edit(chat_id, msg_id, "🔧 Технические работы.", only_back_keyboard())
        return
    count = get_count_by_country(country_code)
    if count == 0:
        edit(chat_id, msg_id, "❌ *Нет доступных аккаунтов в этой стране*", country_selection_keyboard())
        return
    price = get_country_price(country_code)
    c.execute("SELECT phone FROM accounts WHERE status='available' AND country=? ORDER BY RANDOM() LIMIT 5", (country_code,))
    phones = c.fetchall()
    phone_examples = ""
    for p in phones:
        phone_examples += f"{hide_phone(p[0])}\n"
    text = f"""🇷🇺 Россия

📦 *Доступно: {count} аккаунтов*
💰 *Цена за 1 аккаунт:* {price} USDT

{phone_examples}

_Введите количество аккаунтов, которое хотите купить (от 1 до {count})_
_Для отмены введите /cancel_
"""
    kb = {"inline_keyboard": [[{"text": "❌ ОТМЕНА", "callback_data": "back"}]]}
    edit(chat_id, msg_id, text, kb)
    admin_state[chat_id] = ("waiting_buy_quantity", country_code)

def process_buy_quantity(chat_id, text, country_code):
    if text == "/cancel":
        send(chat_id, "❌ *Отменено*", main_menu(chat_id))
        if chat_id in admin_state:
            del admin_state[chat_id]
        return
    text = text.strip()
    try:
        quantity = int(text)
        count = get_count_by_country(country_code)
        if quantity < 1 or quantity > count:
            send(chat_id, f"❌ *Ошибка*\n\n_Введите число от 1 до {count}._", only_back_keyboard())
            if chat_id in admin_state:
                del admin_state[chat_id]
            return
        price = get_country_price(country_code)
        total = quantity * price
        bal = get_balance(chat_id)
        confirm_text = f"""📱 *Подтвердите покупку*

Страна: {get_country_by_phone('+' + country_code)[1]}
Кол-во: {quantity}
Цена за 1: {price} USDT
Итого: {total} USDT
💳 Ваш баланс: {bal} USDT

_Подтвердите оплату, чтобы получить аккаунты._
"""
        kb = {"inline_keyboard": [
            [{"text": "✅ ПОДТВЕРДИТЬ ОПЛАТУ", "callback_data": f"confirm_buy_{country_code}_{quantity}"}],
            [{"text": "❌ ОТМЕНА", "callback_data": "back"}]
        ]}
        send(chat_id, confirm_text, kb)
        if chat_id in admin_state:
            del admin_state[chat_id]
    except ValueError:
        send(chat_id, "❌ *Ошибка*\n\n_Введите целое число._", only_back_keyboard())
        if chat_id in admin_state:
            del admin_state[chat_id]

def handle_confirm_buy(chat_id, msg_id, cb_id, data):
    parts = data.split("_")
    country_code = parts[2]
    quantity = int(parts[3])
    price = get_country_price(country_code)
    total = quantity * price
    bal = get_balance(chat_id)
    if bal < total:
        answer(cb_id, f"❌ Недостаточно средств! Нужно {total} USDT", True)
        edit(chat_id, msg_id, "❌ *Недостаточно средств*", main_menu(chat_id))
        return
    c.execute("SELECT COUNT(*) FROM accounts WHERE status='available' AND country=?", (country_code,))
    available = c.fetchone()[0]
    if available < quantity:
        answer(cb_id, "❌ Недостаточно аккаунтов в наличии", True)
        edit(chat_id, msg_id, "❌ *Недостаточно аккаунтов*", main_menu(chat_id))
        return
    c.execute("SELECT id, phone FROM accounts WHERE status='available' AND country=? ORDER BY RANDOM() LIMIT ?", (country_code, quantity))
    rows = c.fetchall()
    if len(rows) < quantity:
        answer(cb_id, "❌ Ошибка при выборе аккаунтов", True)
        edit(chat_id, msg_id, "❌ *Ошибка*", main_menu(chat_id))
        return
    ids = [str(r[0]) for r in rows]
    phones = [r[1] for r in rows]
    ids_str = ",".join(ids)
    c.execute(f"UPDATE accounts SET status='sold' WHERE id IN ({ids_str})")
    c.execute("UPDATE users SET balance = balance - ? WHERE user_id=?", (total, chat_id))
    order_id = generate_order_id()
    created_at = datetime.now().isoformat()
    phones_joined = '|'.join(phones)
    c.execute("INSERT INTO orders (order_id, user_id, phones, price, amount, quantity, status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'waiting', ?)",
              (order_id, chat_id, phones_joined, total, total, quantity, created_at))
    conn.commit()
    # Записываем покупки в таблицу purchases (для истории)
    for acc_id in ids:
        c.execute("INSERT INTO purchases(user_id, account_id, price, date) VALUES (?, ?, ?, ?)",
                  (chat_id, int(acc_id), price, created_at))
    conn.commit()
    answer(cb_id, "✅ Оплата подтверждена!", False)
    phones_list = "\n".join([f"{i+1}. `{p}`" for i, p in enumerate(phones)])
    text_msg = f"""✅ *Заказ оформлен!*

🆔 ID заказа: `{order_id}`
💰 Списано: {total} USDT

📞 *Номера:*
{phones_list}

_Ожидайте выдачи товара администратором._

[📦 СТАТУС ЗАКАЗА]
"""
    kb = {"inline_keyboard": [
        [{"text": "📋 Копировать номер", "callback_data": f"copy_phone_{phones[0]}"}],
        [{"text": "📦 СТАТУС ЗАКАЗА", "callback_data": f"order_status_{order_id}"}]
    ]}
    send(chat_id, text_msg, kb)
    edit(chat_id, msg_id, "✅ *Заказ оформлен*", main_menu(chat_id))
    for admin_id in ADMIN_IDS:
        try:
            phones_full = "\n".join([f"{i+1}. `{p}`" for i, p in enumerate(phones)])
            admin_text = f"""🛒 *НОВАЯ ПОКУПКА!*

🆔 Заказ: `{order_id}`
👤 Пользователь: `{chat_id}`
💰 Сумма: {total} USDT
📦 Кол-во: {quantity} аккаунтов
📞 Номера: 
{phones_full}
📅 Время: {datetime.now().strftime('%d.%m.%Y %H:%M')}

[📦 ВЗЯТЬ ЗАКАЗ]
"""
            admin_kb = {"inline_keyboard": [[{"text": "📦 ВЗЯТЬ ЗАКАЗ", "callback_data": f"take_order_{order_id}"}]]}
            send(admin_id, admin_text, admin_kb)
        except:
            pass

def handle_take_order(chat_id, msg_id, cb_id, order_id):
    c.execute("SELECT status, user_id FROM orders WHERE order_id=?", (order_id,))
    row = c.fetchone()
    if not row:
        answer(cb_id, "❌ Заказ не найден", True)
        return
    status, user_id = row
    if status != 'waiting':
        answer(cb_id, "❌ Заказ уже обработан", True)
        return
    c.execute("UPDATE orders SET status='processing', admin_id=? WHERE order_id=?", (chat_id, order_id))
    conn.commit()
    answer(cb_id, "✅ Заказ взят!", False)
    user_text = f"""👤 *Администратор взял ваш заказ!*

🆔 Заказ: `{order_id}`
👨‍💼 Админ: `{chat_id}`

_Ожидайте, скоро вам выдадут данные для входа._
"""
    send(user_id, user_text)
    admin_chat_text = f"""💬 *Чат с покупателем*

👤 Покупатель: `{user_id}`
🆔 Заказ: `{order_id}`

_Напишите сообщение для покупателя._

[✅ ЗАВЕРШИТЬ ЧАТ]
"""
    admin_kb = {"inline_keyboard": [[{"text": "✅ ЗАВЕРШИТЬ ЧАТ", "callback_data": f"finish_chat_{order_id}"}]]}
    send(chat_id, admin_chat_text, admin_kb)
    admin_state[chat_id] = ("chat_with_user", order_id, user_id)

def handle_chat_message(chat_id, text, order_id, user_id):
    # Отправляем покупателю (без дублирования)
    kb = {"inline_keyboard": [[{"text": "💬 ОТВЕТИТЬ", "callback_data": f"reply_to_admin_{order_id}"}]]}
    send(user_id, f"📩 *Сообщение от администратора:*\n\n{text}", kb)
    # Подтверждение админу (но не дублируем сообщение)
    send(chat_id, "✅ *Ответ успешно отправлен покупателю.*")
    # Сохраняем состояние для админа, чтобы он мог продолжать писать
    admin_state[chat_id] = ("chat_with_user", order_id, user_id)

def handle_reply_to_admin(chat_id, msg_id, cb_id, order_id):
    answer(cb_id, "✏️ Напишите ваше сообщение для администратора.", False)
    admin_state[chat_id] = ("reply_to_admin", order_id)
    edit(chat_id, msg_id, "✏️ *Напишите сообщение для администратора:*", only_back_keyboard())

def handle_reply_from_user(chat_id, text, order_id):
    c.execute("SELECT admin_id FROM orders WHERE order_id=?", (order_id,))
    row = c.fetchone()
    if not row:
        send(chat_id, "❌ Ошибка: администратор не найден")
        return
    admin_id = row[0]
    # Отправляем админу (без дублирования)
    kb = {"inline_keyboard": [[{"text": "💬 ОТВЕТИТЬ", "callback_data": f"reply_to_admin_{order_id}"}]]}
    send(admin_id, f"💬 *Сообщение от покупателя:*\n\n{text}\n\n🆔 Заказ: `{order_id}`", kb)
    send(chat_id, "✅ *Ответ успешно отправлен администратору.*")
    if chat_id in admin_state:
        del admin_state[chat_id]

def handle_finish_chat(chat_id, msg_id, cb_id, order_id):
    answer(cb_id, "✅ Чат завершён!", False)
    c.execute("SELECT user_id, phones FROM orders WHERE order_id=?", (order_id,))
    row = c.fetchone()
    if not row:
        return
    user_id, phones_str = row
    phones = phones_str.split('|') if phones_str else []
    c.execute("UPDATE orders SET status='processing' WHERE order_id=?", (order_id,))
    conn.commit()
    if chat_id in admin_state:
        del admin_state[chat_id]
    text = f"""✅ *Чат завершён!*

🆔 Заказ: `{order_id}`

_Если у вас остались вопросы, напишите в поддержку @xerlom._

[✅ ПОДТВЕРДИТЬ ПОЛУЧЕНИЕ]
"""
    user_kb = {"inline_keyboard": [[{"text": "✅ ПОДТВЕРДИТЬ ПОЛУЧЕНИЕ", "callback_data": f"confirm_receive_{order_id}"}]]}
    send(user_id, text, user_kb)
    send(chat_id, "✅ *Чат завершён! Покупатель получил уведомление.*", admin_panel())

def handle_confirm_receive(chat_id, msg_id, cb_id, order_id):
    c.execute("SELECT status, user_id, price FROM orders WHERE order_id=?", (order_id,))
    row = c.fetchone()
    if not row:
        answer(cb_id, "❌ Заказ не найден", True)
        return
    status, user_id, price = row
    if status != 'processing':
        answer(cb_id, "❌ Заказ уже завершён", True)
        return
    completed_at = datetime.now().isoformat()
    c.execute("UPDATE orders SET status='completed', completed_at=? WHERE order_id=?", (completed_at, order_id))
    conn.commit()
    answer(cb_id, "✅ Заказ подтверждён!", False)
    user_text = f"""✅ *Спасибо за подтверждение!*

🆔 Заказ: `{order_id}`
⏱ Время выполнения: {datetime.now().strftime('%d.%m.%Y %H:%M')}

_Ваш заказ успешно выполнен!_

[⭐ ОСТАВИТЬ ОТЗЫВ]  [🔙 В МЕНЮ]
"""
    user_kb = {"inline_keyboard": [
        [{"text": "⭐ ОСТАВИТЬ ОТЗЫВ", "callback_data": f"review_order_{order_id}"}],
        [{"text": "🔙 В МЕНЮ", "callback_data": "back"}]
    ]}
    send(chat_id, user_text, user_kb)
    for admin_id in ADMIN_IDS:
        try:
            admin_text = f"""✅ *Заказ выполнен!*

🆔 Заказ: `{order_id}`
👤 Покупатель: `{user_id}`
💰 Сумма: {price} USDT
⏱ Время выполнения: {datetime.now().strftime('%d.%m.%Y %H:%M')}

_Покупатель подтвердил получение товара._
"""
            send(admin_id, admin_text)
        except:
            pass

def handle_order_status(chat_id, msg_id, order_id):
    c.execute("SELECT status, admin_id, created_at, completed_at, phones, quantity FROM orders WHERE order_id=? AND user_id=?", (order_id, chat_id))
    row = c.fetchone()
    if not row:
        edit(chat_id, msg_id, "❌ *Заказ не найден*", only_back_keyboard())
        return
    status, admin_id, created_at, completed_at, phones_str, quantity = row
    if status == 'waiting':
        status_text = '⏳ Ожидает подтверждения'
    elif status == 'processing':
        status_text = '🔄 В обработке'
    elif status == 'completed':
        status_text = '✅ Выполнен'
    else:
        status_text = '❓ Неизвестно'
    admin_info = f"`{admin_id}`" if admin_id else '—'
    created = datetime.fromisoformat(created_at).strftime('%d.%m.%Y %H:%M') if created_at else '—'
    completed = datetime.fromisoformat(completed_at).strftime('%d.%m.%Y %H:%M') if completed_at else '—'
    phones = phones_str.split('|') if phones_str else []
    phones_display = "\n".join([f"📞 `{p}`" for p in phones]) if phones else "—"
    text = f"""📦 *СТАТУС ЗАКАЗА*

🆔 Заказ: `{order_id}`
📊 Статус: {status_text}
👨‍💼 Админ: {admin_info}
📅 Дата создания: {created}
📅 Дата выполнения: {completed}
📦 Кол-во: {quantity}
📞 Номера:
{phones_display}
"""
    kb = {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_review_order(chat_id, msg_id, cb_id, order_id):
    answer(cb_id, "✏️ Напишите ваш отзыв.", False)
    admin_state[chat_id] = ("waiting_review_text", order_id)
    text = """✏️ *Напишите ваш отзыв*

_Обязательно укажите в тексте наш бот — @xerlombot_
_Запрещено упоминать другие сервисы._

[📝 НАПИСАТЬ]
"""
    kb = {"inline_keyboard": [[{"text": "📝 НАПИСАТЬ", "callback_data": "write_review"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_write_review(chat_id, msg_id, cb_id):
    answer(cb_id, "✏️ Напишите текст отзыва (до 500 символов).", False)
    admin_state[chat_id] = ("waiting_review_text", None)

def process_review_text(chat_id, text, order_id):
    if '@xerlombot' not in text:
        send(chat_id, "❌ *Ошибка!*\n\nВ вашем отзыве не обнаружен юзернейм бота.\nПожалуйста, добавьте в текст: @xerlombot\n\n_Пример: \"Отличный сервис @xerlombot, всё быстро!\"_\n\n[🔄 ПОВТОРИТЬ]  [🔙 НАЗАД]",
             {"inline_keyboard": [[{"text": "🔄 ПОВТОРИТЬ", "callback_data": "repeat_review"}, {"text": "🔙 НАЗАД", "callback_data": "back"}]]})
        return
    if re.search(r'@(?!xerlombot)\w+', text) or re.search(r'https?://', text):
        send(chat_id, "❌ *Ошибка!*\n\nОбнаружено упоминание другого сервиса.\nПожалуйста, уберите ссылки на другие ресурсы.\n\n_Пример: \"Отличный сервис @xerlombot, всё быстро!\"_\n\n[🔄 ПОВТОРИТЬ]  [🔙 НАЗАД]",
             {"inline_keyboard": [[{"text": "🔄 ПОВТОРИТЬ", "callback_data": "repeat_review"}, {"text": "🔙 НАЗАД", "callback_data": "back"}]]})
        return
    admin_state[chat_id] = ("waiting_review_rating", order_id, text)
    send(chat_id, "⭐ *Оцените аккаунт*\n\n_Выберите количество звёзд (1–5):_",
         {"inline_keyboard": [
             [{"text": "⭐ 1", "callback_data": f"review_rate_1"}, {"text": "⭐ 2", "callback_data": f"review_rate_2"}],
             [{"text": "⭐ 3", "callback_data": f"review_rate_3"}, {"text": "⭐ 4", "callback_data": f"review_rate_4"}],
             [{"text": "⭐ 5", "callback_data": f"review_rate_5"}]
         ]})

def process_review_rating(chat_id, msg_id, cb_id, rating, order_id, review_text):
    c.execute("INSERT INTO reviews (user_id, text, rating, date, order_id) VALUES (?, ?, ?, ?, ?)",
              (chat_id, review_text, rating, datetime.now().isoformat(), order_id))
    conn.commit()
    answer(cb_id, "✅ Спасибо за отзыв!", False)
    try:
        channel_text = f"⭐ *Новый отзыв!*\n\n👤 Пользователь: `{chat_id}`\n📅 Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n⭐ Оценка: {rating}/5\n💬 Текст: {review_text}"
        requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", json={"chat_id": CHANNEL_ID, "text": channel_text, "parse_mode": "Markdown"})
    except:
        pass
    user_text = f"""✅ *Отзыв успешно добавлен!*

⭐ Оценка: {rating}/5
💬 Текст: {review_text}

_Спасибо за отзыв! Приходите за покупками ещё раз! 🙌_

[🔙 В МЕНЮ]
"""
    kb = {"inline_keyboard": [[{"text": "🔙 В МЕНЮ", "callback_data": "back"}]]}
    send(chat_id, user_text, kb)
    if chat_id in admin_state:
        del admin_state[chat_id]
    edit(chat_id, msg_id, "✅ *Отзыв сохранён*", main_menu(chat_id))

def handle_balance(chat_id, msg_id):
    if bot_status != "work" and not is_admin(chat_id):
        edit(chat_id, msg_id, "🔧 Технические работы", only_back_keyboard())
        return
    bal = get_balance(chat_id)
    kb = {"inline_keyboard": [[{"text": "💳 ПОПОЛНИТЬ", "callback_data": "deposit"}], [{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, f"💰 *БАЛАНС:* *{bal} USDT*", kb)

def handle_deposit(chat_id, msg_id):
    if bot_status != "work" and not is_admin(chat_id):
        edit(chat_id, msg_id, "🔧 Технические работы", only_back_keyboard())
        return
    edit(chat_id, msg_id, "💎 *ПОПОЛНЕНИЕ БАЛАНСА*\n\n_Выберите способ оплаты:_", deposit_keyboard())

def handle_deposit_usdt(chat_id, msg_id):
    if bot_status != "work" and not is_admin(chat_id):
        edit(chat_id, msg_id, "🔧 Технические работы", only_back_keyboard())
        return
    edit(chat_id, msg_id, "💎 *ПОПОЛНЕНИЕ ЧЕРЕЗ USDT*\n\n_Выберите сумму (мин. 1 USDT):_", deposit_keyboard_usdt())

def handle_deposit_sbp(chat_id, msg_id, method_id):
    if bot_status != "work" and not is_admin(chat_id):
        edit(chat_id, msg_id, "🔧 Технические работы", only_back_keyboard())
        return
    method = get_payment_method(method_id)
    if not method:
        edit(chat_id, msg_id, "❌ *Способ оплаты не найден*", only_back_keyboard())
        return
    edit(chat_id, msg_id, f"💳 *ОПЛАТА ЧЕРЕЗ СБП*\n\n💰 *Курс:* 1 USDT = {USDT_RUB_RATE} ₽\n\n_Введите сумму в рублях (мин. {USDT_RUB_RATE} ₽):_", {"inline_keyboard": [[{"text": "❌ ОТМЕНА", "callback_data": "deposit"}]]})
    admin_state[chat_id] = ("waiting_sbp_amount", method_id)

def process_sbp_amount(chat_id, text, method_id):
    try:
        rub_amount = float(text.replace(",", "."))
        if rub_amount < USDT_RUB_RATE:
            send(chat_id, f"❌ *Минимум {USDT_RUB_RATE} ₽*", only_back_keyboard())
            if chat_id in admin_state:
                del admin_state[chat_id]
            return
        usdt_amount = round(rub_amount / USDT_RUB_RATE, 2)
        method = get_payment_method(method_id)
        if not method:
            send(chat_id, "❌ *Способ не найден*", only_back_keyboard())
            if chat_id in admin_state:
                del admin_state[chat_id]
            return
        kb = {"inline_keyboard": [[{"text": "✅ Я ОПЛАТИЛ", "callback_data": f"sbp_paid_{method_id}_{usdt_amount}"}], [{"text": "🔙 НАЗАД", "callback_data": "deposit"}]]}
        text_msg = f"🏦 *ОПЛАТА ЧЕРЕЗ СБП*\n\n💵 *Сумма:* {rub_amount} ₽ = {usdt_amount} USDT\n💳 *Карта:* `{method[2]}`\n📞 *Телефон:* `{method[3]}`\n👤 *Получатель:* {method[4]}\n🏛 *Банк:* {method[5]}\n\n_Переведите и нажмите «Я оплатил»._"
        send(chat_id, text_msg, kb)
        if chat_id in admin_state:
            del admin_state[chat_id]
    except:
        send(chat_id, "❌ *Введите число*", only_back_keyboard())
        if chat_id in admin_state:
            del admin_state[chat_id]

def handle_sbp_paid(chat_id, msg_id, method_id, usdt_amount):
    answer(None, "✅ *Сообщение отправлено админу!*", False)
    send(chat_id, "✅ *Отправлено админу.*\n\n_Ожидайте зачисления._", only_back_keyboard())
    method = get_payment_method(method_id)
    if method:
        for admin_id in ADMIN_IDS:
            try:
                send(admin_id, f"💳 *Новое уведомление об оплате через СБП*\n\n👤 Пользователь: `{chat_id}`\n💵 Сумма: {usdt_amount} USDT\n🏦 Способ: {method[1]} ({method[5]})\n💳 Карта: `{method[2]}`\n\n_Проверьте оплату и зачислите баланс._")
            except:
                pass
    edit(chat_id, msg_id, "✅ *Сообщение отправлено!*\n\n_Ожидайте зачисления._", only_back_keyboard())

def handle_custom_pay(chat_id, msg_id):
    edit(chat_id, msg_id, "✏️ *Введите сумму в USDT (например: 1.2):*", {"inline_keyboard": [[{"text": "❌ ОТМЕНА", "callback_data": "deposit"}]]})
    admin_state[chat_id] = "waiting_custom_amount"

def process_custom_amount(chat_id, text):
    try:
        amount = float(text.replace(",", "."))
        if amount < 1:
            send(chat_id, "❌ *Минимум 1 USDT*", only_back_keyboard())
            if chat_id in admin_state:
                del admin_state[chat_id]
            return
        inv = create_invoice(amount)
        if not inv:
            send(chat_id, "❌ *Ошибка создания счета*", only_back_keyboard())
            if chat_id in admin_state:
                del admin_state[chat_id]
            return
        c.execute("INSERT INTO orders (order_id, user_id, price, amount, status, created_at) VALUES (?, ?, ?, ?, 'waiting', ?)",
                  (inv["order_id"], chat_id, amount, amount, datetime.now().isoformat()))
        conn.commit()
        text_msg = f"🧾 *Счёт на оплату*\n\n💵 *{amount} USDT*\n🔗 [Оплатить]({inv['pay_url']})"
        kb = {"inline_keyboard": [[{"text": "🔄 ПРОВЕРИТЬ", "callback_data": f"check_{inv['order_id']}"}], [{"text": "🔙 НАЗАД", "callback_data": "deposit"}]]}
        send(chat_id, text_msg, kb)
        if chat_id in admin_state:
            del admin_state[chat_id]
    except:
        send(chat_id, "❌ *Введите число*", only_back_keyboard())
        if chat_id in admin_state:
            del admin_state[chat_id]

def handle_pay(chat_id, msg_id, cb_id, amount):
    if amount < 1:
        answer(cb_id, "❌ Минимум 1", True)
        return
    inv = create_invoice(amount)
    if not inv:
        answer(cb_id, "❌ Ошибка", True)
        return
    c.execute("INSERT INTO orders (order_id, user_id, price, amount, status, created_at) VALUES (?, ?, ?, ?, 'waiting', ?)",
              (inv["order_id"], chat_id, amount, amount, datetime.now().isoformat()))
    conn.commit()
    text_msg = f"🧾 *Счёт*\n\n💵 *{amount} USDT*\n🔗 [Оплатить]({inv['pay_url']})"
    kb = {"inline_keyboard": [[{"text": "🔄 ПРОВЕРИТЬ", "callback_data": f"check_{inv['order_id']}"}], [{"text": "🔙 НАЗАД", "callback_data": "deposit"}]]}
    edit(chat_id, msg_id, text_msg, kb)

def handle_check(chat_id, msg_id, cb_id, order_id):
    status = check_payment(order_id)
    if status == "paid":
        c.execute("SELECT amount FROM orders WHERE order_id=? AND user_id=? AND status='waiting'", (order_id, chat_id))
        row = c.fetchone()
        if row:
            amount = row[0]
            add_balance(chat_id, amount)
            c.execute("UPDATE orders SET status='paid' WHERE order_id=?", (order_id,))
            conn.commit()
            answer(cb_id, "✅ Оплата подтверждена!", False)
            edit(chat_id, msg_id, f"✅ *+{amount} USDT*\n💰 *Баланс: {get_balance(chat_id)} USDT*", main_menu(chat_id))
            for admin_id in ADMIN_IDS:
                try:
                    send(admin_id, f"💳 *Новое пополнение через USDT!*\n\n👤 Пользователь: `{chat_id}`\n💰 Сумма: {amount} USDT\n🕒 Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n✅ _Баланс успешно зачислен._")
                except:
                    pass
        else:
            answer(cb_id, "❌ Заказ уже обработан", True)
    else:
        answer(cb_id, "⏳ Оплата не обнаружена. Подождите 5-10 минут.", True)

def handle_support(chat_id, msg_id):
    hours = get_work_hours()
    if hours:
        online = is_online()
        status_text = "🟢 Онлайн" if online else "🔴 Офлайн"
        if online is None:
            status_text = "🟡 Неизвестно"
        work_info = f"\n🕒 *График работы:* {hours}\n📊 *Статус:* {status_text}"
    else:
        work_info = "\n🕒 *График работы:* не установлен"
    kb = {"inline_keyboard": [[{"text": "✍️ НАПИСАТЬ АДМИНИСТРАТОРУ", "url": "https://t.me/xerlom"}], [{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, f"🆘 *ПОДДЕРЖКА*\n\n_Если у вас возникли проблемы, напишите @xerlom_{work_info}", kb)

def handle_faq(chat_id, msg_id):
    text = """❓ *ЧАСТО ЗАДАВАЕМЫЕ ВОПРОСЫ*

1️⃣ *Как купить аккаунт?*
→ Выберите «КУПИТЬ АККАУНТ» → выберите страну → введите количество → подтвердите оплату

2️⃣ *Как пополнить баланс?*
→ Нажмите «ДЕПОЗИТ» → выберите способ оплаты
→ USDT или СБП

3️⃣ *Где получить аккаунты после оплаты?*
→ После подтверждения оплаты вы получите номера, коды выдаст администратор в чате.

4️⃣ *Что делать если код не подходит?*
→ Напишите в поддержку @xerlom

5️⃣ *Как долго действует гарантия?*
→ Гарантия 24 часа с момента покупки

6️⃣ *Можно ли вернуть деньги?*
→ Только если аккаунт не работает"""
    kb = {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_rules(chat_id, msg_id):
    text = """📜 *ПРАВИЛА МАГАЗИНА*

1️⃣ Аккаунты выдаются сразу после оплаты
2️⃣ Гарантия на аккаунт — 24 часа
3️⃣ Возврат средств — только если аккаунт не работает
4️⃣ Запрещено менять данные в аккаунте
5️⃣ За нарушение правил — бан без возврата
6️⃣ Администратор всегда прав

📞 *Поддержка:* @xerlom"""
    kb = {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_profile(chat_id, msg_id):
    bal = get_balance(chat_id)
    if is_admin(chat_id):
        status = "👑 Администратор"
    else:
        status = "👤 Пользователь"
    c.execute("SELECT COUNT(*) FROM purchases WHERE user_id=?", (chat_id,))
    count_row = c.fetchone()
    sold = count_row[0] if count_row[0] else 0
    c.execute("SELECT SUM(price) FROM purchases WHERE user_id=?", (chat_id,))
    sum_row = c.fetchone()
    spent = sum_row[0] if sum_row[0] else 0.0
    c.execute("SELECT reg_date FROM users WHERE user_id=?", (chat_id,))
    reg_row = c.fetchone()
    reg_date = reg_row[0][:10] if reg_row and reg_row[0] else "—"
    text = f"""👤 *МОЙ ПРОФИЛЬ*

━━━━━━━━━━━━━━━━━━
🆔 *ID:* `{chat_id}`
📅 *Дата регистрации:* {reg_date}
📊 *Статус:* {status}
━━━━━━━━━━━━━━━━━━
💰 *Баланс:* ${bal:.2f}
📦 *Куплено:* {sold}
💵 *Потрачено:* ${spent:.2f}
━━━━━━━━━━━━━━━━━━"""
    kb = {"inline_keyboard": [[{"text": "📋 Копировать ID", "callback_data": f"copy_id_{chat_id}"}], [{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_history_menu(chat_id, msg_id):
    edit(chat_id, msg_id, "📋 *ИСТОРИЯ*\n\n_Выберите тип истории:_", history_submenu())

def handle_history_buy(chat_id, msg_id):
    c.execute("SELECT price, date FROM purchases WHERE user_id=? ORDER BY id DESC LIMIT 20", (chat_id,))
    rows = c.fetchall()
    if not rows:
        edit(chat_id, msg_id, "📭 *История покупок пуста.*", history_submenu())
        return
    text = "🛒 *ИСТОРИЯ ПОКУПОК:*\n\n"
    for r in rows:
        date = r[1][:10] if r[1] else "—"
        text += f"• *{r[0]} USDT* — _{date}_\n"
    edit(chat_id, msg_id, text, history_submenu())

def handle_history_deposit(chat_id, msg_id):
    c.execute("SELECT amount, date FROM deposits WHERE user_id=? ORDER BY id DESC LIMIT 20", (chat_id,))
    rows = c.fetchall()
    if not rows:
        edit(chat_id, msg_id, "📭 *История пополнений пуста.*", history_submenu())
        return
    text = "💳 *ИСТОРИЯ ПОПОЛНЕНИЙ:*\n\n"
    for r in rows:
        date = r[1][:10] if r[1] else "—"
        text += f"• *+{r[0]} USDT* — _{date}_\n"
    edit(chat_id, msg_id, text, history_submenu())

def handle_back(chat_id, msg_id):
    edit(chat_id, msg_id, "🛒 *ГЛАВНОЕ МЕНЮ*", main_menu(chat_id))

def handle_reviews_button(chat_id, msg_id):
    kb = {"inline_keyboard": [[{"text": "📢 ПЕРЕЙТИ В КАНАЛ С ОТЗЫВАМИ", "url": "https://t.me/xerlomRew"}], [{"text": "🔙 НАЗАД", "callback_data": "back"}]]}
    edit(chat_id, msg_id, "⭐ *ОТЗЫВЫ*\n\n_Все отзывы публикуются в нашем канале._", kb)

# ========== АДМИН-ПАНЕЛЬ ==========

def handle_admin(chat_id, msg_id):
    if not is_admin(chat_id):
        answer(None, "⛔ Доступ запрещён", True)
        return
    edit(chat_id, msg_id, "⚙️ *АДМИН-ПАНЕЛЬ*", admin_panel())

def handle_admin_stats(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    c.execute("SELECT COUNT(*) FROM users")
    total_users = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM accounts")
    total_accounts = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM accounts WHERE status='available'")
    available = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM accounts WHERE status='sold'")
    sold = c.fetchone()[0]
    c.execute("SELECT SUM(price) FROM purchases")
    total_earned = c.fetchone()[0] or 0
    today = datetime.now().strftime("%Y-%m-%d")
    c.execute("SELECT SUM(price) FROM purchases WHERE date LIKE ?", (today + '%',))
    today_earned = c.fetchone()[0] or 0
    c.execute("SELECT COUNT(*) FROM purchases WHERE date LIKE ?", (today + '%',))
    today_count = c.fetchone()[0] or 0
    text = f"""📊 *СТАТИСТИКА БОТА*

👥 Пользователей: {total_users}
📦 Аккаунтов всего: {total_accounts}
🟢 В наличии: {available}
❌ Продано: {sold}

💰 *Общая выручка:* ${total_earned:.2f}
📅 *Выручка за сегодня:* ${today_earned:.2f}
🛒 *Покупок за сегодня:* {today_count}"""
    kb = {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": "admin"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_admin_commands(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    text = """📋 *СПИСОК КОМАНД ДЛЯ АДМИНА:*

👤 `/bal ID` — обнулить баланс пользователя
   _Пример: /bal 123456789_

🗑 `/del 1,2,3` — удалить товары по ID
   _Пример: /del 1,2,3_
   _Пример: /del all_ — удалить все аккаунты

🔍 `/sad ID` — посмотреть информацию о пользователе
   _Пример: /sad 123456789_

📦 `/zzx ID_заказа` — посмотреть полную информацию о заказе
   _Пример: /zzx 2yts3wpfje6_

💳 `/dsb` — удалить способ оплаты СБП (если есть)

⏹ `/sse` — выключить бота (Технические работы)

✅ `/ssr` — включить бота (Работаем 24/7)

🕒 `/fft 8:30 - 18:00` — установить график работы

💡 _Все команды работают только для админов._
"""
    edit(chat_id, msg_id, text, only_back_keyboard())

def handle_admin_add(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    edit(chat_id, msg_id, "📝 *ДОБАВЛЕНИЕ ТОВАРОВ*\n\n_Введите номера телефонов через перенос строки (только Россия):_\n`+7XXXXXXXXXX`\n`+79001670509`\n\n📌 *Каждый номер — отдельный аккаунт*\n💰 *Цена будет установлена по стране*\n\n_Для отмены введите /cancel_", back_to_admin_keyboard())
    admin_state[chat_id] = "waiting_add"

def process_admin_add(chat_id, text):
    if not is_admin(chat_id):
        return
    if text == "/cancel":
        send(chat_id, "❌ *Отменено*", admin_panel())
        del admin_state[chat_id]
        return
    lines = text.strip().split('\n')
    added = 0
    phones = []
    errors = []
    for line in lines:
        phone = line.strip()
        if not phone:
            continue
        phone = normalize_phone_ru(phone)
        if not phone:
            errors.append(line)
            continue
        country_code = 'RU'
        price = get_country_price(country_code)
        try:
            c.execute("INSERT INTO accounts(phone, price, country) VALUES (?, ?, ?)", (phone, price, country_code))
            added += 1
            phones.append(phone)
        except:
            errors.append(phone)
    conn.commit()
    if added == 0:
        send(chat_id, "❌ *Не добавлено ни одного номера.*\n\n_Проверьте формат номеров (должны быть российские +7...)._", back_to_admin_keyboard())
        del admin_state[chat_id]
        return
    result_text = f"✅ *Успешно! Добавлено {added} аккаунтов.*\n\n"
    if added <= 5:
        for p in phones:
            result_text += f"📱 `{p}`\n"
    else:
        for p in phones[:5]:
            result_text += f"📱 `{p}`\n"
        result_text += f"_... и еще {added - 5} номеров_"
    if errors:
        result_text += f"\n\n❌ *Ошибки:* {len(errors)} номеров не добавлено."
    send(chat_id, result_text, back_to_admin_keyboard())
    del admin_state[chat_id]

def handle_admin_list(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    c.execute("SELECT id, phone, price, country, status FROM accounts ORDER BY id DESC LIMIT 50")
    rows = c.fetchall()
    if not rows:
        edit(chat_id, msg_id, "📋 *Нет товаров*", back_to_admin_keyboard())
        return
    text = "📋 *СПИСОК ТОВАРОВ (последние 50):*\n\n"
    kb = {"inline_keyboard": []}
    for r in rows:
        icon = "🟢" if r[4] == "available" else "❌"
        country_flag = "🇷🇺"
        kb["inline_keyboard"].append([{"text": f"{icon} {country_flag} {hide_phone(r[1])} | {r[2]} USDT", "callback_data": f"list_copy_{r[1]}"}])
        kb["inline_keyboard"].append([{"text": "❌ УДАЛИТЬ", "callback_data": f"del_{r[0]}"}])
        text += f"{icon} ID:`{r[0]}` | {country_flag} {r[1]} | *{r[2]} USDT*\n"
    kb["inline_keyboard"].append([{"text": "🗑 УДАЛИТЬ ВСЕ", "callback_data": "del_all_confirm"}])
    kb["inline_keyboard"].append([{"text": "🔙 НАЗАД", "callback_data": "admin"}])
    edit(chat_id, msg_id, text, kb)

def handle_del_all_confirm(chat_id, msg_id, cb_id):
    answer(cb_id, "⚠️ Вы уверены, что хотите удалить ВСЕ аккаунты?", False)
    kb = {"inline_keyboard": [
        [{"text": "✅ ДА, УДАЛИТЬ ВСЁ", "callback_data": "del_all_yes"}],
        [{"text": "❌ НЕТ, ОТМЕНА", "callback_data": "admin"}]
    ]}
    edit(chat_id, msg_id, "⚠️ *ВНИМАНИЕ!*\n\nВы собираетесь удалить все аккаунты из базы данных.\nЭто действие нельзя отменить!\n\nПодтвердите удаление:", kb)

def handle_del_all_yes(chat_id, msg_id, cb_id):
    count = delete_all_accounts()
    answer(cb_id, f"✅ Удалено {count} аккаунтов!", False)
    send(chat_id, f"✅ *Удалено {count} аккаунтов.*", admin_panel())
    edit(chat_id, msg_id, "✅ *Все аккаунты удалены*", admin_panel())

def handle_admin_price(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    edit(chat_id, msg_id, "💰 *ВЫБЕРИТЕ СТРАНУ ДЛЯ ИЗМЕНЕНИЯ ЦЕНЫ*", country_price_selection_keyboard())

def handle_admin_price_select(chat_id, msg_id, country_code):
    if not is_admin(chat_id):
        return
    admin_state[chat_id] = ("waiting_country_price", country_code)
    current_price = get_country_price(country_code)
    edit(chat_id, msg_id, f"💰 *Введите новую цену для {get_country_by_phone('+' + country_code)[1]}*\n\n_Текущая цена: {current_price} USDT_\n\n_Пример: 2.5_", back_to_admin_keyboard())

def process_country_price(chat_id, text, country_code):
    if not is_admin(chat_id):
        return
    try:
        new_price = float(text)
        if new_price <= 0:
            send(chat_id, "❌ *Цена должна быть больше 0*", admin_panel())
            del admin_state[chat_id]
            return
        count = set_country_price(country_code, new_price)
        send(chat_id, f"✅ *Успешно!* Цена для страны обновлена.\n\n🌍 Страна: {get_country_by_phone('+' + country_code)[1]}\n💰 Новая цена: {new_price} USDT\n📦 Обновлено аккаунтов: {count}", admin_panel())
    except:
        send(chat_id, "❌ *Ошибка! Введите число*", admin_panel())
    del admin_state[chat_id]

def handle_admin_reset(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    edit(chat_id, msg_id, "🔄 *Введите Telegram ID:*", back_to_admin_keyboard())
    admin_state[chat_id] = "waiting_reset"

def process_admin_reset(chat_id, text):
    if not is_admin(chat_id):
        return
    try:
        uid = int(text.strip())
        reset_balance(uid)
        send(chat_id, f"✅ *Успешно!* Баланс пользователя {uid} обнулён.", admin_panel())
    except:
        send(chat_id, "❌ *Ошибка! Введите ID цифрами*", admin_panel())
    del admin_state[chat_id]

def handle_admin_payment(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    edit(chat_id, msg_id, "💳 *ДОБАВЛЕНИЕ СПОСОБА ОПЛАТЫ*\n\n_Выберите тип:_", payment_type_keyboard())

def handle_payment_sbp(chat_id, msg_id):
    if not is_admin(chat_id):
        return
    edit(chat_id, msg_id, "💳 *ДОБАВЛЕНИЕ СБП*\n\n_Введите номер карты (16 цифр):_\n_Для отмены /cancel_", back_to_admin_keyboard())
    admin_state[chat_id] = "waiting_payment_card"

def process_payment_card(chat_id, text):
    if not is_admin(chat_id):
        return
    if text == "/cancel":
        send(chat_id, "❌ *Отменено*", back_to_admin_keyboard())
        del admin_state[chat_id]
        return
    if len(text.replace(" ", "")) == 16 and text.replace(" ", "").isdigit():
        admin_state[chat_id] = ("waiting_payment_phone", text)
        send(chat_id, "📞 *Введите номер телефона:*", back_to_admin_keyboard())
    else:
        send(chat_id, "❌ *16 цифр карты*", back_to_admin_keyboard())

def process_payment_phone(chat_id, text):
    if not is_admin(chat_id):
        return
    if text == "/cancel":
        send(chat_id, "❌ *Отменено*", back_to_admin_keyboard())
        del admin_state[chat_id]
        return
    card = admin_state[chat_id][1]
    admin_state[chat_id] = ("waiting_payment_holder", card, text)
    send(chat_id, "👤 *Введите имя получателя:*", back_to_admin_keyboard())

def process_payment_holder(chat_id, text):
    if not is_admin(chat_id):
        return
    if text == "/cancel":
        send(chat_id, "❌ *Отменено*", back_to_admin_keyboard())
        del admin_state[chat_id]
        return
    card = admin_state[chat_id][1]
    phone = admin_state[chat_id][2]
    admin_state[chat_id] = ("waiting_payment_bank", card, phone, text)
    send(chat_id, "🏛 *Выберите банк:*", bank_keyboard())

def process_payment_bank(chat_id, bank):
    if not is_admin(chat_id):
        return
    card = admin_state[chat_id][1]
    phone = admin_state[chat_id][2]
    holder = admin_state[chat_id][3]
    c.execute("INSERT INTO payment_methods(name, card, phone, holder, bank) VALUES (?, ?, ?, ?, ?)", ("СБП", card, phone, holder, bank))
    conn.commit()
    send(chat_id, f"✅ *Способ оплаты добавлен!*\n\nСБП\n💳 Карта: `{card}`\n📞 Телефон: `{phone}`\n👤 Получатель: {holder}\n🏛 Банк: {bank}", back_to_admin_keyboard())
    del admin_state[chat_id]

def handle_dsb_command(chat_id, text):
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    methods = get_payment_methods()
    if not methods:
        send(chat_id, "❌ *Способ оплаты СБП не найден.*")
        return
    for m in methods:
        delete_payment_method(m[0])
    send(chat_id, f"✅ *Удалено {len(methods)} способ(ов) оплаты СБП.*")

def handle_sse_command(chat_id, text):
    global bot_status
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    if bot_status == "work":
        bot_status = "stop"
        send(chat_id, "⏹ *Бот выключен!*\nСтатус: Технические работы.\nПользователи видят: 🔧 Ведутся технические работы.")
    else:
        send(chat_id, "⚠️ Бот уже в режиме технических работ.")

def handle_ssr_command(chat_id, text):
    global bot_status
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    if bot_status == "stop":
        bot_status = "work"
        send(chat_id, "✅ *Бот включён!*\nСтатус: Работаем 24/7.")
    else:
        send(chat_id, "⚠️ Бот уже работает.")

def handle_fft_command(chat_id, text):
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    parts = text.split()
    if len(parts) < 3:
        send(chat_id, "❌ *Формат:* `/fft 8:30 - 18:00`")
        return
    hours = ' '.join(parts[1:])
    try:
        start_str, end_str = hours.split('-')[0].strip(), hours.split('-')[1].strip()
        datetime.strptime(start_str, '%H:%M')
        datetime.strptime(end_str, '%H:%M')
    except:
        send(chat_id, "❌ *Неверный формат времени!* Используйте ЧЧ:ММ\n_Пример: /fft 8:30 - 18:00_")
        return
    set_work_hours(hours)
    send(chat_id, f"✅ *График работы установлен!*\n\n🕒 {hours}\n\n_Теперь в поддержке будет показываться статус «Онлайн» или «Офлайн»._")

def handle_zzx_command(chat_id, text):
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    parts = text.split()
    if len(parts) != 2:
        send(chat_id, "❌ Использование: /zzx ID_заказа")
        return
    order_id = parts[1]
    c.execute("SELECT user_id, phones, price, status, admin_id, created_at, completed_at, quantity FROM orders WHERE order_id=?", (order_id,))
    row = c.fetchone()
    if not row:
        send(chat_id, f"❌ Заказ с ID `{order_id}` не найден.")
        return
    user_id, phones_str, price, status, admin_id, created_at, completed_at, quantity = row
    if status == 'waiting':
        status_text = '⏳ Ожидает подтверждения'
    elif status == 'processing':
        status_text = '🔄 В обработке'
    elif status == 'completed':
        status_text = '✅ Выполнен'
    else:
        status_text = '❓ Неизвестно'
    created = datetime.fromisoformat(created_at).strftime('%d.%m.%Y %H:%M') if created_at else '—'
    completed = datetime.fromisoformat(completed_at).strftime('%d.%m.%Y %H:%M') if completed_at else '—'
    phones = phones_str.split('|') if phones_str else []
    phones_display = "\n".join([f"{i+1}. `{p}`" for i, p in enumerate(phones)])
    text = f"""📋 *ИНФОРМАЦИЯ О ЗАКАЗЕ*

🆔 Заказ: `{order_id}`
👤 Пользователь: `{user_id}`
📦 Кол-во: {quantity}
💰 Сумма: {price} USDT
📅 Дата создания: {created}
📅 Дата выполнения: {completed}
📊 Статус: {status_text}
👨‍💼 Админ: `{admin_id if admin_id else '—'}`

📞 *Номера:*
{phones_display}
"""
    kb = {"inline_keyboard": [[{"text": "📋 Копировать ID заказа", "callback_data": f"copy_id_{order_id}"}]]}
    send(chat_id, text, kb)

def handle_delete_account(chat_id, msg_id, data):
    if not is_admin(chat_id):
        return
    acc_id = int(data.split("_")[1])
    delete_account(acc_id)
    answer(None, "✅ Удалено!", False)
    handle_admin_list(chat_id, msg_id)

def handle_bal_command(chat_id, text):
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    parts = text.split()
    if len(parts) != 2:
        send(chat_id, "❌ Использование: /bal ID")
        return
    try:
        uid = int(parts[1])
        reset_balance(uid)
        send(chat_id, f"✅ Баланс {uid} обнулён")
    except:
        send(chat_id, "❌ Ошибка")

def handle_del_command(chat_id, text):
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    parts = text.split()
    if len(parts) < 2:
        send(chat_id, "❌ Использование: /del ID1,ID2,ID3 или /del all")
        return
    if parts[1].lower() == "all":
        count = delete_all_accounts()
        send(chat_id, f"✅ Удалено {count} аккаунтов.")
        return
    ids = []
    for part in parts[1:]:
        for item in part.split(","):
            try:
                ids.append(int(item.strip()))
            except:
                pass
    if not ids:
        send(chat_id, "❌ Нет ID для удаления")
        return
    count = delete_accounts_by_ids(ids)
    send(chat_id, f"✅ Удалено {count} товаров")

def handle_sad_command(chat_id, text):
    if not is_admin(chat_id):
        send(chat_id, "⛔ Доступ запрещён")
        return
    parts = text.split()
    if len(parts) != 2:
        send(chat_id, "❌ Использование: /sad ID")
        return
    try:
        uid = int(parts[1])
        bal = get_balance(uid)
        c.execute("SELECT reg_date FROM users WHERE user_id=?", (uid,))
        reg_row = c.fetchone()
        if not reg_row:
            send(chat_id, f"❌ Пользователь с ID {uid} не найден")
            return
        reg_date = reg_row[0][:10] if reg_row[0] else "—"
        if is_admin(uid):
            status = "👑 Администратор"
        else:
            status = "👤 Пользователь"
        kb = {"inline_keyboard": [
            [{"text": "📋 Копировать ID", "callback_data": f"copy_id_{uid}"}],
            [{"text": "📊 ИСТОРИЯ ПОПОЛНЕНИЙ", "callback_data": f"sad_deposit_{uid}"}],
            [{"text": "🛒 ИСТОРИЯ ПОКУПОК", "callback_data": f"sad_purchases_{uid}"}],
            [{"text": "🔙 НАЗАД", "callback_data": "back"}]
        ]}
        send(chat_id, f"👤 *Информация о пользователе*\n\n🆔 ID: `{uid}`\n📅 Дата регистрации: {reg_date}\n📊 Статус: {status}\n💰 Баланс: *{bal} USDT*", kb)
    except:
        send(chat_id, "❌ Ошибка")

def handle_sad_deposit(chat_id, msg_id, uid):
    c.execute("SELECT amount, date FROM deposits WHERE user_id=? ORDER BY id DESC LIMIT 20", (uid,))
    rows = c.fetchall()
    if not rows:
        edit(chat_id, msg_id, f"📭 *История пополнений пользователя {uid} пуста.*", only_back_keyboard())
        return
    text = f"💳 *История пополнений пользователя {uid}:*\n\n"
    for r in rows:
        date = r[1][:10] if r[1] else "—"
        text += f"• *+{r[0]} USDT* — _{date}_\n"
    kb = {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": f"sad_back_{uid}"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_sad_purchases(chat_id, msg_id, uid):
    c.execute("SELECT price, date FROM purchases WHERE user_id=? ORDER BY id DESC LIMIT 20", (uid,))
    rows = c.fetchall()
    if not rows:
        edit(chat_id, msg_id, f"📭 *История покупок пользователя {uid} пуста.*", only_back_keyboard())
        return
    text = f"🛒 *История покупок пользователя {uid}:*\n\n"
    for r in rows:
        date = r[1][:10] if r[1] else "—"
        text += f"• *{r[0]} USDT* — _{date}_\n"
    kb = {"inline_keyboard": [[{"text": "🔙 НАЗАД", "callback_data": f"sad_back_{uid}"}]]}
    edit(chat_id, msg_id, text, kb)

def handle_sad_back(chat_id, msg_id, uid):
    bal = get_balance(uid)
    c.execute("SELECT reg_date FROM users WHERE user_id=?", (uid,))
    reg_row = c.fetchone()
    reg_date = reg_row[0][:10] if reg_row and reg_row[0] else "—"
    if is_admin(uid):
        status = "👑 Администратор"
    else:
        status = "👤 Пользователь"
    kb = {"inline_keyboard": [
        [{"text": "📋 Копировать ID", "callback_data": f"copy_id_{uid}"}],
        [{"text": "📊 ИСТОРИЯ ПОПОЛНЕНИЙ", "callback_data": f"sad_deposit_{uid}"}],
        [{"text": "🛒 ИСТОРИЯ ПОКУПОК", "callback_data": f"sad_purchases_{uid}"}],
        [{"text": "🔙 НАЗАД", "callback_data": "back"}]
    ]}
    edit(chat_id, msg_id, f"👤 *Информация о пользователе*\n\n🆔 ID: `{uid}`\n📅 Дата регистрации: {reg_date}\n📊 Статус: {status}\n💰 Баланс: *{bal} USDT*", kb)

print("🚀 БОТ ЗАПУЩЕН!")

while True:
    try:
        updates = get_updates(last_update_id + 1)
        for upd in updates:
            last_update_id = upd["update_id"]
            if "message" in upd:
                msg = upd["message"]
                chat_id = msg["chat"]["id"]
                text = msg.get("text", "")
                register(chat_id)

                if text.startswith("/bal"):
                    handle_bal_command(chat_id, text)
                    continue
                if text.startswith("/del"):
                    handle_del_command(chat_id, text)
                    continue
                if text.startswith("/sad"):
                    handle_sad_command(chat_id, text)
                    continue
                if text.startswith("/dsb"):
                    handle_dsb_command(chat_id, text)
                    continue
                if text.startswith("/sse"):
                    handle_sse_command(chat_id, text)
                    continue
                if text.startswith("/ssr"):
                    handle_ssr_command(chat_id, text)
                    continue
                if text.startswith("/fft"):
                    handle_fft_command(chat_id, text)
                    continue
                if text.startswith("/zzx"):
                    handle_zzx_command(chat_id, text)
                    continue

                if chat_id in admin_state:
                    state = admin_state[chat_id]
                    if state == "waiting_add":
                        process_admin_add(chat_id, text)
                    elif state == "waiting_reset":
                        process_admin_reset(chat_id, text)
                    elif state == "waiting_custom_amount":
                        process_custom_amount(chat_id, text)
                    elif state == "waiting_payment_card":
                        process_payment_card(chat_id, text)
                    elif isinstance(state, tuple) and state[0] == "waiting_payment_phone":
                        process_payment_phone(chat_id, text)
                    elif isinstance(state, tuple) and state[0] == "waiting_payment_holder":
                        process_payment_holder(chat_id, text)
                    elif isinstance(state, tuple) and state[0] == "waiting_sbp_amount":
                        process_sbp_amount(chat_id, text, state[1])
                    elif isinstance(state, tuple) and state[0] == "waiting_country_price":
                        process_country_price(chat_id, text, state[1])
                    elif isinstance(state, tuple) and state[0] == "waiting_review_text":
                        process_review_text(chat_id, text, state[1] if len(state) > 1 else None)
                    elif isinstance(state, tuple) and state[0] == "waiting_buy_quantity":
                        process_buy_quantity(chat_id, text, state[1])
                    elif isinstance(state, tuple) and state[0] == "chat_with_user":
                        handle_chat_message(chat_id, text, state[1], state[2])
                    elif isinstance(state, tuple) and state[0] == "reply_to_admin":
                        order_id = state[1]
                        handle_reply_from_user(chat_id, text, order_id)
                        if chat_id in admin_state:
                            del admin_state[chat_id]
                    else:
                        send(chat_id, "❓", only_back_keyboard())
                        del admin_state[chat_id]
                    continue

                if text == "/start":
                    handle_start(chat_id)
                else:
                    send(chat_id, "❓ Напишите /start", only_back_keyboard())

            elif "callback_query" in upd:
                q = upd["callback_query"]
                chat_id = q["message"]["chat"]["id"]
                msg_id = q["message"]["message_id"]
                data = q["data"]

                if data.startswith("copy_") or data.startswith("list_copy_"):
                    handle_copy(chat_id, msg_id, data)
                    answer(q["id"])
                    continue

                if data.startswith("confirm_buy_"):
                    handle_confirm_buy(chat_id, msg_id, q["id"], data)
                    continue

                if data.startswith("take_order_"):
                    order_id = data.split("_")[2]
                    handle_take_order(chat_id, msg_id, q["id"], order_id)
                    continue
                if data.startswith("finish_chat_"):
                    order_id = data.split("_")[2]
                    handle_finish_chat(chat_id, msg_id, q["id"], order_id)
                    continue
                if data.startswith("confirm_receive_"):
                    order_id = data.split("_")[2]
                    handle_confirm_receive(chat_id, msg_id, q["id"], order_id)
                    continue
                if data.startswith("order_status_"):
                    order_id = data.split("_")[2]
                    handle_order_status(chat_id, msg_id, order_id)
                    continue
                if data.startswith("review_order_"):
                    order_id = data.split("_")[2]
                    handle_review_order(chat_id, msg_id, q["id"], order_id)
                    continue
                if data == "write_review":
                    handle_write_review(chat_id, msg_id, q["id"])
                    continue
                if data.startswith("review_rate_"):
                    rating = int(data.split("_")[2])
                    if chat_id in admin_state and isinstance(admin_state[chat_id], tuple) and admin_state[chat_id][0] == "waiting_review_rating":
                        _, order_id, review_text = admin_state[chat_id]
                        process_review_rating(chat_id, msg_id, q["id"], rating, order_id, review_text)
                    else:
                        answer(q["id"], "❌ Ошибка", True)
                    continue
                if data == "repeat_review":
                    send(chat_id, "✏️ *Напишите ваш отзыв снова* (с учётом правил):", only_back_keyboard())
                    admin_state[chat_id] = ("waiting_review_text", None)
                    continue
                if data == "reviews":
                    handle_reviews_button(chat_id, msg_id)
                    continue
                if data.startswith("reply_to_admin_"):
                    order_id = data.split("_")[2]
                    handle_reply_to_admin(chat_id, msg_id, q["id"], order_id)
                    continue

                if data == "del_all_confirm":
                    handle_del_all_confirm(chat_id, msg_id, q["id"])
                    continue
                if data == "del_all_yes":
                    handle_del_all_yes(chat_id, msg_id, q["id"])
                    continue

                if data == "catalog":
                    handle_catalog(chat_id, msg_id)
                elif data.startswith("country_"):
                    country_code = data.split("_")[1]
                    handle_country_select(chat_id, msg_id, country_code)
                elif data == "history_menu":
                    handle_history_menu(chat_id, msg_id)
                elif data == "history_buy":
                    handle_history_buy(chat_id, msg_id)
                elif data == "history_deposit":
                    handle_history_deposit(chat_id, msg_id)
                elif data == "balance":
                    handle_balance(chat_id, msg_id)
                elif data == "deposit":
                    handle_deposit(chat_id, msg_id)
                elif data == "deposit_usdt":
                    handle_deposit_usdt(chat_id, msg_id)
                elif data.startswith("deposit_sbp_"):
                    method_id = int(data.split("_")[2])
                    handle_deposit_sbp(chat_id, msg_id, method_id)
                elif data.startswith("sbp_paid_"):
                    parts = data.split("_")
                    method_id = int(parts[2])
                    usdt_amount = float(parts[3]) if len(parts) > 3 else 0
                    handle_sbp_paid(chat_id, msg_id, method_id, usdt_amount)
                elif data == "custom_pay":
                    handle_custom_pay(chat_id, msg_id)
                elif data.startswith("pay_"):
                    handle_pay(chat_id, msg_id, q["id"], float(data.split("_")[1]))
                elif data.startswith("check_"):
                    handle_check(chat_id, msg_id, q["id"], data.split("_")[1])
                elif data == "support":
                    handle_support(chat_id, msg_id)
                elif data == "faq":
                    handle_faq(chat_id, msg_id)
                elif data == "rules":
                    handle_rules(chat_id, msg_id)
                elif data == "profile":
                    handle_profile(chat_id, msg_id)
                elif data == "back":
                    handle_back(chat_id, msg_id)
                elif data == "admin":
                    handle_admin(chat_id, msg_id)
                elif data == "admin_stats":
                    handle_admin_stats(chat_id, msg_id)
                elif data == "admin_commands":
                    handle_admin_commands(chat_id, msg_id)
                elif data == "admin_add":
                    handle_admin_add(chat_id, msg_id)
                elif data == "admin_list":
                    handle_admin_list(chat_id, msg_id)
                elif data == "admin_price":
                    handle_admin_price(chat_id, msg_id)
                elif data.startswith("chprice_"):
                    country_code = data.split("_")[1]
                    handle_admin_price_select(chat_id, msg_id, country_code)
                elif data == "admin_reset":
                    handle_admin_reset(chat_id, msg_id)
                elif data == "admin_payment":
                    handle_admin_payment(chat_id, msg_id)
                elif data == "payment_sbp":
                    handle_payment_sbp(chat_id, msg_id)
                elif data.startswith("bank_"):
                    bank = data.split("_")[1]
                    process_payment_bank(chat_id, bank)
                elif data.startswith("del_"):
                    handle_delete_account(chat_id, msg_id, data)
                elif data.startswith("sad_deposit_"):
                    uid = int(data.split("_")[2])
                    handle_sad_deposit(chat_id, msg_id, uid)
                elif data.startswith("sad_purchases_"):
                    uid = int(data.split("_")[2])
                    handle_sad_purchases(chat_id, msg_id, uid)
                elif data.startswith("sad_back_"):
                    uid = int(data.split("_")[2])
                    handle_sad_back(chat_id, msg_id, uid)
                else:
                    answer(q["id"], "❌ Неизвестная команда", True)

                answer(q["id"])

        time.sleep(1)
    except Exception as e:
        print(f"Ошибка: {e}")
        time.sleep(5)
