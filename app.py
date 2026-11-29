from flask import Flask, request, jsonify, send_from_directory, session
from flask_cors import CORS
import sqlite3
import uuid
import datetime
import random
import os
import hashlib
import secrets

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
        id TEXT PRIMARY KEY,
        name TEXT,
        email TEXT UNIQUE,
        phone TEXT,
        password_hash TEXT,
        wallet_balance REAL DEFAULT 0,
        created_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id TEXT PRIMARY KEY,
        user_id TEXT,
        card_type TEXT,
        amount REAL,
        card_format TEXT,
        payout_amount REAL,
        status TEXT,
        verification_note TEXT,
        created_at TEXT,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (
        id TEXT PRIMARY KEY,
        user_id TEXT,
        type TEXT,
        amount REAL,
        description TEXT,
        created_at TEXT
    )''')
    conn.commit()
    conn.close()

init_db()

RATES = {
    "Amazon": 1050,
    "Apple / iTunes": 1320,
    "Steam": 1100,
    "Google Play": 980,
    "Visa / Mastercard Prepaid": 210,
    "Sephora": 1150,
    "Xbox": 1000,
    "PlayStation": 950,
    "Other": 800
}

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def static_files(path):
    return send_from_directory('.', path)

@app.route('/api/rates', methods=['GET'])
def get_rates():
    return jsonify(RATES)

@app.route('/api/calculate', methods=['POST'])
def calculate():
    data = request.json
    card = data.get('card')
    amount = float(data.get('amount', 0))
    rate = RATES.get(card, 800)
    return jsonify({"rate": rate, "payout": round(rate * amount, 2)})

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    user_id = str(uuid.uuid4())[:8].upper()
    try:
        conn = get_db()
        c = conn.cursor()
        c.execute('''INSERT INTO users (id, name, email, phone, password_hash, created_at)
                     VALUES (?, ?, ?, ?, ?, ?)''', (
            user_id,
            data.get('name'),
            data.get('email'),
            data.get('phone', ''),
            hash_password(data.get('password')),
            datetime.datetime.now().isoformat()
        ))
        conn.commit()
        session['user_id'] = user_id
        return jsonify({"success": True, "user_id": user_id, "message": "Account created"})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "message": "Email already registered"}), 400
    finally:
        conn.close()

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
        return jsonify({
            "success": True,
            "user": {
                "id": user['id'],
                "name": user['name'],
                "email": user['email'],
                "wallet_balance": user['wallet_balance']
            }
        })
    return jsonify({"success": False, "message": "Invalid email or password"}), 401

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"success": True})

@app.route('/api/me', methods=['GET'])
def me():
    if 'user_id' not in session:
        return jsonify({"logged_in": False})
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id, name, email, phone, wallet_balance FROM users WHERE id = ?', (session['user_id'],))
    user = c.fetchone()
    conn.close()
    if not user:
        return jsonify({"logged_in": False})
    return jsonify({"logged_in": True, "user": dict(user)})

@app.route('/api/sell', methods=['POST'])
def sell():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Please log in first"}), 401
    data = request.json
    order_id = str(uuid.uuid4())[:8].upper()
    rate = RATES.get(data.get('card_type'), 800)
    payout = rate * float(data.get('amount', 0))
    
    conn = get_db()
    c = conn.cursor()
    c.execute('''INSERT INTO orders (id, user_id, card_type, amount, card_format, payout_amount, status, verification_note, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''', (
        order_id,
        session['user_id'],
        data.get('card_type'),
        data.get('amount'),
        data.get('card_format'),
        payout,
        'Pending Verification',
        'Awaiting review of card details.',
        datetime.datetime.now().isoformat()
    ))
    conn.commit()
    conn.close()
    return jsonify({
        "success": True,
        "order_id": order_id,
        "estimated_payout": payout,
        "message": "Order submitted for verification."
    })

@app.route('/api/my-orders', methods=['GET'])
def my_orders():
    if 'user_id' not in session:
        return jsonify([])
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC', (session['user_id'],))
    orders = [dict(row) for row in c.fetchall()]
    conn.close()
    return jsonify(orders)

@app.route('/api/withdraw', methods=['POST'])
def withdraw():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Not logged in"}), 401
    data = request.json
    amount = float(data.get('amount', 0))
    if amount < 1000:
        return jsonify({"success": False, "message": "Minimum withdrawal is ₦1,000"}), 400
    
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT wallet_balance FROM users WHERE id = ?', (session['user_id'],))
    balance = c.fetchone()['wallet_balance']
    if balance < amount:
        conn.close()
        return jsonify({"success": False, "message": "Insufficient balance"}), 400
    
    new_balance = balance - amount
    c.execute('UPDATE users SET wallet_balance = ? WHERE id = ?', (new_balance, session['user_id']))
    tx_id = str(uuid.uuid4())[:8].upper()
    c.execute('''INSERT INTO transactions (id, user_id, type, amount, description, created_at)
                 VALUES (?, ?, ?, ?, ?, ?)''', (
        tx_id, session['user_id'], 'withdrawal', -amount,
        f"Withdrawal to {data.get('account', 'bank')}",
        datetime.datetime.now().isoformat()
    ))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "new_balance": new_balance, "message": "Withdrawal request recorded (demo)"})

@app.route('/api/admin/verify/<order_id>', methods=['POST'])
def admin_verify(order_id):
    outcomes = [
        ("Verified", "Balance confirmed. Credited to wallet."),
        ("Rejected", "Card invalid or already used."),
        ("Needs Info", "Please provide clearer proof.")
    ]
    status, note = random.choice(outcomes)
    
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT user_id, payout_amount FROM orders WHERE id = ?', (order_id,))
    order = c.fetchone()
    if not order:
        conn.close()
        return jsonify({"success": False}), 404
    
    c.execute('UPDATE orders SET status = ?, verification_note = ? WHERE id = ?', (status, note, order_id))
    
    if status == "Verified":
        c.execute('UPDATE users SET wallet_balance = wallet_balance + ? WHERE id = ?', (order['payout_amount'], order['user_id']))
        tx_id = str(uuid.uuid4())[:8].upper()
        c.execute('''INSERT INTO transactions (id, user_id, type, amount, description, created_at)
                     VALUES (?, ?, ?, ?, ?, ?)''', (
            tx_id, order['user_id'], 'credit', order['payout_amount'],
            f"Gift card sale {order_id}",
            datetime.datetime.now().isoformat()
        ))
    
    conn.commit()
    conn.close()
    return jsonify({"success": True, "status": status, "note": note})

@app.route('/api/admin/orders', methods=['GET'])
def admin_orders():
    conn = get_db()
    c = conn.cursor()
    c.execute('''SELECT o.*, u.name, u.email FROM orders o 
                 LEFT JOIN users u ON o.user_id = u.id 
                 ORDER BY o.created_at DESC LIMIT 100''')
    orders = [dict(row) for row in c.fetchall()]
    conn.close()
    return jsonify(orders)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=True)
