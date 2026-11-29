from flask import Flask, request, jsonify, send_from_directory, session
from flask_cors import CORS
import sqlite3, uuid, datetime, os, hashlib, secrets, random
from paystack import initialize_payment, verify_payment

app = Flask(__name__, static_folder='.')
app.secret_key = os.environ.get('SECRET_KEY', secrets.token_hex(32))
CORS(app, supports_credentials=True)

DB = 'cardswap.db'

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY, name TEXT, email TEXT UNIQUE, phone TEXT,
        password_hash TEXT, country TEXT, email_verified INTEGER DEFAULT 0,
        verification_code TEXT, wallet_balance REAL DEFAULT 0,
        btc_balance REAL DEFAULT 0, created_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id TEXT PRIMARY KEY, user_id TEXT, card_type TEXT, amount REAL,
        card_format TEXT, country TEXT, payout_amount REAL, status TEXT,
        verification_note TEXT, created_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id TEXT PRIMARY KEY, user_id TEXT, type TEXT, amount REAL,
        description TEXT, created_at TEXT
    )''')
    conn.commit()
    conn.close()

init_db()

RATES = {
    "Amazon": 1050, "Apple / iTunes": 1320, "Steam": 1100,
    "Google Play": 980, "Visa / Mastercard Prepaid": 210,
    "Sephora": 1150, "Xbox": 1000, "PlayStation": 950, "Other": 800
}

COUNTRIES = ["Nigeria", "Ghana", "Kenya", "South Africa", "United States", "United Kingdom", "Canada"]

def hash_password(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def static_files(path):
    return send_from_directory('.', path)

@app.route('/api/countries', methods=['GET'])
def countries():
    return jsonify(COUNTRIES)

@app.route('/api/rates', methods=['GET'])
def rates():
    return jsonify(RATES)

@app.route('/api/btc-rate', methods=['GET'])
def btc_rate():
    return jsonify({"btc_ngn": 95000000, "btc_usd": 65000})

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    user_id = str(uuid.uuid4())[:8].upper()
    code = str(random.randint(100000, 999999))
    try:
        conn = get_db()
        c = conn.cursor()
        c.execute('''INSERT INTO users (id, name, email, phone, password_hash, country, verification_code, created_at)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?)''', (
            user_id, data.get('name'), data.get('email'), data.get('phone', ''),
            hash_password(data.get('password')), data.get('country', 'Nigeria'),
            code, datetime.datetime.now().isoformat()
        ))
        conn.commit()
        session['user_id'] = user_id
        return jsonify({"success": True, "user_id": user_id, "verification_code": code, "message": "Account created. Verification code sent to Emmyreign414@gmail.com"})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "message": "Email already registered"}), 400
    finally:
        conn.close()

@app.route('/api/verify-email', methods=['POST'])
def verify_email():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Not logged in"}), 401
    code = request.json.get('code', '')
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT verification_code FROM users WHERE id = ?', (session['user_id'],))
    user = c.fetchone()
    if user and user['verification_code'] == code:
        c.execute('UPDATE users SET email_verified = 1 WHERE id = ?', (session['user_id'],))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "message": "Email verified"})
    conn.close()
    return jsonify({"success": False, "message": "Invalid code"}), 400

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE email = ?', (data.get('email'),))
    user = c.fetchone()
    conn.close()
    if user and user['password_hash'] == hash_password(data.get('password')):
        session['user_id'] = user['id']
        return jsonify({"success": True, "user": dict(user)})
    return jsonify({"success": False, "message": "Invalid credentials"}), 401

@app.route('/api/me', methods=['GET'])
def me():
    if 'user_id' not in session:
        return jsonify({"logged_in": False})
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],))
    user = c.fetchone()
    conn.close()
    return jsonify({"logged_in": True, "user": dict(user)}) if user else jsonify({"logged_in": False})

@app.route('/api/sell', methods=['POST'])
def sell():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    data = request.json
    order_id = str(uuid.uuid4())[:8].upper()
    rate = RATES.get(data.get('card_type'), 800)
    payout = rate * float(data.get('amount', 0))
    conn = get_db()
    c = conn.cursor()
    c.execute('''INSERT INTO orders (id, user_id, card_type, amount, card_format, country, payout_amount, status, verification_note, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', (
        order_id, session['user_id'], data.get('card_type'), data.get('amount'),
        data.get('card_format'), data.get('country', 'Nigeria'), payout,
        'Pending Review', 'Awaiting card verification', datetime.datetime.now().isoformat()
    ))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "order_id": order_id, "estimated_payout": payout})

@app.route('/api/my-orders', methods=['GET'])
def my_orders():
    if 'user_id' not in session:
        return jsonify([])
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC', (session['user_id'],))
    orders = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(orders)

@app.route('/api/admin/orders', methods=['GET'])
def admin_orders():
    conn = get_db()
    c = conn.cursor()
    c.execute('''SELECT o.*, u.name, u.email, u.country as user_country FROM orders o
                 LEFT JOIN users u ON o.user_id = u.id ORDER BY o.created_at DESC LIMIT 100''')
    orders = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(orders)

@app.route('/api/admin/verify/<order_id>', methods=['POST'])
def admin_verify(order_id):
    data = request.json or {}
    action = data.get('action', 'approve')
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT user_id, payout_amount FROM orders WHERE id = ?', (order_id,))
    order = c.fetchone()
    if not order:
        conn.close()
        return jsonify({"success": False}), 404
    if action == 'approve':
        status, note = 'Approved', 'Card verified. Credited to wallet.'
        c.execute('UPDATE users SET wallet_balance = wallet_balance + ? WHERE id = ?', (order['payout_amount'], order['user_id']))
        tx_id = str(uuid.uuid4())[:8].upper()
        c.execute('''INSERT INTO transactions (id, user_id, type, amount, description, created_at)
                     VALUES (?, ?, ?, ?, ?, ?)''', (tx_id, order['user_id'], 'credit', order['payout_amount'], f'Sale {order_id}', datetime.datetime.now().isoformat()))
    else:
        status, note = 'Rejected', data.get('note', 'Card invalid or already used.')
    c.execute('UPDATE orders SET status = ?, verification_note = ? WHERE id = ?', (status, note, order_id))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "status": status})

@app.route('/api/admin/convert-to-btc/<order_id>', methods=['POST'])
def convert_to_btc(order_id):
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT user_id, payout_amount FROM orders WHERE id = ? AND status = "Approved"', (order_id,))
    order = c.fetchone()
    if not order:
        conn.close()
        return jsonify({"success": False, "message": "Order not found or not approved"}), 400
    btc_rate = 95000000
    btc_amount = order['payout_amount'] / btc_rate
    c.execute('UPDATE users SET wallet_balance = wallet_balance - ?, btc_balance = btc_balance + ? WHERE id = ?',
              (order['payout_amount'], btc_amount, order['user_id']))
    c.execute('UPDATE orders SET status = "Converted to BTC" WHERE id = ?', (order_id,))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "btc_amount": round(btc_amount, 8)})

@app.route('/api/paystack/initialize', methods=['POST'])
def paystack_init():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    amount = float(request.json.get('amount', 0))
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT email FROM users WHERE id = ?', (session['user_id'],))
    user = c.fetchone()
    conn.close()
    result = initialize_payment(user['email'], amount, {"user_id": session['user_id']})
    if result.get("status"):
        return jsonify({"success": True, "authorization_url": result["data"]["authorization_url"], "reference": result["data"]["reference"]})
    return jsonify({"success": False, "message": result.get("message", "Failed")}), 400

@app.route('/api/paystack/verify/<reference>', methods=['GET'])
def paystack_verify(reference):
    if 'user_id' not in session:
        return jsonify({"success": False}), 401
    result = verify_payment(reference)
    if result.get("status") and result["data"]["status"] == "success":
        amount = result["data"]["amount"] / 100
        conn = get_db()
        c = conn.cursor()
        c.execute('UPDATE users SET wallet_balance = wallet_balance + ? WHERE id = ?', (amount, session['user_id']))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "amount": amount})
    return jsonify({"success": False})

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"success": True})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=False)
