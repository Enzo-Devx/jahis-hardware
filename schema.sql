

CREATE TABLE category (
  category_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  category_name TEXT NOT NULL UNIQUE
);

CREATE TABLE product (
  product_id    INTEGER PRIMARY KEY AUTOINCREMENT,
  product_name  TEXT NOT NULL,
  brand         TEXT,
  category_id   INTEGER NOT NULL REFERENCES category(category_id),
  unit          TEXT NOT NULL,
  unit_price    INTEGER NOT NULL CHECK (unit_price > 0),              -- BR2, in centavos
  stock_qty     INTEGER NOT NULL DEFAULT 0 CHECK (stock_qty >= 0),    -- BR3
  reorder_level INTEGER NOT NULL DEFAULT 0 CHECK (reorder_level >= 0) -- BR4
);

CREATE TABLE customer (
  customer_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_name TEXT NOT NULL,
  phone         TEXT                                                  -- BR17
);

CREATE TABLE supplier (
  supplier_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  supplier_name TEXT NOT NULL UNIQUE,
  contact_no    TEXT
);

CREATE TABLE app_user (
  user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name     TEXT NOT NULL,
  username      TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role          TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'cashier', 'driver')),
  is_active     INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE sale (
  sale_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  receipt_no   TEXT NOT NULL UNIQUE,                                  -- BR10
  sale_date    TEXT NOT NULL DEFAULT (date('now', 'localtime')),
  customer_id  INTEGER REFERENCES customer(customer_id),              -- optional (BR17)
  served_by    INTEGER NOT NULL REFERENCES app_user(user_id),
  sale_type    TEXT NOT NULL CHECK (sale_type IN ('walk-in', 'delivery')),   -- BR13
  total_amount INTEGER NOT NULL CHECK (total_amount >= 0),            -- in centavos
  status       TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled')) -- BR14
);

CREATE TABLE sale_item (
  sale_id    INTEGER NOT NULL REFERENCES sale(sale_id),
  product_id INTEGER NOT NULL REFERENCES product(product_id),
  quantity   INTEGER NOT NULL CHECK (quantity > 0),                   -- BR11
  unit_price INTEGER NOT NULL CHECK (unit_price > 0),                 -- price at time of sale, in centavos (BR11)
  PRIMARY KEY (sale_id, product_id)
);

CREATE TABLE payment (
  payment_id     INTEGER PRIMARY KEY AUTOINCREMENT,
  sale_id        INTEGER NOT NULL REFERENCES sale(sale_id),
  amount_paid    INTEGER NOT NULL CHECK (amount_paid > 0),            -- BR21, in centavos
  payment_method TEXT NOT NULL DEFAULT 'gcash' CHECK (payment_method IN ('gcash')), -- BR19
  payment_date   TEXT NOT NULL DEFAULT (date('now', 'localtime'))
);

CREATE TABLE delivery (
  delivery_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  sale_id           INTEGER NOT NULL UNIQUE REFERENCES sale(sale_id),
  vehicle_type      TEXT NOT NULL CHECK (vehicle_type IN ('truck', 'sidecar')), -- BR22
  delivery_location TEXT NOT NULL,                                    -- BR23
  contact_phone     TEXT NOT NULL,                                    -- BR23
  driver_id         INTEGER REFERENCES app_user(user_id),
  status            TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'out_for_delivery', 'delivered')),
  delivery_date     TEXT
);

CREATE TABLE restock_order (
  restock_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  supplier_id INTEGER NOT NULL REFERENCES supplier(supplier_id),      -- BR7
  order_date  TEXT NOT NULL DEFAULT (date('now', 'localtime')),
  ordered_by  INTEGER NOT NULL REFERENCES app_user(user_id),
  status      TEXT NOT NULL DEFAULT 'listed' CHECK (status IN ('listed', 'ordered', 'received'))
);

CREATE TABLE restock_item (
  restock_id        INTEGER NOT NULL REFERENCES restock_order(restock_id),
  product_id        INTEGER NOT NULL REFERENCES product(product_id),
  quantity_ordered  INTEGER NOT NULL CHECK (quantity_ordered > 0),
  quantity_received INTEGER NOT NULL DEFAULT 0 CHECK (quantity_received >= 0), -- BR8
  PRIMARY KEY (restock_id, product_id),
  CHECK (quantity_received <= quantity_ordered)
);

CREATE TABLE exchange (
  exchange_id         INTEGER PRIMARY KEY AUTOINCREMENT,
  sale_id             INTEGER NOT NULL REFERENCES sale(sale_id),
  returned_product_id INTEGER NOT NULL REFERENCES product(product_id),
  new_product_id      INTEGER NOT NULL REFERENCES product(product_id),
  quantity            INTEGER NOT NULL CHECK (quantity > 0),
  exchange_date       TEXT NOT NULL DEFAULT (date('now', 'localtime')),
  price_difference    INTEGER NOT NULL DEFAULT 0,                     -- BR16, in centavos
  approved_by         INTEGER NOT NULL REFERENCES app_user(user_id),  -- BR16, BR25
  reason              TEXT
);


CREATE INDEX idx_product_category ON product(category_id);
CREATE INDEX idx_sale_customer ON sale(customer_id);
CREATE INDEX idx_sale_date_status ON sale(sale_date, status);
CREATE INDEX idx_payment_sale ON payment(sale_id);
CREATE INDEX idx_delivery_driver_status ON delivery(driver_id, status);
CREATE INDEX idx_restock_order_supplier ON restock_order(supplier_id);
CREATE INDEX idx_exchange_sale ON exchange(sale_id);


CREATE VIEW v_unpaid_balances AS
SELECT s.sale_id,
       s.receipt_no,
       s.sale_date,
       s.customer_id,
       c.customer_name,
       s.total_amount,
       COALESCE(SUM(p.amount_paid), 0) AS paid,
       s.total_amount - COALESCE(SUM(p.amount_paid), 0) AS balance
FROM sale s
LEFT JOIN customer c ON c.customer_id = s.customer_id
LEFT JOIN payment p ON p.sale_id = s.sale_id
WHERE s.status = 'active'
GROUP BY s.sale_id
HAVING balance > 0
ORDER BY s.sale_date, s.sale_id;


CREATE VIEW v_low_stock_products AS
SELECT p.product_id,
       p.product_name,
       p.brand,
       c.category_name,
       p.unit,
       p.stock_qty,
       p.reorder_level
FROM product p
JOIN category c ON c.category_id = p.category_id
WHERE p.stock_qty <= p.reorder_level
ORDER BY p.stock_qty ASC, p.product_name;


CREATE VIEW v_daily_sales AS
SELECT sale_date,
       COUNT(*) AS sale_count,
       COALESCE(SUM(total_amount), 0) AS total_sales
FROM sale
WHERE status = 'active'
GROUP BY sale_date
ORDER BY sale_date DESC;


CREATE TRIGGER trg_sale_item_deduct_stock
AFTER INSERT ON sale_item
BEGIN
  UPDATE product
  SET stock_qty = stock_qty - NEW.quantity
  WHERE product_id = NEW.product_id;
END;


CREATE TRIGGER trg_sale_cancel_restore_stock
AFTER UPDATE OF status ON sale
WHEN OLD.status = 'active' AND NEW.status = 'cancelled'
BEGIN
  UPDATE product
  SET stock_qty = stock_qty + (
    SELECT si.quantity
    FROM sale_item si
    WHERE si.sale_id = NEW.sale_id AND si.product_id = product.product_id
  )
  WHERE product_id IN (
    SELECT product_id FROM sale_item WHERE sale_id = NEW.sale_id
  );
END;


CREATE TRIGGER trg_block_sale_delete
BEFORE DELETE ON sale
BEGIN
  SELECT RAISE(ABORT, 'Sales cannot be deleted; mark status as cancelled instead (BR24).');
END;


CREATE TRIGGER trg_restock_item_insert_stock
AFTER INSERT ON restock_item
WHEN NEW.quantity_received > 0
BEGIN
  UPDATE product
  SET stock_qty = stock_qty + NEW.quantity_received
  WHERE product_id = NEW.product_id;
END;


CREATE TRIGGER trg_restock_item_receive_stock
AFTER UPDATE OF quantity_received ON restock_item
WHEN NEW.quantity_received != OLD.quantity_received
BEGIN
  UPDATE product
  SET stock_qty = stock_qty + (NEW.quantity_received - OLD.quantity_received)
  WHERE product_id = NEW.product_id;
END;


CREATE TRIGGER trg_block_received_restock_update
BEFORE UPDATE ON restock_item
WHEN (SELECT status FROM restock_order WHERE restock_id = OLD.restock_id) = 'received'
BEGIN
  SELECT RAISE(ABORT, 'Cannot update items of an already received restock order.');
END;


CREATE TRIGGER trg_exchange_adjust_stock
AFTER INSERT ON exchange
BEGIN
  UPDATE product
  SET stock_qty = stock_qty + NEW.quantity
  WHERE product_id = NEW.returned_product_id;

  UPDATE product
  SET stock_qty = stock_qty - NEW.quantity
  WHERE product_id = NEW.new_product_id;
END;

CREATE TRIGGER trg_exchange_add_balance
AFTER INSERT ON exchange
WHEN NEW.price_difference > 0
BEGIN
  UPDATE sale
  SET total_amount = total_amount + NEW.price_difference
  WHERE sale_id = NEW.sale_id;
END;

-- BR14 & BR15: Block exchanges on cancelled sales.
CREATE TRIGGER trg_block_cancelled_sale_exchange
BEFORE INSERT ON exchange
WHEN (SELECT status FROM sale WHERE sale_id = NEW.sale_id) != 'active'
BEGIN
  SELECT RAISE(ABORT, 'Cannot exchange items from a cancelled sale.');
END;
