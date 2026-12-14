"""
database.py - everything to do with the SQLite database.

  * SCHEMA          : the 4 tables (users, suppliers, products, transactions)
  * get_connection(): opens a connection to inventory.db
  * init_db()       : creates the tables, and fills sample data on the first run
"""
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

# inventory.db lives next to this file (it is created automatically).
DB_PATH = Path(__file__).resolve().parent / "inventory.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,                       -- never store plain passwords
    role          TEXT NOT NULL CHECK (role IN ('admin', 'staff')),
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS suppliers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    contact_person TEXT,
    phone          TEXT,
    email          TEXT,
    address        TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS products (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sku           TEXT    NOT NULL UNIQUE COLLATE NOCASE,   -- e.g. P001
    name          TEXT    NOT NULL,
    category      TEXT    NOT NULL DEFAULT 'General',
    supplier_id   INTEGER REFERENCES suppliers(id) ON DELETE SET NULL,
    cost_price    REAL    NOT NULL DEFAULT 0 CHECK (cost_price >= 0),
    selling_price REAL    NOT NULL DEFAULT 0 CHECK (selling_price >= 0),
    quantity      INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    min_stock     INTEGER NOT NULL DEFAULT 0 CHECK (min_stock >= 0),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Every stock movement is recorded here (the "stock register").
CREATE TABLE IF NOT EXISTS transactions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    type       TEXT    NOT NULL CHECK (type IN ('IN', 'OUT')),
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    note       TEXT,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_tx_product ON transactions(product_id);
CREATE INDEX IF NOT EXISTS idx_tx_created ON transactions(created_at);
"""


def get_connection():
    """Open a connection. Rows behave like dicts: row["name"]."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite needs this to enforce REFERENCES
    return conn


def init_db():
    """Create tables if missing. On the very first run, add sample data."""
    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            _seed(conn)
        conn.commit()
    finally:
        conn.close()


# --------------------------------------------------------------------------
# Sample data (only inserted once, when the database is brand new)
# --------------------------------------------------------------------------
SAMPLE_SUPPLIERS = [
    ("ABC Traders", "Ramesh Gupta", "9876543210", "abc.traders@example.com", "12 Market Road, Pune"),
    ("XYZ Enterprises", "Priya Nair", "9876543211", "sales@xyz-enterprises.example.com", "45 MG Road, Mumbai"),
    ("Shree Office Supplies", "Anil Deshmukh", "9876543212", "shree.office@example.com", "7 Station Road, Nashik"),
]

# sku, name, category, supplier index, cost, selling, min_stock, opening qty, final qty
SAMPLE_PRODUCTS = [
    ("P001", "Notebook A4 (200 pages)", "Notebooks", 0, 40, 55, 20, 150, 96),
    ("P002", "Notebook A5 (100 pages)", "Notebooks", 0, 22, 30, 20, 120, 74),
    ("P003", "Spiral Register", "Notebooks", 0, 60, 85, 10, 40, 23),
    ("P004", "Blue Ball Pen", "Pens", 1, 6, 10, 50, 400, 212),
    ("P005", "Black Gel Pen", "Pens", 1, 9, 15, 40, 200, 118),
    ("P006", "Red Ball Pen", "Pens", 1, 6, 10, 30, 80, 0),
    ("P007", "HB Pencil (Pack of 10)", "Pencils", 2, 30, 45, 10, 60, 27),
    ("P008", "Eraser", "Pencils", 2, 3, 5, 25, 150, 64),
    ("P009", "Sharpener", "Pencils", 2, 4, 8, 20, 60, 6),
    ("P010", "Permanent Marker", "Markers", 1, 22, 30, 15, 50, 31),
    ("P011", "Whiteboard Marker", "Markers", 1, 25, 35, 15, 40, 4),
    ("P012", "Highlighter (Set of 5)", "Markers", 1, 60, 90, 5, 25, 14),
    ("P013", "Clear File Folder", "Files & Folders", 0, 12, 20, 15, 100, 58),
    ("P014", "Box File", "Files & Folders", 0, 70, 110, 5, 20, 3),
    ("P015", "Glue Stick", "Office Supplies", 2, 15, 25, 10, 50, 22),
    ("P016", "Stapler", "Office Supplies", 2, 90, 140, 5, 15, 9),
]


def _stamp(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _split(total, rng, max_parts=5):
    """Split a number into a few random positive parts that add up to it."""
    if total <= 0:
        return []
    k = min(max_parts, total)
    cuts = sorted(rng.sample(range(1, total), k - 1)) if k > 1 else []
    points = [0] + cuts + [total]
    return [b - a for a, b in zip(points, points[1:])]


def _seed(conn):
    admin_id = conn.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ("admin", generate_password_hash("admin123"), "admin"),
    ).lastrowid
    staff_id = conn.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ("staff", generate_password_hash("staff123"), "staff"),
    ).lastrowid

    supplier_ids = [
        conn.execute(
            "INSERT INTO suppliers (name, contact_person, phone, email, address) VALUES (?, ?, ?, ?, ?)",
            s,
        ).lastrowid
        for s in SAMPLE_SUPPLIERS
    ]

    rng = random.Random(7)  # fixed seed -> same sample data every time
    now = datetime.now()
    start = now - timedelta(days=30)
    notes = ["Counter sale", "Sold", "School order", "Bulk sale", "Sold"]

    for sku, name, cat, sup, cost, sell, minimum, opening, final in SAMPLE_PRODUCTS:
        pid = conn.execute(
            """INSERT INTO products (sku, name, category, supplier_id, cost_price,
                                     selling_price, quantity, min_stock, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (sku, name, cat, supplier_ids[sup], cost, sell, final, minimum, _stamp(start)),
        ).lastrowid
        conn.execute(
            "INSERT INTO transactions (product_id, type, quantity, note, user_id, created_at) VALUES (?, 'IN', ?, ?, ?, ?)",
            (pid, opening, "Opening stock", admin_id, _stamp(start)),
        )
        parts = _split(opening - final, rng)
        days = sorted(rng.sample(range(1, 29), len(parts)), reverse=True)
        for qty, d in zip(parts, days):
            when = now - timedelta(days=d, hours=rng.randint(0, 8), minutes=rng.randint(0, 59))
            conn.execute(
                "INSERT INTO transactions (product_id, type, quantity, note, user_id, created_at) VALUES (?, 'OUT', ?, ?, ?, ?)",
                (pid, qty, rng.choice(notes), staff_id, _stamp(when)),
            )
