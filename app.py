"""JaHIS: Jabonillo Hardware Information System (Flask + SQLite)."""
import getpass
import os
import sqlite3
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "jahis.db"


def load_dotenv(path: Path):
    """Load simple KEY=VALUE pairs from a local .env file without extra packages."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


load_dotenv(BASE_DIR / ".env")

PLACEHOLDER_KEYS = {"", "dev-only-change-me-in-env", "replace-with-a-random-secret-key"}
secret_key = os.environ.get("SECRET_KEY", "").strip()
if secret_key in PLACEHOLDER_KEYS:
    raise RuntimeError(
        "Missing or placeholder SECRET_KEY in .env. Generate one with: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )

app = Flask(__name__)
app.secret_key = secret_key

TEST_QUERY = """SELECT p.product_name, p.brand, c.category_name, p.unit,
       p.unit_price, p.stock_qty, p.reorder_level
FROM product p
JOIN category c ON c.category_id = p.category_id
ORDER BY c.category_name, p.product_name, p.brand"""


def init_db():
    if not DB_PATH.exists():
        con = sqlite3.connect(DB_PATH)
        try:
            con.execute("PRAGMA foreign_keys = ON")
            con.executescript((BASE_DIR / "schema.sql").read_text(encoding="utf-8"))
            con.executescript((BASE_DIR / "seed.sql").read_text(encoding="utf-8"))
            con.commit()
        except Exception:
            con.close()
            DB_PATH.unlink(missing_ok=True)
            raise
        con.close()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    pending = con.execute(
        "SELECT user_id, username, role FROM app_user WHERE password_hash LIKE 'placeholder%' ORDER BY user_id"
    ).fetchall()
    if pending:
        print("\nFirst-time setup: set a unique password for each account.")
        for u in pending:
            while True:
                pw = getpass.getpass(f"Password for {u['username']} ({u['role']}): ").strip()
                if pw:
                    break
                print("Password cannot be empty.")
            con.execute(
                "UPDATE app_user SET password_hash = ? WHERE user_id = ?",
                (generate_password_hash(pw), u["user_id"]),
            )
        con.commit()
    con.close()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.template_filter("peso")
def peso(centavos):
    """Format integer centavos as PHP currency, handling negative values cleanly."""
    sign = "-" if centavos < 0 else ""
    amt = abs(centavos)
    return f"{sign}{amt // 100:,}.{amt % 100:02d}"


def to_centavos(text):
    """'260.50' -> 26050 using integer math only (no floats)."""
    whole, _, frac = text.strip().partition(".")
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac) > 2:
        raise ValueError("Enter an amount like 260 or 260.50.")
    return int(whole) * 100 + int((frac + "00")[:2])


def login_required(*roles):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            if "user" not in session:
                return redirect(url_for("login"))
            if roles and session["user"]["role"] not in roles:
                abort(403)
            return f(*a, **k)
        return wrapper
    return deco


@app.errorhandler(403)
def forbidden(_e):
    return render_template("message.html", text="Your role is not allowed to do that."), 403


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = get_db().execute(
            "SELECT * FROM app_user WHERE username = ? AND is_active = 1",
            (request.form["username"].strip(),),
        ).fetchone()
        if u and check_password_hash(u["password_hash"], request.form["password"]):
            session["user"] = {"id": u["user_id"], "name": u["full_name"], "role": u["role"]}
            return redirect(url_for("deliveries" if u["role"] == "driver" else "dashboard"))
        flash("Wrong username or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required("owner", "admin", "cashier")
def dashboard():
    db = get_db()
    today = db.execute(
        "SELECT COALESCE(sale_count, 0) AS n, COALESCE(total_sales, 0) AS t "
        "FROM v_daily_sales WHERE sale_date = date('now', 'localtime')"
    ).fetchone() or {"n": 0, "t": 0}
    low = db.execute("SELECT * FROM v_low_stock_products").fetchall()  # BR4
    owing = db.execute("SELECT * FROM v_unpaid_balances").fetchall()   # BR21
    return render_template("dashboard.html", today=today, low=low, owing=owing)


@app.route("/products", methods=["GET", "POST"])
@login_required("owner", "admin", "cashier")
def products():
    db = get_db()
    if request.method == "POST":
        if session["user"]["role"] not in ("owner", "admin"):
            abort(403)
        f = request.form
        try:
            price = to_centavos(f["price"])
            db.execute(
                "INSERT INTO product (product_name, brand, category_id, unit, unit_price, stock_qty, reorder_level) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    f["name"].strip(),
                    f["brand"].strip() or None,
                    int(f["category_id"]),
                    f["unit"].strip(),
                    price,
                    int(f["stock"] or 0),
                    int(f["reorder"] or 0),
                ),
            )
            db.commit()
            flash("Product added.")
        except (ValueError, sqlite3.IntegrityError):
            db.rollback()
            flash("Check the product details. Price must be more than 0 (BR2) and stock cannot be negative (BR3).")
        return redirect(url_for("products"))
    rows = db.execute(
        "SELECT p.*, c.category_name FROM product p JOIN category c USING (category_id) "
        "ORDER BY c.category_name, p.product_name, p.brand"
    ).fetchall()
    return render_template("products.html", rows=rows, cats=db.execute("SELECT * FROM category").fetchall())


@app.post("/products/<int:pid>/price")
@login_required("owner")  # BR25: only the owner changes prices
def change_price(pid):
    db = get_db()
    try:
        db.execute("UPDATE product SET unit_price = ? WHERE product_id = ?", (to_centavos(request.form["price"]), pid))
        db.commit()
        flash("Price updated.")
    except (ValueError, sqlite3.IntegrityError):
        db.rollback()
        flash("The price must be more than 0 (BR2).")
    return redirect(url_for("products"))


@app.route("/sales")
@login_required("owner", "admin", "cashier")
def sales_list():
    db = get_db()
    rows = db.execute(
        """SELECT s.sale_id, s.receipt_no, s.sale_date, s.sale_type, s.total_amount, s.status,
                  c.customer_name, u.full_name AS served_by_name,
                  COALESCE(SUM(p.amount_paid), 0) AS paid
           FROM sale s
           LEFT JOIN customer c ON c.customer_id = s.customer_id
           JOIN app_user u ON u.user_id = s.served_by
           LEFT JOIN payment p ON p.sale_id = s.sale_id
           GROUP BY s.sale_id
           ORDER BY s.sale_id DESC"""
    ).fetchall()
    return render_template("sales.html", rows=rows)


@app.post("/sales/<int:sid>/cancel")
@login_required("owner")  # BR14, BR24, BR25: owner cancels sales; trigger restores stock
def cancel_sale(sid):
    db = get_db()
    row = db.execute("SELECT status, receipt_no FROM sale WHERE sale_id = ?", (sid,)).fetchone()
    if not row or row["status"] != "active":
        flash("Sale is already cancelled or not found.")
        return redirect(url_for("sales_list"))
    db.execute("UPDATE sale SET status = 'cancelled' WHERE sale_id = ?", (sid,))
    db.commit()
    flash(f"Sale {row['receipt_no']} cancelled and item stock restored (BR14, BR24).")
    return redirect(url_for("sales_list"))


@app.route("/sales/new", methods=["GET", "POST"])
@login_required("owner", "admin", "cashier")
def new_sale():
    db = get_db()
    products_ = db.execute("SELECT * FROM product ORDER BY product_name, brand").fetchall()
    customers = db.execute("SELECT * FROM customer ORDER BY customer_name").fetchall()
    drivers = db.execute(
        "SELECT user_id, full_name FROM app_user WHERE role = 'driver' AND is_active = 1 ORDER BY full_name"
    ).fetchall()

    if request.method == "POST":
        try:
            items = []
            for p in products_:
                q = int(request.form.get(f"qty_{p['product_id']}") or 0)
                if q < 0:
                    raise ValueError("Quantities cannot be negative.")
                if q > p["stock_qty"]:  # BR3
                    raise ValueError(f"Not enough stock for {p['product_name']} ({p['stock_qty']} left).")
                if q:
                    items.append((p, q))
            if not items:
                raise ValueError("Add at least one item.")

            total = sum(p["unit_price"] * q for p, q in items)
            cid = request.form.get("customer_id") or None
            sale_type = request.form.get("sale_type", "walk-in")  # BR13
            if sale_type not in ("walk-in", "delivery"):
                raise ValueError("Invalid sale type.")

            paid_text = request.form.get("paid", "").strip()
            paid = to_centavos(paid_text) if paid_text else total  # BR18: full payment by default
            if paid > total:
                raise ValueError("The payment is more than the total.")
            if paid < total and not cid:
                raise ValueError("A sale with an unpaid balance needs a customer (BR20).")
            if cid and db.execute("SELECT COUNT(*) FROM v_unpaid_balances WHERE customer_id = ?", (cid,)).fetchone()[0]:
                raise ValueError("This customer has an unpaid balance and must pay it before ordering again (BR20).")

            vehicle_type = request.form.get("vehicle_type", "").strip()
            delivery_location = request.form.get("delivery_location", "").strip()
            contact_phone = request.form.get("contact_phone", "").strip()
            driver_id = request.form.get("driver_id") or None

            if sale_type == "delivery":  # BR22, BR23
                if vehicle_type not in ("truck", "sidecar"):
                    raise ValueError("Choose a delivery vehicle: truck or sidecar (BR22).")
                if not delivery_location or not contact_phone:
                    raise ValueError("Delivery orders require a delivery location and contact phone (BR23).")
                if driver_id is not None:
                    driver_id = int(driver_id)
                    valid_driver = db.execute(
                        "SELECT 1 FROM app_user WHERE user_id = ? AND role = 'driver' AND is_active = 1",
                        (driver_id,),
                    ).fetchone()
                    if not valid_driver:
                        raise ValueError("Assigned driver must be an active user with the driver role.")

            receipt = f"JH-{db.execute('SELECT COALESCE(MAX(sale_id), 0) + 1 FROM sale').fetchone()[0]:05d}"
            sid = db.execute(
                "INSERT INTO sale (receipt_no, customer_id, served_by, sale_type, total_amount) "
                "VALUES (?, ?, ?, ?, ?)",
                (receipt, cid, session["user"]["id"], sale_type, total),
            ).lastrowid

            # BR11 & BR12: stock deduction is enforced by trigger trg_sale_item_deduct_stock
            for p, q in items:
                db.execute(
                    "INSERT INTO sale_item (sale_id, product_id, quantity, unit_price) VALUES (?, ?, ?, ?)",
                    (sid, p["product_id"], q, p["unit_price"]),
                )

            if paid:
                db.execute("INSERT INTO payment (sale_id, amount_paid) VALUES (?, ?)", (sid, paid))

            if sale_type == "delivery":
                db.execute(
                    "INSERT INTO delivery (sale_id, vehicle_type, delivery_location, contact_phone, driver_id) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (sid, vehicle_type, delivery_location, contact_phone, driver_id),
                )

            db.commit()
            flash(f"Sale {receipt} ({sale_type}) saved. Total PHP {peso(total)}, paid PHP {peso(paid)}.")
            return redirect(url_for("new_sale"))
        except (ValueError, sqlite3.IntegrityError) as e:
            db.rollback()
            flash(str(e) or "Check the sale details.")

    return render_template("new_sale.html", products=products_, customers=customers, drivers=drivers)


@app.route("/balances")
@login_required("owner", "admin", "cashier")
def balances():
    return render_template("balances.html", rows=get_db().execute("SELECT * FROM v_unpaid_balances").fetchall())


@app.post("/sales/<int:sid>/pay")
@login_required("owner", "admin", "cashier")
def pay(sid):
    db = get_db()
    try:
        amount = to_centavos(request.form["amount"])
        row = db.execute("SELECT balance FROM v_unpaid_balances WHERE sale_id = ?", (sid,)).fetchone()
        if not row or amount <= 0 or amount > row["balance"]:
            raise ValueError("Enter an amount between 0.01 and the remaining balance (BR21).")
        db.execute("INSERT INTO payment (sale_id, amount_paid) VALUES (?, ?)", (sid, amount))
        db.commit()
        flash("Payment recorded via GCash (BR19).")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("balances"))


@app.route("/deliveries")
@login_required("owner", "admin", "driver")  # drivers see no prices or payments
def deliveries():
    db = get_db()
    base_sql = (
        "SELECT d.delivery_id, s.receipt_no, d.vehicle_type, d.delivery_location, d.contact_phone, "
        "d.status, d.delivery_date, u.full_name AS driver "
        "FROM delivery d JOIN sale s USING (sale_id) "
        "LEFT JOIN app_user u ON u.user_id = d.driver_id "
    )
    if session["user"]["role"] == "driver":  # Table 2: drivers see only their assigned deliveries
        rows = db.execute(
            base_sql + "WHERE s.status = 'active' AND d.driver_id = ? ORDER BY d.status, d.delivery_id",
            (session["user"]["id"],),
        ).fetchall()
    else:
        rows = db.execute(base_sql + "WHERE s.status = 'active' ORDER BY d.status, d.delivery_id").fetchall()
    return render_template("deliveries.html", rows=rows)


@app.post("/deliveries/<int:did>/status")
@login_required("owner", "admin", "driver")
def delivery_status(did):
    status = request.form.get("status", "")
    if status in ("pending", "out_for_delivery", "delivered"):
        db = get_db()
        row = db.execute(
            "SELECT s.status FROM delivery d JOIN sale s USING (sale_id) WHERE d.delivery_id = ?",
            (did,),
        ).fetchone()
        if not row or row["status"] != "active":
            flash("Cannot update delivery status for a cancelled sale.")
            return redirect(url_for("deliveries"))

        if session["user"]["role"] == "driver":
            db.execute(
                "UPDATE delivery SET status = ?, "
                "delivery_date = CASE WHEN ? = 'delivered' THEN date('now', 'localtime') ELSE delivery_date END "
                "WHERE delivery_id = ? AND driver_id = ?",
                (status, status, did, session["user"]["id"]),
            )
        else:
            db.execute(
                "UPDATE delivery SET status = ?, "
                "delivery_date = CASE WHEN ? = 'delivered' THEN date('now', 'localtime') ELSE delivery_date END "
                "WHERE delivery_id = ?",
                (status, status, did),
            )
        db.commit()
        flash("Delivery status updated.")
    return redirect(url_for("deliveries"))


@app.route("/restock", methods=["GET", "POST"])
@login_required("owner", "admin")  # BR6, BR7, BR8: owner & admin manage restock orders
def restock():
    db = get_db()
    suppliers = db.execute("SELECT * FROM supplier ORDER BY supplier_name").fetchall()
    products_ = db.execute("SELECT * FROM product ORDER BY product_name, brand").fetchall()

    if request.method == "POST":
        try:
            supplier_id = int(request.form["supplier_id"])
            items = []
            for p in products_:
                q = int(request.form.get(f"qty_{p['product_id']}") or 0)
                if q < 0:
                    raise ValueError("Ordered quantities cannot be negative.")
                if q > 0:
                    items.append((p["product_id"], q))
            if not items:
                raise ValueError("Add at least one product to restock.")

            rid = db.execute(
                "INSERT INTO restock_order (supplier_id, ordered_by, status) VALUES (?, ?, 'ordered')",
                (supplier_id, session["user"]["id"]),
            ).lastrowid
            for pid, q in items:
                db.execute(
                    "INSERT INTO restock_item (restock_id, product_id, quantity_ordered, quantity_received) "
                    "VALUES (?, ?, ?, 0)",
                    (rid, pid, q),
                )
            db.commit()
            flash(f"Restock order #{rid} created.")
            return redirect(url_for("restock"))
        except (ValueError, sqlite3.IntegrityError) as e:
            db.rollback()
            flash(str(e) or "Check the restock order details.")

    orders = db.execute(
        """SELECT r.restock_id, r.order_date, r.status, s.supplier_name, u.full_name AS ordered_by_name
           FROM restock_order r
           JOIN supplier s USING (supplier_id)
           JOIN app_user u ON u.user_id = r.ordered_by
           ORDER BY r.restock_id DESC"""
    ).fetchall()
    order_items = db.execute(
        """SELECT ri.restock_id, ri.product_id, ri.quantity_ordered, ri.quantity_received,
                  p.product_name, p.brand, p.unit
           FROM restock_item ri
           JOIN product p USING (product_id)
           ORDER BY ri.restock_id DESC, p.product_name"""
    ).fetchall()
    items_by_order = {}
    for item in order_items:
        items_by_order.setdefault(item["restock_id"], []).append(item)

    return render_template(
        "restock.html",
        suppliers=suppliers,
        products=products_,
        orders=orders,
        items_by_order=items_by_order,
    )


@app.post("/restock/<int:rid>/receive")
@login_required("owner", "admin")  # BR8: receiving items triggers stock increase in SQLite
def receive_restock(rid):
    db = get_db()
    order = db.execute("SELECT status FROM restock_order WHERE restock_id = ?", (rid,)).fetchone()
    if not order:
        flash("Restock order not found.")
        return redirect(url_for("restock"))
    if order["status"] == "received":
        flash(f"Restock order #{rid} has already been received.")
        return redirect(url_for("restock"))

    rows = db.execute("SELECT product_id, quantity_ordered FROM restock_item WHERE restock_id = ?", (rid,)).fetchall()
    if not rows:
        flash("Restock order has no items.")
        return redirect(url_for("restock"))
    try:
        for r in rows:
            raw = request.form.get(f"recv_{r['product_id']}", "").strip()
            qty_recv = int(raw) if raw != "" else r["quantity_ordered"]
            if qty_recv < 0:
                raise ValueError("Received quantity cannot be negative.")
            if qty_recv > r["quantity_ordered"]:
                raise ValueError(
                    f"Received quantity ({qty_recv}) cannot exceed ordered quantity ({r['quantity_ordered']})."
                )
            db.execute(
                "UPDATE restock_item SET quantity_received = ? WHERE restock_id = ? AND product_id = ?",
                (qty_recv, rid, r["product_id"]),
            )
        db.execute("UPDATE restock_order SET status = 'received' WHERE restock_id = ?", (rid,))
        db.commit()
        flash(f"Restock order #{rid} marked received and stock updated (BR8).")
    except (ValueError, sqlite3.IntegrityError) as e:
        db.rollback()
        flash(str(e) or "Could not record received quantities.")
    return redirect(url_for("restock"))


@app.route("/exchanges", methods=["GET", "POST"])
@login_required("owner")  # BR15, BR16, BR25: only the owner approves exchanges
def exchanges():
    db = get_db()
    active_sales = db.execute(
        "SELECT sale_id, receipt_no, sale_date FROM sale WHERE status = 'active' ORDER BY sale_id DESC"
    ).fetchall()
    products_ = db.execute("SELECT * FROM product ORDER BY product_name, brand").fetchall()

    if request.method == "POST":
        try:
            sale_id = int(request.form["sale_id"])
            returned_pid = int(request.form["returned_product_id"])
            new_pid = int(request.form["new_product_id"])
            qty = int(request.form["quantity"])
            reason = request.form.get("reason", "").strip() or None

            if qty <= 0:
                raise ValueError("Exchange quantity must be greater than 0.")
            if returned_pid == new_pid:
                raise ValueError("Choose a different replacement product.")

            sale_row = db.execute("SELECT status FROM sale WHERE sale_id = ?", (sale_id,)).fetchone()
            if not sale_row or sale_row["status"] != "active":
                raise ValueError("Cannot exchange items from a cancelled sale.")

            sold_item = db.execute(
                "SELECT quantity, unit_price FROM sale_item WHERE sale_id = ? AND product_id = ?",
                (sale_id, returned_pid),
            ).fetchone()
            if not sold_item:
                raise ValueError("The returned product is not on that sale receipt.")

            already_exchanged = db.execute(
                "SELECT COALESCE(SUM(quantity), 0) FROM exchange WHERE sale_id = ? AND returned_product_id = ?",
                (sale_id, returned_pid),
            ).fetchone()[0]
            remaining = sold_item["quantity"] - already_exchanged
            if qty > remaining:
                raise ValueError(
                    f"Cannot exchange {qty} item(s); only {remaining} of {sold_item['quantity']} sold remain eligible."
                )

            new_prod = db.execute(
                "SELECT product_name, unit_price, stock_qty FROM product WHERE product_id = ?",
                (new_pid,),
            ).fetchone()
            if not new_prod:
                raise ValueError("Replacement product not found.")
            if new_prod["stock_qty"] < qty:  # BR3, BR16
                raise ValueError(f"Not enough stock for replacement {new_prod['product_name']} ({new_prod['stock_qty']} left).")

            # BR16: price_difference = (new price - paid price) * qty
            price_diff = (new_prod["unit_price"] - sold_item["unit_price"]) * qty

            # Trigger trg_exchange_adjust_stock updates returned (+qty) and replacement (-qty)
            db.execute(
                """INSERT INTO exchange (sale_id, returned_product_id, new_product_id, quantity,
                                         price_difference, approved_by, reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (sale_id, returned_pid, new_pid, qty, price_diff, session["user"]["id"], reason),
            )
            db.commit()

            if price_diff > 0:
                flash(f"Exchange approved. Added PHP {peso(price_diff)} to sale balance (record payment under Balances).")
            else:
                flash("Exchange approved. No additional balance due.")
            return redirect(url_for("exchanges"))
        except (ValueError, sqlite3.IntegrityError) as e:
            db.rollback()
            flash(str(e) or "Check the exchange details.")

    rows = db.execute(
        """SELECT e.exchange_id, e.exchange_date, s.receipt_no,
                  p1.product_name AS returned_name, p1.brand AS returned_brand,
                  p2.product_name AS new_name, p2.brand AS new_brand,
                  e.quantity, e.price_difference, u.full_name AS approver, e.reason
           FROM exchange e
           JOIN sale s USING (sale_id)
           JOIN product p1 ON p1.product_id = e.returned_product_id
           JOIN product p2 ON p2.product_id = e.new_product_id
           JOIN app_user u ON u.user_id = e.approved_by
           ORDER BY e.exchange_id DESC"""
    ).fetchall()
    return render_template("exchanges.html", sales=active_sales, products=products_, rows=rows)


@app.route("/test")
@login_required("owner" , "admin")
def test_query():
    return render_template("index.html", query=TEST_QUERY, rows=get_db().execute(TEST_QUERY).fetchall())


init_db()

if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug_mode)
