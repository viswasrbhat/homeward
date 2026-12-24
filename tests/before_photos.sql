-- The tables as they were before photos and second approvers. A database made then has to keep working.

CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE customers(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, conversation TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'customer' CHECK(kind IN ('customer','guest','sample')),  -- a guest has a chat and nothing else
  email TEXT UNIQUE COLLATE NOCASE, password TEXT, google TEXT UNIQUE,  -- only customers have these
  key TEXT NOT NULL DEFAULT '',  -- changing it signs them out everywhere
  addresses TEXT NOT NULL DEFAULT '[]');

CREATE TABLE staff(
  name TEXT PRIMARY KEY, email TEXT UNIQUE COLLATE NOCASE, password TEXT, google TEXT UNIQUE,
  key TEXT NOT NULL DEFAULT '');

CREATE TABLE ended(session TEXT PRIMARY KEY, at TEXT NOT NULL);

CREATE TABLE purchases(
  id INTEGER PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(id),
  token TEXT NOT NULL,  -- made by the page, so pressing Pay twice buys once
  speed TEXT NOT NULL, paid_by TEXT NOT NULL, address TEXT NOT NULL,
  delivery INTEGER NOT NULL, total INTEGER NOT NULL, at TEXT NOT NULL,
  UNIQUE(customer_id, token));

CREATE TABLE orders(
  id INTEGER PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(id),
  item TEXT NOT NULL,
  amount INTEGER NOT NULL CHECK(amount > 0),
  ordered_on TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('processing','shipped','delivered','cancelled','refunded')),
  expected_on TEXT NOT NULL,  -- once delivered, the day it came
  final_sale INTEGER NOT NULL DEFAULT 0,
  purchase_id INTEGER REFERENCES purchases(id),  -- empty for the sample orders
  product TEXT, size TEXT NOT NULL DEFAULT '', qty INTEGER NOT NULL DEFAULT 1,
  delivery INTEGER NOT NULL DEFAULT 0,  -- its share of the fee, already in the amount
  stop INTEGER NOT NULL DEFAULT 0, moves_at REAL);
CREATE INDEX orders_by_customer ON orders(customer_id);

CREATE TABLE stops(
  order_id INTEGER NOT NULL REFERENCES orders(id), stop INTEGER NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY(order_id, stop));

CREATE TABLE reviews(
  product TEXT NOT NULL, customer_id TEXT NOT NULL REFERENCES customers(id),
  stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5), text TEXT NOT NULL, at TEXT NOT NULL,
  PRIMARY KEY(product, customer_id));

CREATE TABLE requests(
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('refund','cancel')),
  order_id INTEGER NOT NULL REFERENCES orders(id),
  customer_id TEXT NOT NULL REFERENCES customers(id),
  conversation TEXT NOT NULL,
  amount INTEGER NOT NULL,
  reason TEXT NOT NULL,
  said TEXT NOT NULL,
  checks TEXT NOT NULL,
  digest TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK(status IN ('pending','approved','rejected','paid','blocked')),
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, settled_at TEXT);
CREATE UNIQUE INDEX one_open_request ON requests(order_id) WHERE status IN ('pending','approved');

CREATE TABLE payments(
  id INTEGER PRIMARY KEY,
  request_id INTEGER NOT NULL UNIQUE REFERENCES requests(id),
  order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
  kind TEXT NOT NULL, amount INTEGER NOT NULL, paid_at TEXT NOT NULL);

CREATE TABLE cases(
  id INTEGER PRIMARY KEY,
  customer_id TEXT NOT NULL REFERENCES customers(id),
  conversation TEXT NOT NULL,
  order_id INTEGER REFERENCES orders(id),
  reason TEXT NOT NULL,
  said TEXT NOT NULL,
  summary TEXT NOT NULL, writer TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','closed')),
  created_at TEXT NOT NULL, closed_by TEXT, closed_at TEXT);

CREATE TABLE messages(
  id INTEGER PRIMARY KEY, conversation TEXT NOT NULL, customer_id TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('customer','agent','person','update')),
  author TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, extra TEXT NOT NULL DEFAULT '{}',
  at TEXT NOT NULL);
CREATE INDEX messages_by_conversation ON messages(conversation, id);

CREATE TABLE log(
  id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, ref TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', customer_id TEXT);

CREATE TRIGGER payment_needs_approval BEFORE INSERT ON payments
WHEN NOT EXISTS (
  SELECT 1 FROM requests r WHERE r.id = NEW.request_id AND r.order_id = NEW.order_id
    AND r.kind = NEW.kind AND r.amount = NEW.amount
    AND r.status = 'approved' AND r.decided_by IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'no approval on record'); END;

CREATE TRIGGER payments_never_change BEFORE UPDATE ON payments
BEGIN SELECT RAISE(ABORT, 'payments are append-only'); END;
CREATE TRIGGER payments_never_go BEFORE DELETE ON payments
BEGIN SELECT RAISE(ABORT, 'payments are append-only'); END;
CREATE TRIGGER log_never_changes BEFORE UPDATE ON log
BEGIN SELECT RAISE(ABORT, 'the log is append-only'); END;
CREATE TRIGGER log_never_goes BEFORE DELETE ON log
BEGIN SELECT RAISE(ABORT, 'the log is append-only'); END;

CREATE TRIGGER request_is_fixed
BEFORE UPDATE OF kind, order_id, customer_id, amount, digest, said ON requests
BEGIN SELECT RAISE(ABORT, 'a request cannot be edited'); END;

CREATE TRIGGER decided_once BEFORE UPDATE OF decided_by ON requests
WHEN OLD.decided_by IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'already decided'); END;

CREATE TRIGGER paid_back_needs_payment BEFORE UPDATE OF status ON orders
WHEN NEW.status = 'refunded' AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.order_id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'no payment on record'); END;
