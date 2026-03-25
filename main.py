import time
import sqlite3
import threading
import requests
from flask import Flask, request, jsonify
from flask_cors import CORS
from telebot import TeleBot, types
from bakong_khqr import KHQR

# --- CONFIGURATION ---
BAKONG_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJkYXRhIjp7ImlkIjoiZDE0ZDAwOTJmNzI5NDk3YSJ9LCJpYXQiOjE3NzE3MTI0NDUsImV4cCI6MTc3OTQ4ODQ0NX0.YjTPMjrXEETs1p2luFE3FHHg6K-VjPi6Be_3NNP-ifY"
BOT_TOKEN = "7935767831:AAH1IifxkViPHB5ZN17teYxdQ9KoEAZwEyE"
ADMIN_ID = 5169380878
GROUP_ID = -1003766388585 

# Initialize Components
app = Flask(__name__)
CORS(app)
bot = TeleBot(BOT_TOKEN)
khqr = KHQR(BAKONG_TOKEN)

# --- DATABASE LOGIC ---
def get_db():
    return sqlite3.connect('dara_shop.db')

def init_db():
    conn = get_db()
    cursor = conn.cursor()
    # Table for Stock (Keys/Diamonds)
    cursor.execute('''CREATE TABLE IF NOT EXISTS stock 
                      (id INTEGER PRIMARY KEY, category TEXT, key_val TEXT)''')
    # Table for Sales Logs
    cursor.execute('''CREATE TABLE IF NOT EXISTS sales 
                      (id INTEGER PRIMARY KEY, user_id TEXT, item TEXT, price INTEGER, date TEXT)''')
    conn.commit()
    conn.close()

# --- PAYMENT MONITOR (AUTO-DELIVERY) ---
def payment_monitor(payment_hash, category, user_id, price):
    """Background thread to watch for payment and deliver the product."""
    timeout = 600 # 10 Minutes
    start = time.time()
    
    while (time.time() - start) < timeout:
        try:
            status = khqr.check_payment(payment_hash)
            if status == "PAID":
                conn = get_db()
                cur = conn.cursor()
                # 1. Fetch Key from Stock
                cur.execute("SELECT id, key_val FROM stock WHERE category=? LIMIT 1", (category,))
                row = cur.fetchone()
                
                if row:
                    item_id, key_val = row
                    # 2. Delete from stock & Log sale
                    cur.execute("DELETE FROM stock WHERE id=?", (item_id,))
                    cur.execute("INSERT INTO sales (user_id, item, price, date) VALUES (?,?,?,?)",
                               (user_id, category, price, time.ctime()))
                    conn.commit()
                    
                    # 3. Deliver to User
                    bot.send_message(user_id, f"✅ <b>ទូទាត់ជោគជ័យ! (Success)</b>\n\nទំនិញរបស់អ្នកគឺ:\n<code>{key_val}</code>", parse_mode="HTML")
                    
                    # 4. Forward to Group
                    group_msg = f"🛒 <b>លក់ដាច់ថ្មី!</b>\nUser ID: <code>{user_id}</code>\nទំនិញ: {category}\nតម្លៃ: {price} KHR\nKey: <code>{key_val}</code>"
                    bot.send_message(GROUP_ID, group_msg, parse_mode="HTML")
                else:
                    bot.send_message(user_id, "⚠️ កំហុស: អស់ស្តុកភ្លាមៗ! សូមទាក់ទង Admin។")
                
                conn.close()
                break
        except Exception as e:
            print(f"Monitor Error: {e}")
        time.sleep(5)

# --- FLASK API ---
@app.route('/api/request_pay', methods=['POST'])
def request_pay():
    data = request.json
    user_id = data.get('user_id')
    category = data.get('category')
    price = data.get('price')

    qr_data = khqr.create_qr(bank_account='nyx_shop@bkjr', merchant_name='DaraStore', amount=price, currency='KHR')
    payment_hash = khqr.generate_md5(qr_data)
    
    # Start checking in background
    threading.Thread(target=payment_monitor, args=(payment_hash, category, user_id, price)).start()
    
    return jsonify({"qr_string": qr_data, "deeplink": khqr.generate_deeplink(qr_data)})

# --- TELEGRAM BOT UI ---
@bot.message_handler(commands=['start'])
def cmd_start(message):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("🔥 Free Fire 720💎", "⛏️ Minecraft Acc")
    markup.add("👤 My Profile", "⚙️ Admin Panel")
    bot.send_message(message.chat.id, "សួស្តី <b>DaraStore</b>\nសូមជ្រើសរើសសេវាកម្មទិញអូតូ 24h/7", parse_mode="HTML", reply_markup=markup)

@bot.message_handler(func=lambda m: m.text in ["🔥 Free Fire 720💎", "⛏️ Minecraft Acc"])
def item_selection(message):
    category = "ff_720" if "Free Fire" in message.text else "mc_acc"
    price = 20000 if category == "ff_720" else 5000
    
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM stock WHERE category=?", (category,)).fetchone()[0]
    conn.close()

    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton(f"ទិញឥឡូវនេះ ({price} KHR)", callback_data=f"buy_{category}_{price}"))
    
    bot.send_message(message.chat.id, f"📦 <b>{message.text}</b>\nតម្លៃ: {price} KHR\nស្តុកក្នុងប្រព័ន្ធ: {count}", parse_mode="HTML", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_"))
def process_buy(call):
    _, category, price = call.data.split("_")
    bot.edit_message_text("⏳ កំពុងបង្កើត QR Code បង់ប្រាក់...", call.message.chat.id, call.message.message_id)
    
    res = requests.post("http://127.0.0.1:5000/api/request_pay", json={
        "user_id": call.message.chat.id, "category": category, "price": int(price)
    }).json()

    qr_img = f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={res['qr_string']}"
    bot.send_photo(call.message.chat.id, qr_img, caption=f"✨ <b>បង់ប្រាក់ចំនួន {price} KHR</b>\n\nស្កេនរួចប្រព័ន្ធនឹងផ្ញើ Key ឲ្យអូតូភ្លាមៗ!", parse_mode="HTML")

# --- ADMIN SYSTEM ---
@bot.message_handler(commands=['addstock'])
def admin_add(message):
    if message.chat.id != ADMIN_ID: return
    try:
        # Format: /addstock ff_720 KEY-DATA
        _, category, key_val = message.text.split(" ", 2)
        conn = get_db()
        conn.execute("INSERT INTO stock (category, key_val) VALUES (?,?)", (category, key_val))
        conn.commit()
        count = conn.execute("SELECT COUNT(*) FROM stock WHERE category=?", (category,)).fetchone()[0]
        conn.close()
        bot.reply_to(message, f"✅ បន្ថែមស្តុក {category} រួចរាល់! (ស្តុកសរុប: {count})")
    except:
        bot.reply_to(message, "ការប្រើប្រាស់: `/addstock [ff_720/mc_acc] [key]`")

@bot.message_handler(commands=['stats'])
def admin_stats(message):
    if message.chat.id != ADMIN_ID: return
    conn = get_db()
    total = conn.execute("SELECT SUM(price) FROM sales").fetchone()[0] or 0
    conn.close()
    bot.reply_to(message, f"📊 <b>របាយការណ៍លក់សរុប:</b>\nប្រាក់ចំណូលសរុប: {total} KHR", parse_mode="HTML")

# --- STARTUP ---
if __name__ == '__main__':
    init_db()
    # Run Flask in background thread
    threading.Thread(target=lambda: app.run(port=5000, use_reloader=False)).start()
    print("Bot System Online...")
    bot.infinity_polling()
