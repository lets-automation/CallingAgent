import sqlite3
import json
import logging
from datetime import datetime
from contextlib import contextmanager

DB_PATH = "bag_store.db"
logger = logging.getLogger(__name__)


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                phone TEXT UNIQUE NOT NULL,
                called_today INTEGER DEFAULT 0,
                last_called_at TEXT,
                status TEXT DEFAULT 'pending',
                created_at TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                appointment_date TEXT NOT NULL,
                appointment_time TEXT NOT NULL,
                notes TEXT,
                sms_sent INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS call_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                call_sid TEXT UNIQUE,
                customer_phone TEXT,
                direction TEXT,
                status TEXT,
                duration INTEGER,
                outcome TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS call_sessions (
                call_sid TEXT PRIMARY KEY,
                customer_phone TEXT,
                conversation_history TEXT DEFAULT '[]',
                used_sentences TEXT DEFAULT '[]',
                stage TEXT DEFAULT 'greeting',
                silence_count INTEGER DEFAULT 0,
                customer_name TEXT,
                appointment_date TEXT,
                appointment_time TEXT,
                appt_step TEXT DEFAULT 'ask_name',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                brand TEXT NOT NULL,
                name_gujarati TEXT NOT NULL,
                price INTEGER NOT NULL,
                stock_qty INTEGER DEFAULT 10,
                is_available INTEGER DEFAULT 1,
                discount_percent INTEGER DEFAULT 0,
                offer_text TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );
        """)
        # Migrations — safe to run on existing databases
        for col, definition in [
            ("silence_count", "INTEGER DEFAULT 0"),
            ("appt_step",     "TEXT DEFAULT 'ask_name'"),
        ]:
            try:
                conn.execute(f"ALTER TABLE call_sessions ADD COLUMN {col} {definition}")
                logger.info(f"DB migration: added {col} column.")
            except Exception:
                pass  # Already exists — fine
    logger.info("Database initialized.")


def add_customer(phone, name=None):
    with get_db() as conn:
        conn.execute("INSERT OR IGNORE INTO customers (phone, name) VALUES (?, ?)", (phone, name))


def get_customers_to_call(limit=100):
    today = datetime.now().strftime("%Y-%m-%d")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM customers
            WHERE called_today = 0 OR last_called_at IS NULL OR last_called_at < ?
            ORDER BY id ASC LIMIT ?
        """, (today, limit)).fetchall()
    return [dict(r) for r in rows]


def mark_customer_called(phone, outcome="called"):
    with get_db() as conn:
        conn.execute("""
            UPDATE customers SET called_today=1, last_called_at=datetime('now'), status=?
            WHERE phone=?
        """, (outcome, phone))


def save_appointment(customer_name, customer_phone, appointment_date, appointment_time, notes=None):
    with get_db() as conn:
        cursor = conn.execute("""
            INSERT INTO appointments (customer_name, customer_phone, appointment_date, appointment_time, notes)
            VALUES (?, ?, ?, ?, ?)
        """, (customer_name, customer_phone, appointment_date, appointment_time, notes))
        return cursor.lastrowid


def get_appointments(date=None):
    with get_db() as conn:
        if date:
            rows = conn.execute(
                "SELECT * FROM appointments WHERE appointment_date=? ORDER BY appointment_time", (date,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM appointments ORDER BY appointment_date, appointment_time"
            ).fetchall()
    return [dict(r) for r in rows]


def log_call(call_sid, customer_phone, direction, status):
    with get_db() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO call_logs (call_sid, customer_phone, direction, status)
            VALUES (?, ?, ?, ?)
        """, (call_sid, customer_phone, direction, status))


def update_call_log(call_sid, status=None, duration=None, outcome=None):
    with get_db() as conn:
        conn.execute("""
            UPDATE call_logs SET status=COALESCE(?,status), duration=COALESCE(?,duration),
            outcome=COALESCE(?,outcome) WHERE call_sid=?
        """, (status, duration, outcome, call_sid))


def create_session(call_sid, customer_phone):
    with get_db() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO call_sessions (call_sid, customer_phone, silence_count)
            VALUES (?, ?, 0)
        """, (call_sid, customer_phone))


def get_session(call_sid):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM call_sessions WHERE call_sid=?", (call_sid,)).fetchone()
    if not row:
        return None
    session = dict(row)
    session["conversation_history"] = json.loads(session["conversation_history"])
    session["used_sentences"] = json.loads(session["used_sentences"])
    return session


def update_session(call_sid, **kwargs):
    if not kwargs:
        return
    serialized = {k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in kwargs.items()}
    set_clause = ", ".join(f"{k}=?" for k in serialized)
    values = list(serialized.values()) + [call_sid]
    with get_db() as conn:
        conn.execute(
            f"UPDATE call_sessions SET {set_clause}, updated_at=datetime('now') WHERE call_sid=?",
            values
        )


def delete_session(call_sid):
    with get_db() as conn:
        conn.execute("DELETE FROM call_sessions WHERE call_sid=?", (call_sid,))


# ── Products ──────────────────────────────────────────────────────────────────

def seed_default_products():
    """Add default bag products if products table is empty."""
    existing = get_all_products()
    if existing:
        return  # Already seeded
    defaults = [
        ("school",  "સ્કૂલ બૅગ",   "વાઈલ્ડક્રાફ્ટ",       700,  "૧૦% ડિસ્કાઉન્ટ"),
        ("school",  "સ્કૂલ બૅગ",   "સ્કાઈબૅગ્સ",           650,  "૧૦% ડિસ્કાઉન્ટ"),
        ("school",  "સ્કૂલ બૅગ",   "સફારી",               600,  "૧૦% ડિસ્કાઉન્ટ"),
        ("college", "કૉલેજ બૅગ",   "વાઈલ્ડક્રાફ્ટ",      1200,  "ફ્રી વૉટર બૉટલ"),
        ("college", "કૉલેજ બૅગ",   "અમેરિકન ટૂરિસ્ટર",   1400,  "ફ્રી વૉટર બૉટલ"),
        ("college", "કૉલેજ બૅગ",   "સફારી",              1100,  None),
        ("travel",  "ટ્રાવેલ બૅગ",  "સફારી",              2500,  "ફ્રી ડિલિવરી"),
        ("travel",  "ટ્રાવેલ બૅગ",  "વી.આઈ.પી.",          2700,  "ફ્રી ડિલિવરી"),
        ("travel",  "ટ્રાવેલ બૅગ",  "સ્કાઈબૅગ્સ",         2300,  None),
        ("laptop",  "લૅપટૉપ બૅગ",  "એચ.પી.",             1500,  "ફ્રી ડિલિવરી"),
        ("laptop",  "લૅપટૉપ બૅગ",  "ડૅલ",               1700,  "ફ્રી ડિલિવરી"),
        ("laptop",  "લૅપટૉપ બૅગ",  "સ્કાઈબૅગ્સ",         1400,  None),
        ("hand",    "હૅન્ડ બૅગ",   "લૅવી",                900,  "૧૦% ડિસ્કાઉન્ટ"),
        ("hand",    "હૅન્ડ બૅગ",   "બૅગિટ",               850,  None),
        ("hand",    "હૅન્ડ બૅગ",   "કૅપ્રેઝ",            1200,  None),
        ("back",    "બૅકપૅક",      "વાઈલ્ડક્રાફ્ટ",      1000,  "ફ્રી ડિલિવરી"),
        ("back",    "બૅકપૅક",      "સ્કાઈબૅગ્સ",          950,  None),
        ("back",    "બૅકપૅક",      "પ્યુમા",             1300,  None),
    ]
    for cat, name, brand, price, offer in defaults:
        add_product(cat, name, brand, price, offer)
    logger.info(f"Seeded {len(defaults)} default products")

# ── Products ──────────────────────────────────────────────────────────────────

def seed_products():
    """Insert default products if table is empty."""
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count > 0:
            return  # Already seeded

        default_products = [
            # category, brand, name_gujarati, price, stock_qty, is_available, discount_percent, offer_text
            ("school",  "Wildcraft",          "વાઈલ્ડક્રાફ્ટ સ્કૂલ બૅગ",  700,  20, 1, 10, "૧૦% ડિસ્કાઉન્ટ"),
            ("school",  "Skybags",            "સ્કાઈબૅગ્સ સ્કૂલ બૅગ",     650,  15, 1, 10, "૧૦% ડિસ્કાઉન્ટ"),
            ("school",  "Safari",             "સફારી સ્કૂલ બૅગ",          600,  12, 1,  0, ""),
            ("college", "Wildcraft",          "વાઈલ્ડક્રાફ્ટ કૉલેજ બૅગ", 1200,  8, 1,  0, "ફ્રી વૉટર બૉટલ"),
            ("college", "American Tourister", "અમેરિકન ટૂરિસ્ટર",        1400,  6, 1,  0, "ફ્રી વૉટર બૉટલ"),
            ("college", "Safari",             "સફારી કૉલેજ બૅગ",         1100,  5, 1,  0, "ફ્રી વૉટર બૉટલ"),
            ("travel",  "Safari",             "સફારી ટ્રાવેલ બૅગ",        2500,  4, 1,  0, "ફ્રી ડિલિવરી"),
            ("travel",  "VIP",               "વી.આઈ.પી. ટ્રાવેલ બૅગ",    2700,  3, 1,  0, "ફ્રી ડિલિવરી"),
            ("travel",  "Skybags",           "સ્કાઈબૅગ્સ ટ્રાવેલ બૅગ",   2300,  5, 1,  0, "ફ્રી ડિલિવરી"),
            ("laptop",  "HP",                "એચ.પી. લૅપટૉપ બૅગ",        1500,  7, 1,  0, "ફ્રી ડિલિવરી"),
            ("laptop",  "Dell",              "ડૅલ લૅપટૉપ બૅગ",           1700,  6, 1,  0, "ફ્રી ડિલિવરી"),
            ("laptop",  "Skybags",           "સ્કાઈબૅગ્સ લૅપટૉપ બૅગ",   1400,  9, 1,  0, "ફ્રી ડિલિવરી"),
            ("hand",    "Lavie",             "લૅવી હૅન્ડ બૅગ",            900,  8, 1,  5, ""),
            ("hand",    "Baggit",            "બૅગિટ હૅન્ડ બૅગ",           850, 10, 1,  5, ""),
            ("hand",    "Caprese",           "કૅપ્રેઝ હૅન્ડ બૅગ",         1200,  4, 1,  0, ""),
            ("back",    "Wildcraft",         "વાઈલ્ડક્રાફ્ટ બૅકપૅક",     1000,  6, 1,  0, "ફ્રી ડિલિવરી"),
            ("back",    "Skybags",           "સ્કાઈબૅગ્સ બૅકપૅક",         950,  8, 1,  0, "ફ્રી ડિલિવરી"),
            ("back",    "Puma",              "પ્યુમા બૅકપૅક",             1300,  3, 1,  0, "ફ્રી ડિલિવરી"),
        ]
        conn.executemany("""
            INSERT INTO products (category,brand,name_gujarati,price,stock_qty,is_available,discount_percent,offer_text)
            VALUES (?,?,?,?,?,?,?,?)
        """, default_products)
        logger.info(f"Seeded {len(default_products)} default products.")


def get_products_by_category(category):
    """Return available products for a category, ordered by price."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM products
            WHERE category=? AND is_available=1 AND stock_qty > 0
            ORDER BY price ASC
        """, (category,)).fetchall()
    return [dict(r) for r in rows]


def get_available_categories():
    """Return list of categories that have at least 1 available product."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT DISTINCT category FROM products
            WHERE is_available=1 AND stock_qty > 0
        """).fetchall()
    return [r[0] for r in rows]


def get_all_products():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM products ORDER BY category, price ASC").fetchall()
    return [dict(r) for r in rows]


def update_product(product_id, **kwargs):
    if not kwargs: return
    kwargs['updated_at'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    set_clause = ", ".join(f"{k}=?" for k in kwargs)
    values = list(kwargs.values()) + [product_id]
    with get_db() as conn:
        conn.execute(f"UPDATE products SET {set_clause} WHERE id=?", values)


def delete_product(product_id):
    with get_db() as conn:
        conn.execute("DELETE FROM products WHERE id=?", (product_id,))


def add_product(category, brand, name_gujarati, price, stock_qty=10,
                is_available=1, discount_percent=0, offer_text=""):
    with get_db() as conn:
        cursor = conn.execute("""
            INSERT INTO products (category,brand,name_gujarati,price,stock_qty,
                                  is_available,discount_percent,offer_text)
            VALUES (?,?,?,?,?,?,?,?)
        """, (category, brand, name_gujarati, price, stock_qty,
              is_available, discount_percent, offer_text))
        return cursor.lastrowid