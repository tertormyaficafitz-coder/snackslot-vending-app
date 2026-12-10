"""
database.py
Lightweight SQLite data access layer for the vending app.
No ORM dependency, keeps the app easy to deploy anywhere Python runs.
"""
import sqlite3
import os
import json
from contextlib import contextmanager
from datetime import datetime

DB_PATH = os.environ.get("VENDING_DB_PATH", os.path.join(os.path.dirname(__file__), "vending.db"))

SLOT_LETTERS = "ABCDEFGH"


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(seed=True):
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slot_code TEXT UNIQUE,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                price REAL NOT NULL,
                category TEXT NOT NULL,
                emoji TEXT DEFAULT '🍽️',
                image_filename TEXT DEFAULT '',
                stock INTEGER NOT NULL DEFAULT 0,
                is_available INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_code TEXT UNIQUE,
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                items_json TEXT NOT NULL,
                total REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                payment_method TEXT NOT NULL DEFAULT 'pay_at_pickup',
                payment_status TEXT NOT NULL DEFAULT 'pay_at_pickup',
                mpesa_checkout_request_id TEXT DEFAULT '',
                mpesa_receipt TEXT DEFAULT '',
                created_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT ''
            );
            """
        )
        _run_migrations(conn)

        if seed:
            count = conn.execute("SELECT COUNT(*) c FROM products").fetchone()["c"]
            if count == 0:
                seed_products(conn)


def _run_migrations(conn):
    """Add columns to older databases. Safe to run at every startup."""
    def existing_columns(table):
        return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}

    product_cols = existing_columns("products")
    if "image_filename" not in product_cols:
        conn.execute("ALTER TABLE products ADD COLUMN image_filename TEXT DEFAULT ''")

    order_cols = existing_columns("orders")
    migrations = {
        "email": "ALTER TABLE orders ADD COLUMN email TEXT DEFAULT ''",
        "payment_method": "ALTER TABLE orders ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'pay_at_pickup'",
        "payment_status": "ALTER TABLE orders ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'pay_at_pickup'",
        "mpesa_checkout_request_id": "ALTER TABLE orders ADD COLUMN mpesa_checkout_request_id TEXT DEFAULT ''",
        "mpesa_receipt": "ALTER TABLE orders ADD COLUMN mpesa_receipt TEXT DEFAULT ''",
    }
    for col, statement in migrations.items():
        if col not in order_cols:
            conn.execute(statement)

    admin_user_cols = existing_columns("admin_users")
    admin_user_migrations = {
        "permissions": """ALTER TABLE admin_users ADD COLUMN permissions TEXT NOT NULL
                          DEFAULT '["orders","menu"]'""",
        "is_active": "ALTER TABLE admin_users ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1",
    }
    for col, statement in admin_user_migrations.items():
        if col not in admin_user_cols:
            conn.execute(statement)
    conn.execute(
        """UPDATE admin_users SET permissions = '["orders","menu"]'
           WHERE permissions = '[]'"""
    )


def _admin_user_from_row(row):
    if not row:
        return None
    user = dict(row)
    user["permissions"] = json.loads(user["permissions"])
    user["is_active"] = bool(user["is_active"])
    return user


def list_admin_users():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, username, permissions, is_active FROM admin_users ORDER BY username"
        ).fetchall()
        return [_admin_user_from_row(row) for row in rows]


def get_admin_user(user_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM admin_users WHERE id = ?", (user_id,)).fetchone()
        return _admin_user_from_row(row)


def get_admin_user_by_username(username):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM admin_users WHERE username = ?", (username,)
        ).fetchone()
        return _admin_user_from_row(row)


def create_admin_user(username, password_hash, permissions):
    with get_conn() as conn:
        cursor = conn.execute(
            """INSERT INTO admin_users (username, password_hash, permissions)
               VALUES (?, ?, ?)""",
            (username, password_hash, json.dumps(permissions)),
        )
        user_id = cursor.lastrowid
    return get_admin_user(user_id)


def update_admin_user(user_id, updates):
    fields, params = [], []
    for key in ("username", "password_hash", "permissions", "is_active"):
        if key not in updates:
            continue
        value = updates[key]
        if key == "permissions":
            value = json.dumps(value)
        elif key == "is_active":
            value = 1 if value else 0
        fields.append(f"{key} = ?")
        params.append(value)
    if fields:
        params.append(user_id)
        with get_conn() as conn:
            conn.execute(
                f"UPDATE admin_users SET {', '.join(fields)} WHERE id = ?", params
            )
    return get_admin_user(user_id)


def delete_admin_user(user_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM admin_users WHERE id = ?", (user_id,))


def get_setting(key, default=""):
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key, value):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO app_settings (key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, value),
        )


def _next_slot_code(conn, category_index):
    letter = SLOT_LETTERS[category_index % len(SLOT_LETTERS)]
    existing = conn.execute(
        "SELECT slot_code FROM products WHERE slot_code LIKE ?", (f"{letter}%",)
    ).fetchall()
    numbers = []
    for row in existing:
        try:
            numbers.append(int(row["slot_code"][1:]))
        except (ValueError, IndexError):
            pass
    next_num = max(numbers, default=0) + 1
    return f"{letter}{next_num}"


def seed_products(conn):
    demo = [
        ("Loaded Nachos", "Crispy tortilla chips, cheese sauce, jalapeños, salsa", 6.50, "Snacks", "🌮", 18),
        ("Golden Fries", "Hand-cut fries, sea salt, side of aioli", 4.00, "Snacks", "🍟", 25),
        ("Soft Pretzel", "Warm pretzel with mustard dip", 3.50, "Snacks", "🥨", 14),
        ("Classic Burger", "Beef patty, cheddar, lettuce, house sauce", 8.90, "Meals", "🍔", 12),
        ("Veggie Wrap", "Grilled veggies, hummus, whole wheat wrap", 7.20, "Meals", "🌯", 10),
        ("Chicken Rice Bowl", "Grilled chicken, jasmine rice, teriyaki glaze", 9.50, "Meals", "🍱", 15),
        ("Iced Berry Tea", "Cold brewed hibiscus tea, mixed berries", 3.75, "Drinks", "🧋", 30),
        ("Sparkling Citrus", "Sparkling water, orange & lime", 2.80, "Drinks", "🥤", 40),
        ("Cold Brew Coffee", "Slow-steeped cold brew over ice", 3.90, "Drinks", "☕", 22),
        ("Choco Lava Cake", "Warm chocolate cake, molten center", 5.20, "Desserts", "🍫", 16),
        ("Berry Cheesecake", "Creamy cheesecake, mixed berry compote", 5.80, "Desserts", "🍰", 12),
        ("Mango Sorbet Cup", "Dairy-free mango sorbet", 4.30, "Desserts", "🍧", 20),
    ]
    category_order = {}
    for name, desc, price, category, emoji, stock in demo:
        idx = category_order.setdefault(category, len(category_order))
        slot_code = _next_slot_code(conn, idx)
        conn.execute(
            """INSERT INTO products (slot_code, name, description, price, category, emoji, stock, is_available)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (slot_code, name, desc, price, category, emoji, stock),
        )


# ---------- Products ----------

def list_products(category=None, only_available=False):
    with get_conn() as conn:
        query = "SELECT * FROM products"
        clauses, params = [], []
        if category and category.lower() != "all":
            clauses.append("category = ?")
            params.append(category)
        if only_available:
            clauses.append("is_available = 1 AND stock > 0")
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY category, slot_code"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_product(product_id):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        return dict(row) if row else None


def create_product(data):
    with get_conn() as conn:
        categories = [r["category"] for r in conn.execute("SELECT DISTINCT category FROM products").fetchall()]
        category = data["category"]
        idx = categories.index(category) if category in categories else len(categories)
        slot_code = data.get("slot_code") or _next_slot_code(conn, idx)
        cur = conn.execute(
            """INSERT INTO products (slot_code, name, description, price, category, emoji, image_filename, stock, is_available)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                slot_code,
                data["name"],
                data.get("description", ""),
                float(data["price"]),
                category,
                data.get("emoji", "🍽️"),
                data.get("image_filename", ""),
                int(data.get("stock", 0)),
                1 if data.get("is_available", True) else 0,
            ),
        )
        row = conn.execute("SELECT * FROM products WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row) if row else None


def update_product(product_id, data):
    fields, params = [], []
    for key in ("slot_code", "name", "description", "price", "category", "emoji", "image_filename", "stock", "is_available"):
        if key in data:
            fields.append(f"{key} = ?")
            value = data[key]
            if key == "is_available":
                value = 1 if value else 0
            params.append(value)
    if not fields:
        return get_product(product_id)
    params.append(product_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE products SET {', '.join(fields)} WHERE id = ?", params)
    return get_product(product_id)


def delete_product(product_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))


def decrement_stock(items):
    """items: list of {product_id, quantity}"""
    with get_conn() as conn:
        for item in items:
            conn.execute(
                "UPDATE products SET stock = MAX(stock - ?, 0) WHERE id = ?",
                (item["quantity"], item["product_id"]),
            )


# ---------- Orders ----------

def _generate_order_code(conn):
    today = datetime.now().strftime("%y%m%d")
    count = conn.execute(
        "SELECT COUNT(*) c FROM orders WHERE order_code LIKE ?", (f"VM{today}%",)
    ).fetchone()["c"]
    return f"VM{today}{count + 1:03d}"


def create_order(customer_name, phone, notes, items, total, email="", payment_method="pay_at_pickup"):
    payment_status = "awaiting_payment" if payment_method == "mpesa" else "pay_at_pickup"
    with get_conn() as conn:
        order_code = _generate_order_code(conn)
        cur = conn.execute(
            """INSERT INTO orders (order_code, customer_name, phone, email, notes, items_json, total,
                                    status, payment_method, payment_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (order_code, customer_name, phone, email, notes, json.dumps(items), total, payment_method, payment_status),
        )
        order_id = cur.lastrowid
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        order = dict(row)
        order["items"] = json.loads(order.pop("items_json"))
        return order


def set_mpesa_checkout_id(order_id, checkout_request_id):
    with get_conn() as conn:
        conn.execute(
            "UPDATE orders SET mpesa_checkout_request_id = ? WHERE id = ?",
            (checkout_request_id, order_id),
        )
    return get_order(order_id=order_id)


def update_payment_status(order_id=None, checkout_request_id=None, payment_status=None, mpesa_receipt=None):
    """Update payment status by order id or by the M-Pesa checkout_request_id (used from the callback,
    which only knows the checkout_request_id it was given at STK push time)."""
    with get_conn() as conn:
        if order_id is None and checkout_request_id is not None:
            row = conn.execute(
                "SELECT id FROM orders WHERE mpesa_checkout_request_id = ?", (checkout_request_id,)
            ).fetchone()
            if not row:
                return None
            order_id = row["id"]
        if order_id is None:
            return None

        fields, params = [], []
        if payment_status is not None:
            fields.append("payment_status = ?")
            params.append(payment_status)
        if mpesa_receipt is not None:
            fields.append("mpesa_receipt = ?")
            params.append(mpesa_receipt)
        if not fields:
            return get_order(order_id=order_id)
        params.append(order_id)
        conn.execute(f"UPDATE orders SET {', '.join(fields)} WHERE id = ?", params)
    return get_order(order_id=order_id)


def list_orders(status=None, limit=200):
    with get_conn() as conn:
        query = "SELECT * FROM orders"
        params = []
        if status and status.lower() != "all":
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(query, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["items"] = json.loads(d.pop("items_json"))
            out.append(d)
        return out


def get_order(order_id=None, order_code=None):
    with get_conn() as conn:
        if order_id is not None:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM orders WHERE order_code = ?", (order_code,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["items"] = json.loads(d.pop("items_json"))
        return d


def update_order_status(order_id, status):
    with get_conn() as conn:
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
    return get_order(order_id=order_id)


def order_stats():
    with get_conn() as conn:
        today = datetime.now().strftime("%Y-%m-%d")
        total_today = conn.execute(
            "SELECT COUNT(*) c, COALESCE(SUM(total),0) s FROM orders WHERE created_at LIKE ?",
            (f"{today}%",),
        ).fetchone()
        pending = conn.execute("SELECT COUNT(*) c FROM orders WHERE status = 'pending'").fetchone()["c"]
        preparing = conn.execute("SELECT COUNT(*) c FROM orders WHERE status = 'preparing'").fetchone()["c"]
        low_stock = conn.execute("SELECT COUNT(*) c FROM products WHERE stock <= 5").fetchone()["c"]
        return {
            "orders_today": total_today["c"],
            "revenue_today": round(total_today["s"], 2),
            "pending": pending,
            "preparing": preparing,
            "low_stock": low_stock,
        }
