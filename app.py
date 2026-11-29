from flask import Flask, request, jsonify, send_from_directory, session
from flask_cors import CORS
import sqlite3, uuid, datetime, os, hashlib, secrets, random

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
        password_hash TEXT, country TEXT, role TEXT DEFAULT 'user',
        email_verified INTEGER DEFAULT 0, wallet_balance REAL DEFAULT 0,
        btc_balance REAL DEFAULT 0, created_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS orders (
        id TEXT PRIMARY KEY, user_id TEXT, card_type TEXT, amount REAL,
        card_format TEXT, country TEXT, side TEXT, payout_amount REAL,
        status TEXT, note TEXT, created_at TEXT
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS rates (
        card_type TEXT, country TEXT, rate REAL,
        PRIMARY KEY (card_type, country)
    )''')
    conn.commit()
    c.execute("SELECT id FROM users WHERE email='admin@cardswap.com'")
    if not c.fetchone():
        c.execute('''INSERT INTO users (id, name, email, password_hash, role, email_verified, created_at)
                     VALUES (?, ?, ?, ?, ?, 1, ?)''', (
            'ADMIN001', 'Admin', 'admin@cardswap.com',
            hashlib.sha256('admin123'.encode()).hexdigest(), 'admin',
            datetime.datetime.now().isoformat()
        ))
    cards = ["Amazon", "Apple / iTunes", "Steam", "Google Play", "Razer Gold", "Xbox", "PlayStation", "Sephora", "Visa Prepaid", "Nordstrom"]
    countries = ["Nigeria", "Ghana", "Kenya", "South Africa", "United States", "United Kingdom", "Canada", "Germany", "France", "UAE", "India", "Brazil"]
    base = {"Amazon":1050,"Apple / iTunes":1320,"Steam":1100,"Google Play":980,"Razer Gold":1200,"Xbox":1000,"PlayStation":950,"Sephora":1150,"Visa Prepaid":210,"Nordstrom":900}
    for card in cards:
        for country in countries:
            c.execute("INSERT OR IGNORE INTO rates (card_type, country, rate) VALUES (?, ?, ?)", (card, country, base.get(card, 800)))
    conn.commit()
    conn.close()

init_db()

def hash_pw(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')

@app.route('/<path:path>')
def static_files(path):
    return send_from_directory('.', path)

@app.route('/api/meta', methods=['GET'])
def meta():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT DISTINCT card_type FROM rates")
    cards = [r[0] for r in c.fetchall()]
    c.execute("SELECT DISTINCT country FROM rates")
    countries = [r[0] for r in c.fetchall()]
    conn.close()
    return jsonify({"cards": cards, "countries": countries})

@app.route('/api/rates', methods=['GET'])
def get_rates():
    card = request.args.get('card')
    country = request.args.get('country', 'Nigeria')
    conn = get_db()
    c = conn.cursor()
    if card:
        c.execute("SELECT rate FROM rates WHERE card_type=? AND country=?", (card, country))
        row = c.fetchone()
        rate = row['rate'] if row else 800
    else:
        c.execute("SELECT card_type, rate FROM rates WHERE country=? ORDER BY card_type", (country,))
        rate = {r['card_type']: r['rate'] for r in c.fetchall()}
    conn.close()
    return jsonify(rate)

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    uid = str(uuid.uuid4())[:8].upper()
    try:
        conn = get_db()
        c = conn.cursor()
        c.execute('''INSERT INTO users (id, name, email, phone, password_hash, country, created_at)
                     VALUES (?, ?, ?, ?, ?, ?, ?)''', (
            uid, data.get('name'), data.get('email'), data.get('phone',''),
            hash_pw(data.get('password')), data.get('country','Nigeria'),
            datetime.datetime.now().isoformat()
        ))
        conn.commit()
        session['user_id'] = uid
        return jsonify({"success": True, "user_id": uid})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "message": "Email already exists"}), 400
    finally:
        conn.close()

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email=?", (data.get('email'),))
    user = c.fetchone()
    conn.close()
    if user and user['password_hash'] == hash_pw(data.get('password')):
        session['user_id'] = user['id']
        return jsonify({"success": True, "user": dict(user)})
    return jsonify({"success": False, "message": "Invalid login"}), 401

@app.route('/api/me', methods=['GET'])
def me():
    if 'user_id' not in session:
        return jsonify({"logged_in": False})
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (session['user_id'],))
    user = c.fetchone()
    conn.close()
    return jsonify({"logged_in": True, "user": dict(user)}) if user else jsonify({"logged_in": False})

@app.route('/api/sell', methods=['POST'])
def sell():
    if 'user_id' not in session:
        return jsonify({"success": False, "message": "Login required"}), 401
    data = request.json
    oid = str(uuid.uuid4())[:8].upper()
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT rate FROM rates WHERE card_type=? AND country=?", (data.get('card_type'), data.get('country','Nigeria')))
    row = c.fetchone()
    rate = row['rate'] if row else 800
    payout = rate * float(data.get('amount', 0))
    c.execute('''INSERT INTO orders (id, user_id, card_type, amount, card_format, country, side, payout_amount, status, note, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, 'sell', ?, 'Pending', 'Awaiting review', ?)''', (
        oid, session['user_id'], data.get('card_type'), data.get('amount'),
        data.get('card_format','E-code'), data.get('country','Nigeria'), payout,
        datetime.datetime.now().isoformat()
    ))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "order_id": oid, "payout": payout})

@app.route('/api/my-orders', methods=['GET'])
def my_orders():
    if 'user_id' not in session:
        return jsonify([])
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC", (session['user_id'],))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(rows)

@app.route('/api/admin/orders', methods=['GET'])
def admin_orders():
    if 'user_id' not in session:
        return jsonify([])
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT role FROM users WHERE id=?", (session['user_id'],))
    u = c.fetchone()
    if not u or u['role'] != 'admin':
        conn.close()
        return jsonify([])
    c.execute('''SELECT o.*, u.name, u.email FROM orders o LEFT JOIN users u ON o.user_id=u.id ORDER BY o.created_at DESC LIMIT 200''')
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(rows)

@app.route('/api/admin/action/<oid>', methods=['POST'])
def admin_action(oid):
    if 'user_id' not in session:
        return jsonify({"success": False}), 401
    action = request.json.get('action')
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT role FROM users WHERE id=?", (session['user_id'],))
    if c.fetchone()['role'] != 'admin':
        conn.close()
        return jsonify({"success": False}), 403
    c.execute("SELECT user_id, payout_amount FROM orders WHERE id=?", (oid,))
    order = c.fetchone()
    if not order:
        conn.close()
        return jsonify({"success": False}), 404
    if action == 'approve':
        c.execute("UPDATE orders SET status='Approved', note='Verified' WHERE id=?", (oid,))
        c.execute("UPDATE users SET wallet_balance = wallet_balance + ? WHERE id=?", (order['payout_amount'], order['user_id']))
    elif action == 'reject':
        c.execute("UPDATE orders SET status='Rejected', note='Invalid card' WHERE id=?", (oid,))
    elif action == 'btc':
        btc = order['payout_amount'] / 95000000
        c.execute("UPDATE users SET wallet_balance = wallet_balance - ?, btc_balance = btc_balance + ? WHERE id=?",
                  (order['payout_amount'], btc, order['user_id']))
        c.execute("UPDATE orders SET status='Converted to BTC' WHERE id=?", (oid,))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({"success": True})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=False)
