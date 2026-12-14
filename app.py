"""
app.py - the Flask web application (the "backend").

Run:   venv\\Scripts\\python app.py      then open  http://127.0.0.1:5000

Each @app.route(...) function handles one URL. It reads the request,
talks to the database, and returns an HTML page (rendered from templates/).
"""
import math
import os
import sqlite3
from functools import wraps
from pathlib import Path

from flask import Flask, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import database

BASE_DIR = Path(__file__).resolve().parent


def load_secret_key():
    """Flask signs the login cookie with this key. Created once, then reused."""
    key_file = BASE_DIR / ".secret_key"
    if not key_file.exists():
        key_file.write_text(os.urandom(32).hex())
    return key_file.read_text().strip()


app = Flask(__name__)
app.secret_key = load_secret_key()


# ==========================================================================
# Database connection: one per request, closed automatically afterwards
# ==========================================================================
def get_db():
    if "db" not in g:
        g.db = database.get_connection()
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ==========================================================================
# Login & permissions
# ==========================================================================
@app.before_request
def load_logged_in_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if g.user is None:  # user was deleted
            session.clear()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        if g.user["role"] != "admin":
            flash("Only an admin can do that.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Wrong username or password.", "error")
            return render_template("login.html", username=username)
        session.clear()
        session["user_id"] = user["id"]
        nxt = request.args.get("next", "")
        # only allow redirects inside this site
        if nxt.startswith("/") and not nxt.startswith("//"):
            return redirect(nxt)
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# ==========================================================================
# Small helpers
# ==========================================================================
@app.template_filter("inr")
def format_inr(value):
    return f"₹{(value or 0):,.2f}"


def parse_int(value, label, errors, minimum=0):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        errors.append(f"{label} must be a whole number.")
        return None
    if number < minimum:
        errors.append(f"{label} must be at least {minimum}.")
        return None
    return number


def parse_money(value, label, errors):
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        errors.append(f"{label} must be a number.")
        return None
    if not math.isfinite(number) or number < 0:
        errors.append(f"{label} must be 0 or more.")
        return None
    return round(number, 2)


def record_transaction(db, product_id, tx_type, qty, note):
    """
    Move stock IN or OUT and write it to the transactions table.
    Returns False (and changes nothing) if there isn't enough stock for an OUT.
    The caller must call db.commit().
    """
    if tx_type == "IN":
        db.execute("UPDATE products SET quantity = quantity + ? WHERE id = ?", (qty, product_id))
    else:
        # The "AND quantity >= ?" makes the check and the update one single step.
        cur = db.execute(
            "UPDATE products SET quantity = quantity - ? WHERE id = ? AND quantity >= ?",
            (qty, product_id, qty),
        )
        if cur.rowcount == 0:
            return False
    db.execute(
        "INSERT INTO transactions (product_id, type, quantity, note, user_id) VALUES (?, ?, ?, ?, ?)",
        (product_id, tx_type, qty, note, g.user["id"]),
    )
    return True


def all_suppliers():
    return get_db().execute("SELECT id, name FROM suppliers ORDER BY name").fetchall()


def all_categories():
    rows = get_db().execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
    return [r["category"] for r in rows]


# ==========================================================================
# Dashboard
# ==========================================================================
@app.route("/")
@login_required
def dashboard():
    db = get_db()
    stats = db.execute(
        """SELECT COUNT(*)                                           AS products,
                  COALESCE(SUM(quantity), 0)                         AS units,
                  COALESCE(SUM(quantity * cost_price), 0)            AS cost_value,
                  COALESCE(SUM(quantity * selling_price), 0)         AS sale_value,
                  COALESCE(SUM(quantity <= min_stock), 0)            AS low,
                  COALESCE(SUM(quantity = 0), 0)                     AS out_of_stock
           FROM products"""
    ).fetchone()
    supplier_count = db.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
    recent = db.execute(
        """SELECT t.*, p.name AS product_name, p.sku, u.username
           FROM transactions t
           JOIN products p ON p.id = t.product_id
           LEFT JOIN users u ON u.id = t.user_id
           ORDER BY t.created_at DESC, t.id DESC LIMIT 8"""
    ).fetchall()
    low_items = db.execute(
        """SELECT * FROM products WHERE quantity <= min_stock
           ORDER BY quantity ASC, name LIMIT 6"""
    ).fetchall()
    top_movers = db.execute(
        """SELECT p.id, p.name, p.sku, SUM(t.quantity) AS moved
           FROM transactions t JOIN products p ON p.id = t.product_id
           WHERE t.type = 'OUT' AND t.created_at >= datetime('now', 'localtime', '-30 days')
           GROUP BY p.id ORDER BY moved DESC LIMIT 5"""
    ).fetchall()
    return render_template(
        "dashboard.html", stats=stats, supplier_count=supplier_count,
        recent=recent, low_items=low_items, top_movers=top_movers,
    )


# ==========================================================================
# Products
# ==========================================================================
PRODUCT_SORTS = {
    "name": "p.name COLLATE NOCASE",
    "sku": "p.sku",
    "qty_asc": "p.quantity ASC",
    "qty_desc": "p.quantity DESC",
    "category": "p.category, p.name",
    "price": "p.selling_price DESC",
}


@app.route("/products")
@login_required
def products_list():
    f = {
        "q": request.args.get("q", "").strip(),
        "category": request.args.get("category", ""),
        "supplier": request.args.get("supplier", ""),
        "status": request.args.get("status", ""),
        "sort": request.args.get("sort", "name"),
    }
    sql = """SELECT p.*, s.name AS supplier_name
             FROM products p LEFT JOIN suppliers s ON s.id = p.supplier_id
             WHERE 1 = 1"""
    params = []
    if f["q"]:
        sql += " AND (p.name LIKE ? OR p.sku LIKE ? OR p.category LIKE ?)"
        params += [f"%{f['q']}%"] * 3
    if f["category"]:
        sql += " AND p.category = ?"
        params.append(f["category"])
    if f["supplier"] == "none":
        sql += " AND p.supplier_id IS NULL"
    elif f["supplier"].isdigit():
        sql += " AND p.supplier_id = ?"
        params.append(int(f["supplier"]))
    if f["status"] == "ok":
        sql += " AND p.quantity > p.min_stock"
    elif f["status"] == "low":
        sql += " AND p.quantity > 0 AND p.quantity <= p.min_stock"
    elif f["status"] == "out":
        sql += " AND p.quantity = 0"
    sql += " ORDER BY " + PRODUCT_SORTS.get(f["sort"], PRODUCT_SORTS["name"])

    products = get_db().execute(sql, params).fetchall()
    return render_template(
        "products.html", products=products, f=f,
        categories=all_categories(), suppliers=all_suppliers(),
    )


def next_sku():
    rows = get_db().execute("SELECT sku FROM products WHERE sku LIKE 'P%'").fetchall()
    numbers = [int(r["sku"][1:]) for r in rows if r["sku"][1:].isdigit()]
    return f"P{max(numbers, default=0) + 1:03d}"


def read_product_form(is_new):
    """Read + validate the product form. Returns (data, errors)."""
    form = request.form
    errors = []
    data = {
        "sku": form.get("sku", "").strip().upper(),
        "name": form.get("name", "").strip(),
        "category": form.get("category", "").strip() or "General",
        "supplier_id": None,
    }
    if not data["sku"]:
        errors.append("SKU is required.")
    if not data["name"]:
        errors.append("Product name is required.")

    supplier = form.get("supplier_id", "")
    if supplier:
        if supplier.isdigit() and get_db().execute(
            "SELECT 1 FROM suppliers WHERE id = ?", (int(supplier),)
        ).fetchone():
            data["supplier_id"] = int(supplier)
        else:
            errors.append("Please choose a valid supplier.")

    data["cost_price"] = parse_money(form.get("cost_price"), "Cost price", errors)
    data["selling_price"] = parse_money(form.get("selling_price"), "Selling price", errors)
    data["min_stock"] = parse_int(form.get("min_stock"), "Minimum stock", errors)
    if is_new:
        data["opening_stock"] = parse_int(form.get("opening_stock") or 0, "Opening stock", errors)
    return data, errors


@app.route("/products/new", methods=["GET", "POST"])
@admin_required
def products_new():
    if request.method == "POST":
        data, errors = read_product_form(is_new=True)
        if not errors:
            db = get_db()
            try:
                cur = db.execute(
                    """INSERT INTO products (sku, name, category, supplier_id, cost_price,
                                             selling_price, quantity, min_stock)
                       VALUES (?, ?, ?, ?, ?, ?, 0, ?)""",
                    (data["sku"], data["name"], data["category"], data["supplier_id"],
                     data["cost_price"], data["selling_price"], data["min_stock"]),
                )
                if data["opening_stock"] > 0:
                    record_transaction(db, cur.lastrowid, "IN", data["opening_stock"], "Opening stock")
                db.commit()
                flash(f"Product '{data['name']}' added.", "success")
                return redirect(url_for("products_list"))
            except sqlite3.IntegrityError:
                db.rollback()
                errors.append(f"SKU '{data['sku']}' is already used by another product.")
        for e in errors:
            flash(e, "error")
        return render_template("product_form.html", product=data, is_new=True,
                               suppliers=all_suppliers(), categories=all_categories())

    blank = {"sku": next_sku(), "name": "", "category": "", "supplier_id": None,
             "cost_price": "", "selling_price": "", "min_stock": 10, "opening_stock": 0}
    return render_template("product_form.html", product=blank, is_new=True,
                           suppliers=all_suppliers(), categories=all_categories())


@app.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def products_edit(product_id):
    db = get_db()
    product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if product is None:
        flash("Product not found.", "error")
        return redirect(url_for("products_list"))

    if request.method == "POST":
        data, errors = read_product_form(is_new=False)
        if not errors:
            try:
                db.execute(
                    """UPDATE products SET sku = ?, name = ?, category = ?, supplier_id = ?,
                              cost_price = ?, selling_price = ?, min_stock = ?
                       WHERE id = ?""",
                    (data["sku"], data["name"], data["category"], data["supplier_id"],
                     data["cost_price"], data["selling_price"], data["min_stock"], product_id),
                )
                db.commit()
                flash(f"Product '{data['name']}' updated.", "success")
                return redirect(url_for("products_list"))
            except sqlite3.IntegrityError:
                db.rollback()
                errors.append(f"SKU '{data['sku']}' is already used by another product.")
        for e in errors:
            flash(e, "error")
        data["id"] = product_id
        data["quantity"] = product["quantity"]
        product = data

    return render_template("product_form.html", product=product, is_new=False,
                           suppliers=all_suppliers(), categories=all_categories())


@app.route("/products/<int:product_id>/delete", methods=["POST"])
@admin_required
def products_delete(product_id):
    db = get_db()
    product = db.execute("SELECT name FROM products WHERE id = ?", (product_id,)).fetchone()
    if product:
        db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        db.commit()
        flash(f"Product '{product['name']}' deleted.", "success")
    return redirect(url_for("products_list"))


# ==========================================================================
# Suppliers
# ==========================================================================
@app.route("/suppliers")
@login_required
def suppliers_list():
    q = request.args.get("q", "").strip()
    sql = """SELECT s.*, COUNT(p.id) AS product_count
             FROM suppliers s LEFT JOIN products p ON p.supplier_id = s.id"""
    params = []
    if q:
        sql += """ WHERE s.name LIKE ? OR s.contact_person LIKE ?
                   OR s.phone LIKE ? OR s.email LIKE ?"""
        params = [f"%{q}%"] * 4
    sql += " GROUP BY s.id ORDER BY s.name COLLATE NOCASE"
    suppliers = get_db().execute(sql, params).fetchall()
    return render_template("suppliers.html", suppliers=suppliers, q=q)


def read_supplier_form():
    form = request.form
    data = {k: form.get(k, "").strip() for k in ("name", "contact_person", "phone", "email", "address")}
    errors = []
    if not data["name"]:
        errors.append("Supplier name is required.")
    if data["email"] and "@" not in data["email"]:
        errors.append("Email address looks invalid.")
    if data["phone"] and not all(c.isdigit() or c in "+- ()" for c in data["phone"]):
        errors.append("Phone may only contain digits, spaces, +, - and brackets.")
    return data, errors


@app.route("/suppliers/new", methods=["GET", "POST"])
@admin_required
def suppliers_new():
    supplier = {"name": "", "contact_person": "", "phone": "", "email": "", "address": ""}
    if request.method == "POST":
        supplier, errors = read_supplier_form()
        if not errors:
            db = get_db()
            db.execute(
                "INSERT INTO suppliers (name, contact_person, phone, email, address) VALUES (?, ?, ?, ?, ?)",
                (supplier["name"], supplier["contact_person"], supplier["phone"],
                 supplier["email"], supplier["address"]),
            )
            db.commit()
            flash(f"Supplier '{supplier['name']}' added.", "success")
            return redirect(url_for("suppliers_list"))
        for e in errors:
            flash(e, "error")
    return render_template("supplier_form.html", supplier=supplier, is_new=True)


@app.route("/suppliers/<int:supplier_id>/edit", methods=["GET", "POST"])
@admin_required
def suppliers_edit(supplier_id):
    db = get_db()
    supplier = db.execute("SELECT * FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    if supplier is None:
        flash("Supplier not found.", "error")
        return redirect(url_for("suppliers_list"))
    if request.method == "POST":
        data, errors = read_supplier_form()
        if not errors:
            db.execute(
                """UPDATE suppliers SET name = ?, contact_person = ?, phone = ?, email = ?, address = ?
                   WHERE id = ?""",
                (data["name"], data["contact_person"], data["phone"], data["email"],
                 data["address"], supplier_id),
            )
            db.commit()
            flash(f"Supplier '{data['name']}' updated.", "success")
            return redirect(url_for("suppliers_list"))
        for e in errors:
            flash(e, "error")
        data["id"] = supplier_id
        supplier = data
    return render_template("supplier_form.html", supplier=supplier, is_new=False)


@app.route("/suppliers/<int:supplier_id>/delete", methods=["POST"])
@admin_required
def suppliers_delete(supplier_id):
    db = get_db()
    supplier = db.execute("SELECT name FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    if supplier:
        db.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))  # products keep existing, supplier set to NULL
        db.commit()
        flash(f"Supplier '{supplier['name']}' deleted.", "success")
    return redirect(url_for("suppliers_list"))


# ==========================================================================
# Stock IN / OUT + transaction history
# ==========================================================================
@app.route("/stock", methods=["GET", "POST"])
@login_required
def stock():
    db = get_db()

    if request.method == "POST":
        errors = []
        product_id = parse_int(request.form.get("product_id"), "Product", errors, minimum=1)
        tx_type = request.form.get("type", "")
        qty = parse_int(request.form.get("quantity"), "Quantity", errors, minimum=1)
        note = request.form.get("note", "").strip()[:200]
        if tx_type not in ("IN", "OUT"):
            errors.append("Choose Stock IN or Stock OUT.")

        product = None
        if product_id is not None:
            product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            if product is None:
                errors.append("Product not found.")

        if not errors:
            if record_transaction(db, product_id, tx_type, qty, note):
                db.commit()
                new_qty = db.execute("SELECT quantity FROM products WHERE id = ?", (product_id,)).fetchone()[0]
                word = "added to" if tx_type == "IN" else "removed from"
                flash(f"{qty} × {product['name']} {word} stock. Now available: {new_qty}.", "success")
                if tx_type == "OUT" and new_qty <= product["min_stock"]:
                    flash(f"{product['name']} is now below its minimum stock of {product['min_stock']}.", "warning")
            else:
                db.rollback()
                flash(f"Not enough stock: only {product['quantity']} × {product['name']} available.", "error")
        else:
            for e in errors:
                flash(e, "error")
        # url_for drops arguments that are None
        return redirect(url_for("stock", product_id=product_id,
                                tx=tx_type if tx_type in ("IN", "OUT") else None))

    # ---- GET: form + filtered history ----
    f = {
        "q": request.args.get("q", "").strip(),
        "type": request.args.get("type", ""),
        "date_from": request.args.get("date_from", ""),
        "date_to": request.args.get("date_to", ""),
    }
    sql = """SELECT t.*, p.name AS product_name, p.sku, u.username
             FROM transactions t
             JOIN products p ON p.id = t.product_id
             LEFT JOIN users u ON u.id = t.user_id
             WHERE 1 = 1"""
    params = []
    if f["q"]:
        sql += " AND (p.name LIKE ? OR p.sku LIKE ? OR t.note LIKE ? OR u.username LIKE ?)"
        params += [f"%{f['q']}%"] * 4
    if f["type"] in ("IN", "OUT"):
        sql += " AND t.type = ?"
        params.append(f["type"])
    if f["date_from"]:
        sql += " AND date(t.created_at) >= date(?)"
        params.append(f["date_from"])
    if f["date_to"]:
        sql += " AND date(t.created_at) <= date(?)"
        params.append(f["date_to"])
    sql += " ORDER BY t.created_at DESC, t.id DESC LIMIT 300"

    history = db.execute(sql, params).fetchall()
    products = db.execute("SELECT id, sku, name, quantity FROM products ORDER BY name COLLATE NOCASE").fetchall()
    return render_template(
        "stock.html", history=history, products=products, f=f,
        selected_id=request.args.get("product_id", type=int),
        selected_type=request.args.get("tx", "IN"),
    )


# ==========================================================================
# Low stock
# ==========================================================================
@app.route("/low-stock")
@login_required
def low_stock():
    items = get_db().execute(
        """SELECT p.*, s.name AS supplier_name, s.phone AS supplier_phone,
                  (p.min_stock - p.quantity) AS shortage,
                  (p.min_stock * 2 - p.quantity) AS suggested_order
           FROM products p LEFT JOIN suppliers s ON s.id = p.supplier_id
           WHERE p.quantity <= p.min_stock
           ORDER BY p.quantity ASC, shortage DESC"""
    ).fetchall()
    return render_template("low_stock.html", items=items)


# ==========================================================================
# Users (admin) & own account
# ==========================================================================
@app.route("/users", methods=["GET", "POST"])
@admin_required
def users_list():
    db = get_db()
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "staff")
        errors = []
        if len(username) < 3:
            errors.append("Username must be at least 3 characters.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if role not in ("admin", "staff"):
            errors.append("Invalid role.")
        if not errors:
            try:
                db.execute(
                    "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                    (username, generate_password_hash(password), role),
                )
                db.commit()
                flash(f"User '{username}' created.", "success")
            except sqlite3.IntegrityError:
                db.rollback()
                errors.append(f"Username '{username}' already exists.")
        for e in errors:
            flash(e, "error")
        return redirect(url_for("users_list"))

    users = db.execute(
        """SELECT u.id, u.username, u.role, u.created_at, COUNT(t.id) AS tx_count
           FROM users u LEFT JOIN transactions t ON t.user_id = u.id
           GROUP BY u.id ORDER BY u.username"""
    ).fetchall()
    return render_template("users.html", users=users)


@app.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def users_delete(user_id):
    db = get_db()
    if user_id == g.user["id"]:
        flash("You cannot delete your own account.", "error")
        return redirect(url_for("users_list"))
    user = db.execute("SELECT username, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if user:
        if user["role"] == "admin" and db.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin'"
        ).fetchone()[0] <= 1:
            flash("Cannot delete the last admin.", "error")
        else:
            db.execute("DELETE FROM users WHERE id = ?", (user_id,))
            db.commit()
            flash(f"User '{user['username']}' deleted.", "success")
    return redirect(url_for("users_list"))


@app.route("/account", methods=["GET", "POST"])
@login_required
def account():
    if request.method == "POST":
        db = get_db()
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        row = db.execute("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],)).fetchone()
        if not check_password_hash(row["password_hash"], current):
            flash("Current password is wrong.", "error")
        elif len(new) < 6:
            flash("New password must be at least 6 characters.", "error")
        elif new != confirm:
            flash("New passwords do not match.", "error")
        else:
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                       (generate_password_hash(new), g.user["id"]))
            db.commit()
            flash("Password changed.", "success")
            return redirect(url_for("dashboard"))
    return render_template("account.html")


# ==========================================================================
# Start the app
# ==========================================================================
database.init_db()

if __name__ == "__main__":
    app.run(debug=True)
