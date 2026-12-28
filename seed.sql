-- SAMPLE DATA ONLY. Invented for testing; no real customers, prices, or stock.
-- Money is in centavos: 26000 = PHP 260.00.
-- Note: triggers in schema.sql automatically adjust product.stock_qty when
-- sale_item, restock_item, and exchange rows are inserted below.

INSERT INTO category (category_name) VALUES
  ('Masonry and cement'), ('Aggregates'), ('Steel and rebar'), ('Paint'), ('Electrical');

INSERT INTO product (product_name, brand, category_id, unit, unit_price, stock_qty, reorder_level) VALUES
  ('Hollow block 4 inch',        NULL,      1, 'piece',   1400, 400, 100),
  ('Hollow block 6 inch',        NULL,      1, 'piece',   2000, 250, 100),
  ('Portland cement 40 kg',      'Brand A', 1, 'sack',   26000,  60,  20),
  ('Fine sand',                  NULL,      2, 'load',  350000,   4,   2),
  ('Rebar 10mm x 6m',            NULL,      3, 'piece',  19000, 120,  40),
  ('Latex paint white 1 gallon', 'Brand A', 4, 'gallon', 78000,  15,   6),
  ('Three-gang outlet',          'Brand A', 5, 'piece',   9500,   8,  10),
  ('Three-gang outlet',          'Brand B', 5, 'piece',   9000,   5,  10);

INSERT INTO supplier (supplier_name, contact_no) VALUES
  ('BME Enterprises', NULL), ('RSO Hardware', NULL);

-- password_hash is replaced with a hashed demo password on first run by app.py.
INSERT INTO app_user (full_name, username, password_hash, role) VALUES
  ('Sample Owner',   'owner',   'placeholder-not-a-real-hash', 'owner'),
  ('Sample Admin',   'admin',   'placeholder-not-a-real-hash', 'admin'),
  ('Sample Cashier', 'cashier', 'placeholder-not-a-real-hash', 'cashier'),
  ('Sample Driver',  'driver',  'placeholder-not-a-real-hash', 'driver');

INSERT INTO customer (customer_name, phone) VALUES
  ('Sample Customer A', '0900-000-0001'),
  ('Sample Customer B', '0900-000-0002');

-- Sale 1: Delivery sale (sidecar) with a partial payment (balance = PHP 1,300.00, BR20/BR21).
INSERT INTO sale (receipt_no, sale_date, customer_id, served_by, sale_type, total_amount) VALUES
  ('SAMPLE-0001', '2026-11-02', 1, 3, 'delivery', 330000);
INSERT INTO sale_item (sale_id, product_id, quantity, unit_price) VALUES
  (1, 3, 10, 26000), (1, 1, 50, 1400);
INSERT INTO payment (sale_id, amount_paid, payment_method, payment_date) VALUES
  (1, 200000, 'gcash', '2026-11-02');
INSERT INTO delivery (sale_id, vehicle_type, delivery_location, contact_phone, driver_id, status) VALUES
  (1, 'sidecar', 'Sample address, Balulang, Cagayan de Oro', '0900-000-0001', 4, 'pending');

-- Sale 2: Walk-in sale dated today, paid in full (populates Dashboard "sales today").
INSERT INTO sale (receipt_no, sale_date, customer_id, served_by, sale_type, total_amount) VALUES
  ('SAMPLE-0002', date('now', 'localtime'), 2, 3, 'walk-in', 96000);
INSERT INTO sale_item (sale_id, product_id, quantity, unit_price) VALUES
  (2, 8, 2, 9000), (2, 6, 1, 78000);
INSERT INTO payment (sale_id, amount_paid, payment_method, payment_date) VALUES
  (2, 96000, 'gcash', date('now', 'localtime'));

-- Sale 3: Large delivery sale (truck), paid in full and currently out for delivery (BR22).
INSERT INTO sale (receipt_no, sale_date, customer_id, served_by, sale_type, total_amount) VALUES
  ('SAMPLE-0003', '2026-11-28', 2, 3, 'delivery', 540000);
INSERT INTO sale_item (sale_id, product_id, quantity, unit_price) VALUES
  (3, 4, 1, 350000), (3, 5, 10, 19000);
INSERT INTO payment (sale_id, amount_paid, payment_method, payment_date) VALUES
  (3, 540000, 'gcash', '2026-11-28');
INSERT INTO delivery (sale_id, vehicle_type, delivery_location, contact_phone, driver_id, status) VALUES
  (3, 'truck', 'Sample commercial site, Balulang, Cagayan de Oro', '0900-000-0002', 4, 'out_for_delivery');

-- Sample Exchange: Brand B -> Brand A three-gang outlet swap (BR9, BR15, BR16, BR25).
-- Price difference = (9500 - 9000) * 2 = 1000 centavos (PHP 10.00 paid on the spot).
INSERT INTO exchange (sale_id, returned_product_id, new_product_id, quantity, exchange_date, price_difference, approved_by, reason) VALUES
  (2, 8, 7, 2, date('now', 'localtime'), 1000, 1, 'Wrong brand; customer requested Brand A');

-- Restock Order 1: Already received from BME Enterprises (+100 cement via trigger).
INSERT INTO restock_order (supplier_id, order_date, ordered_by, status) VALUES
  (1, '2026-10-30', 1, 'received');
INSERT INTO restock_item (restock_id, product_id, quantity_ordered, quantity_received) VALUES
  (1, 3, 100, 100);

-- Restock Order 2: Pending order at RSO Hardware (ready to click "Mark received" during demo).
INSERT INTO restock_order (supplier_id, order_date, ordered_by, status) VALUES
  (2, date('now', 'localtime'), 2, 'ordered');
INSERT INTO restock_item (restock_id, product_id, quantity_ordered, quantity_received) VALUES
  (2, 7, 20, 0), (2, 8, 15, 0);