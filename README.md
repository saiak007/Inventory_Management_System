# Stationery Store – Inventory Management System

A small full-stack web app: **Python + Flask** (backend), **SQLite** (database),
**HTML/CSS/JS** with Jinja templates (frontend).

## Run it

```powershell
cd Inventory_Management_System   # go into the project folder
venv\Scripts\activate          # prompt now starts with (venv)
python app.py
```

Open **http://127.0.0.1:5000** in your browser. Stop the server with `Ctrl + C`.

First-time setup on another computer:
```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## Logins

| Username | Password  | Role  | Can do |
|----------|-----------|-------|--------|
| admin    | admin123  | Admin | Everything: products, suppliers, users, stock |
| staff    | staff123  | Staff | View everything + record Stock IN/OUT |

Change these from **Change password** (bottom-left) after logging in.

## Features

- **Dashboard**: product count, units, inventory value (cost & sale), low-stock count, top sellers (30 days), recent transactions
- **Products**: add / edit / delete, search by name/SKU/category, filter by category/supplier/status, sort
- **Stock In / Out**: record movements; Stock OUT is blocked if there isn't enough stock; full history with search + date filters
- **Low Stock**: everything at or below its minimum level, with shortage and suggested order quantity
- **Suppliers**: add / edit / delete, search; each product has one supplier
- **Users** (admin only): create/delete admin and staff accounts

## Files

| File | What it does |
|------|--------------|
| `app.py` | Flask app: every URL (route), login, validation, page logic |
| `database.py` | Table definitions (schema), DB connection, sample data |
| `templates/*.html` | Pages (HTML + Jinja placeholders `{{ }}` / `{% %}`) |
| `static/style.css` | Look and layout |
| `static/script.js` | Confirm dialogs, auto-filtering, stock form helper |
| `inventory.db` | The SQLite database (auto-created on first run) |

**Reset all data:** stop the server, delete `inventory.db`, start again. Fresh sample data is created.

## Database tables

- `users` (id, username, password_hash, role)
- `suppliers` (id, name, contact_person, phone, email, address)
- `products` (id, sku, name, category, supplier_id → suppliers, cost_price, selling_price, quantity, min_stock)
- `transactions` (id, product_id → products, type IN/OUT, quantity, note, user_id → users, created_at)

`products.quantity` is only ever changed together with a new row in `transactions`,
so the history always explains the current stock.
