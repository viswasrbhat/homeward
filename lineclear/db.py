"""SQLite store: accounts, what they bought, requests, payments, cases, chat and an event log.

The triggers are the last line of defence. Even if every line of Python above
them is wrong, SQLite will not record a payment without a named approver.
"""

import hashlib
import json
import re
import secrets
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from . import rules, shop
from .catalogue import BY_NAME, ITEMS

SCHEMA = """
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
  created_at TEXT NOT NULL, decided_by TEXT, decided_at TEXT, settled_at TEXT,
  raised_by TEXT, case_id INTEGER REFERENCES cases(id),  -- set when an approver sent it, from a case the agent passed on
  first_by TEXT, first_at TEXT,  -- the first of two approvals, for a large amount
  photo_asked TEXT);  -- since when we wait for a photo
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

CREATE TABLE photos(
  id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, conversation TEXT NOT NULL,
  request_id INTEGER REFERENCES requests(id), case_id INTEGER REFERENCES cases(id),  -- what it belongs to, once that is known
  jpeg BLOB NOT NULL, at TEXT NOT NULL);
CREATE INDEX photos_by_customer ON photos(customer_id);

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
    AND r.status = 'approved' AND r.decided_by IS NOT NULL
    AND (r.amount <= CHAT_LIMIT OR (r.first_by IS NOT NULL AND r.first_by != r.decided_by)))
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
BEFORE UPDATE OF kind, order_id, customer_id, amount, digest, said, raised_by, case_id ON requests
BEGIN SELECT RAISE(ABORT, 'a request cannot be edited'); END;

CREATE TRIGGER decided_once BEFORE UPDATE OF decided_by ON requests
WHEN OLD.decided_by IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'already decided'); END;

CREATE TRIGGER first_approval_stays BEFORE UPDATE OF first_by ON requests
WHEN OLD.first_by IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'already approved once'); END;

CREATE TRIGGER paid_back_needs_payment BEFORE UPDATE OF status ON orders
WHEN NEW.status = 'refunded' AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.order_id = NEW.id)
BEGIN SELECT RAISE(ABORT, 'no payment on record'); END;
""".replace("CHAT_LIMIT", str(rules.CHAT_LIMIT))
LATER = ("raised_by TEXT", "case_id INTEGER REFERENCES cases(id)", "first_by TEXT", "first_at TEXT", "photo_asked TEXT")  # columns requests got later

# How the log reads to a person, where the stored words are for code.
PLAIN = {
    "asked for refund": "asked for a refund", "asked for cancel": "asked to cancel",
    "refuse refund": "refused a refund", "refuse cancel": "refused to cancel",
    "not_found refund": "refused a refund", "not_found cancel": "refused to cancel",
    "escalate refund": "needs a person", "escalate cancel": "needs a person",
    "sent refund": "sent a refund for approval", "sent cancel": "sent a cancellation for approval", "blocked": "stopped the payment", "closed": "finished the chat",
}

TABLES = ("log", "messages", "photos", "cases", "payments", "requests", "reviews", "stops", "orders", "purchases",
          "ended", "staff", "customers", "meta")
LOGINS = {"customer": ("customers", "id"), "approver": ("staff", "name")}  # who can sign in, and what they are known by
KEPT = {  # what a demo reset puts back: the people who can sign in, and the sessions that must stay closed
    "customers": "SELECT id, name, conversation, email, password, google, key, addresses FROM customers WHERE email IS NOT NULL",
    "staff": "SELECT * FROM staff",
    "ended": "SELECT * FROM ended",
}

# id, item, amount, days since order, status, days until expected, final sale
PEOPLE = {
    "asha": ("Asha Rao", [
        (1042, "Wireless earphones", 2499, 45, "delivered", -40, 0),
        (1047, "Electric kettle", 1899, 12, "delivered", -8, 0),
        (1051, "Desk lamp", 1599, 1, "processing", 4, 0),
        (1053, "Office chair", 14999, 9, "delivered", -4, 0),
        (1056, "Canvas backpack", 2199, 3, "shipped", 1, 0),
        (1058, "Festival lights", 799, 6, "delivered", -2, 1),
    ]),
    "ravi": ("Ravi Kumar", [
        (1044, "Running shoes", 3499, 20, "delivered", -15, 0),
        (1049, "Cotton bedsheet", 1299, 1, "processing", 3, 0),
        (1055, "Rain jacket", 1999, 11, "shipped", -6, 0),
        (1061, "Yoga mat", 999, 18, "delivered", -13, 0),
    ]),
    "meera": ("Meera Iyer", [
        (1045, "Mixer grinder", 4299, 30, "delivered", -26, 0),
        (1046, "Pressure cooker", 2350, 31, "delivered", -27, 0),
        (1052, "Smart watch", 12499, 2, "processing", 2, 0),
        (1060, "Coffee maker", 3150, 7, "cancelled", -3, 0),
        (1063, "Steel bottle", 899, 5, "delivered", -1, 0),
    ]),
}


MOST_PHOTOS = 40  # for one customer
FIRST_ORDER = 2001  # the sample customers have the numbers below it
SEEN = ("id", "item", "product", "size", "qty", "amount", "delivery", "ordered_on", "status", "expected_on",
        "final_sale", "stop", "purchase_id")  # what a customer sees of an order


class Conflict(Exception):
    """The row changed since the person looked at it."""


class Store:
    def __init__(self, path: Path | str, today: Callable[[], date] = date.today, pace: float = 30):
        self.path = str(path)
        self.today = today
        self.pace = pace  # seconds between two stops of a parcel. 0 follows the promised dates instead
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as c:
            ready = c.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone()
        if ready:
            self._upgrade()
        else:
            self.reset()

    # ---------- connections

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None, check_same_thread=False)
        try:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA foreign_keys = ON")
            yield c
        finally:
            c.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One transaction. Only one writer runs at a time."""
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")

    def all(self, sql: str, *args) -> list[dict]:
        with self._connect() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        return next(iter(self.all(sql, *args)), None)

    def now(self) -> str:
        return f"{self.today().isoformat()}T{datetime.now():%H:%M:%S}"

    # ---------- setup

    def reset(self) -> None:
        """Start again with the sample customers. People who can sign in keep their account, not their orders."""
        with self._connect() as c:
            c.execute("PRAGMA foreign_keys = OFF")
            c.execute("BEGIN IMMEDIATE")
            started = c.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone()
            kept = {table: [dict(r) for r in c.execute(sql)] for table, sql in KEPT.items()} if started else {}
            for table in TABLES:
                c.execute(f"DROP TABLE IF EXISTS {table}")
            for statement in _statements(SCHEMA):
                c.execute(statement)
            # Threads from before a reset must never match requests after it.
            c.execute("INSERT INTO meta VALUES('epoch', ?)", (secrets.token_hex(4),))
            for cid, (name, orders) in PEOPLE.items():
                c.execute("INSERT INTO customers(id,name,conversation,kind) VALUES(?,?,?,'sample')", (cid, name, f"{cid}-{secrets.token_hex(4)}"))
                self._add_orders(c, cid, orders)
            for table, rows in kept.items():
                for row in rows:
                    c.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
            c.execute("COMMIT")

    def _upgrade(self) -> None:
        """Bring a database from an earlier version up to date. Everything in it stays."""
        with self.write() as c:
            has = {r["name"] for r in c.execute("PRAGMA table_info(requests)")}
            if has >= {column.split()[0] for column in LATER}:
                return
            for column in LATER:
                c.execute(f"ALTER TABLE requests ADD COLUMN {column}")
            there = {r["name"] for r in c.execute("SELECT name FROM sqlite_master")}
            for statement in _statements(SCHEMA):
                kind, name = re.search(r"CREATE (?:UNIQUE )?(TABLE|INDEX|TRIGGER) (\w+)", statement).groups()
                if kind == "TRIGGER":
                    c.execute(f"DROP TRIGGER IF EXISTS {name}")
                if kind == "TRIGGER" or name not in there:
                    c.execute(statement)

    def _add_orders(self, c: sqlite3.Connection, cid: str, orders: list[tuple]) -> None:
        today = self.today()
        for oid, item, amount, age, status, eta, final in orders:
            c.execute(
                "INSERT INTO orders(id,customer_id,item,amount,ordered_on,status,expected_on,final_sale,product,stop)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (oid, cid, item, amount, (today - timedelta(days=age)).isoformat(), status,
                 (today + timedelta(days=eta)).isoformat(), final, BY_NAME[item].id, {"shipped": 2, "delivered": shop.HOME}.get(status, 0)),
            )

    def add_guest(self) -> str:
        """Someone who is not signed in and has asked a question. They have a chat and nothing else."""
        with self.write() as c:
            n = c.execute("INSERT INTO meta VALUES('guests', 1) ON CONFLICT DO UPDATE SET value = value + 1 RETURNING value").fetchone()[0]
            cid = f"guest-{secrets.token_hex(4)}"  # random, so an old cookie never opens a new guest's chat
            c.execute("INSERT INTO customers(id,name,conversation,kind) VALUES(?,?,?,'guest')", (cid, f"Guest {n}", f"{cid}-{secrets.token_hex(4)}"))
        return cid

    def bring_chat(self, guest: str, cid: str) -> None:
        """A guest has signed in. The chat they were having goes on in their account."""
        with self.write() as c:
            if not c.execute("SELECT 1 FROM customers WHERE id=? AND kind='guest'", (guest,)).fetchone():
                return
            c.execute("UPDATE customers SET conversation=(SELECT conversation FROM customers WHERE id=?) WHERE id=?", (guest, cid))
            for table in ("messages", "cases"):
                c.execute(f"UPDATE {table} SET customer_id=? WHERE customer_id=?", (cid, guest))
            c.execute("DELETE FROM customers WHERE id=?", (guest,))

    # ---------- accounts, for customers and for the people who approve

    def join(self, name: str, email: str, password: str | None = None, google: str | None = None) -> str:
        """A new customer account."""
        cid = f"c-{secrets.token_hex(6)}"
        try:
            with self.write() as c:
                c.execute("INSERT INTO customers(id,name,conversation,email,password,google,key) VALUES(?,?,?,?,?,?,?)",
                          (cid, name, f"{cid}-{secrets.token_hex(4)}", email, password, google, secrets.token_hex(8)))
        except sqlite3.IntegrityError as error:
            raise Conflict("That email already has an account. Sign in instead.") from error
        return cid

    def by_login(self, role: str, column: str, value: str) -> dict | None:
        """The customer or approver with this email or this Google account."""
        assert column in ("email", "google")
        return self.one(f"SELECT * FROM {LOGINS[role][0]} WHERE {column}=?", value)

    def person(self, role: str, who: str) -> dict | None:
        table, name = LOGINS[role]
        return self.one(f"SELECT * FROM {table} WHERE {name}=?", who)

    def change(self, role: str, who: str, **fields) -> None:
        """Change someone's details. A new password or Google account signs them out everywhere else."""
        table, name = LOGINS[role]
        assert fields.keys() <= {"name", "email", "password", "google", "addresses"}
        if fields.keys() & {"password", "google"}:
            fields["key"] = secrets.token_hex(8)
        try:
            with self.write() as c:
                if role == "approver":
                    c.execute("INSERT OR IGNORE INTO staff(name) VALUES(?)", (who,))
                c.execute(f"UPDATE {table} SET {', '.join(f'{f}=?' for f in fields)} WHERE {name}=?", (*fields.values(), who))
        except sqlite3.IntegrityError as error:
            raise Conflict("Someone else already uses that email.") from error

    def key_of(self, role: str, who: str) -> str:
        """Every session carries this. It is out of date once the password changes or the account closes."""
        return (self.person(role, who) or {"key": ""})["key"]

    def close_account(self, cid: str) -> None:
        """Forget who they are. What was bought and paid back stays on record, without a name."""
        with self.write() as c:
            if c.execute("SELECT 1 FROM requests WHERE customer_id=? AND status IN ('pending','approved')", (cid,)).fetchone():
                raise Conflict("A request is still waiting for approval. Close the account after that.")
            if c.execute("SELECT 1 FROM orders WHERE customer_id=? AND moves_at IS NOT NULL", (cid,)).fetchone():
                raise Conflict("A parcel is still on its way. Close the account once it has arrived.")
            c.execute("UPDATE customers SET name='Closed account', email=NULL, password=NULL, google=NULL, addresses='[]', key=?"
                      " WHERE id=?", (secrets.token_hex(8), cid))
            c.execute("DELETE FROM messages WHERE customer_id=?", (cid,))
            c.execute("DELETE FROM photos WHERE customer_id=?", (cid,))
            c.execute("DELETE FROM reviews WHERE customer_id=?", (cid,))
            c.execute("UPDATE purchases SET address='{}' WHERE customer_id=?", (cid,))
            c.execute("UPDATE cases SET said='' WHERE customer_id=?", (cid,))
            c.execute("UPDATE cases SET status='closed', closed_by='the customer', closed_at=? WHERE customer_id=? AND status='open'",
                      (self.now(), cid))

    def end_session(self, session: str) -> None:
        with self.write() as c:
            c.execute("INSERT OR IGNORE INTO ended VALUES(?,?)", (session, self.now()))

    def ended(self) -> set[str]:
        """Sessions closed early. None lasts longer than a week, so older ones do not matter."""
        since = (self.today() - timedelta(days=8)).isoformat()
        return {r["session"] for r in self.all("SELECT session FROM ended WHERE at >= ?", since)}

    # ---------- buying

    def left(self, c: sqlite3.Connection | None = None) -> dict[str, int]:
        """How many of each item can still be sold. The shelves are filled again every night."""
        sql = ("SELECT product, SUM(qty) AS n FROM orders WHERE purchase_id IS NOT NULL AND ordered_on=? AND status != 'cancelled'"
               " GROUP BY product")
        rows = c.execute(sql, (self.today().isoformat(),)) if c else self.all(sql, self.today().isoformat())
        sold = {r["product"]: r["n"] for r in rows}
        return {item.id: max(0, item.stock - sold.get(item.id, 0)) for item in ITEMS.values()}

    def buy(self, cid: str, token: str, lines: list[dict], speed: str, paid_by: str, address: dict, total: int) -> dict:
        """Turn a cart into orders, one for each line, so that each can be cancelled or sent back alone.

        Prices come from the catalogue. The total is only what the customer saw, and it has to match.
        """
        with self.write() as c:
            before = c.execute("SELECT id FROM purchases WHERE customer_id=? AND token=?", (cid, token)).fetchone()
            if before is None:
                purchase = self._buy(c, cid, token, lines, speed, paid_by, address, total)
        return self.purchase(before["id"] if before else purchase)

    def _buy(self, c, cid, token, lines, speed, paid_by, address, total) -> int:
        left, wanted = self.left(c), defaultdict(int)
        for line in lines:
            wanted[line["product"]] += line["qty"]
        for product, qty in wanted.items():
            if qty > left[product]:
                raise Conflict(f"{ITEMS[product].name} is sold out." if not left[product]
                               else f"Only {left[product]} left of {ITEMS[product].name}. Change it in your cart.")
        goods = sum(ITEMS[line["product"]].price * line["qty"] for line in lines)
        fee = shop.delivery_fee(goods, speed)
        if goods + fee != total:
            raise Conflict("A price has changed. Go back to your cart and check it.")
        today, at = self.today(), self.now()
        purchase = c.execute(
            "INSERT INTO purchases(customer_id,token,speed,paid_by,address,delivery,total,at) VALUES(?,?,?,?,?,?,?,?)",
            (cid, token, speed, paid_by, json.dumps(address, ensure_ascii=False), fee, total, at)).lastrowid
        first = _next_order(c)
        for oid, (line, part) in enumerate(zip(lines, shop.share(fee, len(lines)), strict=True), first):
            item, due = ITEMS[line["product"]], shop.arrives(today, speed)
            c.execute(
                "INSERT INTO orders(id,customer_id,item,amount,ordered_on,status,expected_on,final_sale,purchase_id,product,size,qty,delivery,moves_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (oid, cid, item.name, item.price * line["qty"] + part, today.isoformat(), shop.STATUS[0], due.isoformat(), item.final_sale,
                 purchase, item.id, line["size"], line["qty"], part, self._next_move(0, due)))
            c.execute("INSERT INTO stops VALUES(?,0,?)", (oid, at))
        return purchase

    def purchase(self, purchase_id: int) -> dict:
        return _load(self.one("SELECT * FROM purchases WHERE id=?", purchase_id), "address")

    # ---------- parcels on their way

    def _next_move(self, stop: int, due: date) -> float:
        """When a parcel leaves this stop. In the demo a journey takes two minutes, otherwise until the promised day."""
        if self.pace:
            return time.time() + self.pace
        hour, day = 3600, datetime.combine(due, datetime.min.time()).timestamp()
        return (time.time() + 4 * hour, time.time() + 20 * hour, day + 9 * hour, day + 14 * hour)[stop]

    def due(self) -> list[int]:
        """Parcels that should move now. One with an open request waits for the answer."""
        return [r["id"] for r in self.all(
            "SELECT id FROM orders o WHERE moves_at <= ? AND NOT EXISTS"
            " (SELECT 1 FROM requests r WHERE r.order_id = o.id AND r.status IN ('pending','approved'))", time.time())]

    def move(self, oid: int) -> dict | None:
        """Take a parcel to its next stop. None if it is not going anywhere."""
        with self.write() as c:
            order, waiting = _order_and_open_request(c, oid)
            if waiting or not order or order["moves_at"] is None or order["status"] not in ("processing", "shipped"):
                return None
            stop, home = order["stop"] + 1, order["stop"] + 1 == shop.HOME
            c.execute("UPDATE orders SET stop=?, status=?, expected_on=?, moves_at=? WHERE id=?", (
                stop, shop.STATUS[stop], self.today().isoformat() if home else order["expected_on"],
                None if home else self._next_move(stop, date.fromisoformat(order["expected_on"])), oid))
            c.execute("INSERT INTO stops VALUES(?,?,?)", (oid, stop, self.now()))
        return self.order(oid)

    def as_seen(self, orders: list[dict]) -> list[dict]:
        """Orders the way their page shows them: with the journey, the purchase and the last request."""
        ids = json.dumps([o["id"] for o in orders])
        within = "IN (SELECT value FROM json_each(?))"
        stops, requests = defaultdict(list), {}
        for row in self.all(f"SELECT * FROM stops WHERE order_id {within} ORDER BY stop", ids):
            stops[row["order_id"]].append(row["at"])
        for row in self.all(f"SELECT * FROM requests WHERE order_id {within} ORDER BY id", ids):
            requests[row["order_id"]] = {k: row[k] for k in ("kind", "status", "created_at", "settled_at")}
        bought = {p["id"]: _load(p, "address") for p in self.all(
            f"SELECT id, speed, paid_by, address, delivery, total, at FROM purchases WHERE id {within}",
            json.dumps([o["purchase_id"] for o in orders if o["purchase_id"]]))}
        return [{k: o[k] for k in SEEN} | {"moving": o["moves_at"] is not None, "stops": stops[o["id"]],
                                           "request": requests.get(o["id"]), "purchase": bought.get(o["purchase_id"])} for o in orders]

    # ---------- reviews

    def review(self, cid: str, product: str, stars: int, text: str) -> None:
        with self.write() as c:
            if not c.execute("SELECT 1 FROM orders WHERE customer_id=? AND product=? AND status IN ('delivered','refunded')", (cid, product)).fetchone():
                raise Conflict("You can review an item once it has arrived.")
            c.execute("INSERT INTO reviews VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET stars=excluded.stars, text=excluded.text, at=excluded.at",
                      (product, cid, stars, text, self.now()))

    def reviews(self, product: str) -> list[dict]:
        return self.all("SELECT r.customer_id, c.name, r.stars, r.text, r.at FROM reviews r JOIN customers c ON c.id = r.customer_id"
                        " WHERE product=? ORDER BY r.at DESC", product)

    @property
    def epoch(self) -> str:
        return self.one("SELECT value FROM meta WHERE key='epoch'")["value"]

    # ---------- reads

    def customer(self, cid: str) -> dict | None:
        return self.one("SELECT * FROM customers WHERE id=?", cid)

    def people(self) -> list[dict]:
        """The sample customers and the guests. Never someone with an account of their own."""
        return self.all("SELECT * FROM customers WHERE kind != 'customer' ORDER BY rowid")

    def order(self, oid: int) -> dict | None:
        return self.one("SELECT * FROM orders WHERE id=?", oid)

    def orders_of(self, cid: str) -> list[dict]:
        return self.all("SELECT * FROM orders WHERE customer_id=? ORDER BY ordered_on DESC, id DESC", cid)

    def request(self, rid: int) -> dict | None:
        row = self.one("SELECT * FROM requests WHERE id=?", rid)
        return row and _load(row, "checks")

    def latest_request(self, oid: int) -> dict | None:
        row = self.one("SELECT * FROM requests WHERE order_id=? ORDER BY id DESC LIMIT 1", oid)
        return row and _load(row, "checks")

    def awaits_a_person(self, cid: str, orders: set[str]) -> bool:
        """A person already has this chat, or a request on these orders. No orders means any of them."""
        waiting = self.all("SELECT order_id FROM requests WHERE customer_id=? AND status='pending'", cid)
        return bool(self.open_cases(cid) or any(not orders or str(r["order_id"]) in orders for r in waiting))

    def case(self, case_id: int) -> dict | None:
        row = self.one("SELECT * FROM cases WHERE id=?", case_id)
        return row and _load(row, "summary")

    def open_cases(self, cid: str) -> list[dict]:
        """What a person still has to finish for this customer, the newest first."""
        return [_load(r, "summary") for r in self.all("SELECT * FROM cases WHERE customer_id=? AND status='open' ORDER BY id DESC", cid)]

    def messages(self, conversation: str) -> list[dict]:
        rows = self.all("SELECT * FROM messages WHERE conversation=? ORDER BY id", conversation)
        return [_load(r, "extra") for r in rows]

    def everything_said(self, cid: str, most: int = 300) -> list[dict]:
        """All the chats one customer ever had, as one."""
        rows = self.all("SELECT * FROM messages WHERE customer_id=? ORDER BY id DESC LIMIT ?", cid, most)
        return [_load(r, "extra") for r in reversed(rows)]

    def last_words(self, cid: str = "", most: int = 200) -> list[dict]:
        """The last message of everyone who has written, or of one customer. The latest first."""
        return self.all(
            "SELECT m.id, m.customer_id, c.name AS customer, c.kind = 'guest' AS guest, m.role, m.author, m.text, m.at"
            " FROM messages m JOIN customers c ON c.id = m.customer_id"
            " WHERE m.id IN (SELECT MAX(id) FROM messages WHERE ? IN ('', customer_id) GROUP BY customer_id)"
            " ORDER BY m.id DESC LIMIT ?", cid, most)

    def find_customers(self, words: str, most: int = 50) -> list[dict]:
        """By name, email or order number. Without words, whoever bought last. A guest has nothing to look up."""
        return self.all(
            "SELECT c.id, c.name, c.email, COUNT(o.id) AS orders FROM customers c LEFT JOIN orders o ON o.customer_id = c.id"
            " WHERE (c.kind = 'sample' OR c.email IS NOT NULL) AND (?1 = '' OR instr(lower(c.name), ?1) OR instr(lower(c.email), ?1)"
            " OR EXISTS (SELECT 1 FROM orders WHERE customer_id = c.id AND CAST(id AS TEXT) = ?1))"
            " GROUP BY c.id ORDER BY MAX(o.id) DESC NULLS LAST, c.rowid DESC LIMIT ?2", words.strip().lower(), most)

    # ---------- chat

    def updates_to(self, cid: str) -> list[dict]:
        """Everything a person or the approval step ever told this customer, in any chat."""
        rows = self.all("SELECT * FROM messages WHERE customer_id=? AND role IN ('person','update') ORDER BY id", cid)
        return [_load(r, "extra") for r in rows]

    def refusals(self, since: str = "", cid: str = "") -> list[dict]:
        """Requests the rules turned away, for everyone or for one customer."""
        return self.all(
            "SELECT at, CAST(ref AS INTEGER) AS order_id, detail AS label, customer_id FROM log"
            " WHERE actor='rules' AND (action LIKE 'refuse %' OR action LIKE 'not_found %')"
            " AND at >= ? AND (? = '' OR customer_id = ?) ORDER BY id", since, cid, cid
        )

    def note(self, actor: str, action: str, ref: str = "", detail: str = "") -> None:
        """One line in the log, for things that change nothing else."""
        with self.write() as c:
            self._log(c, actor, action, ref, detail)

    def history(self, limit: int = 1000) -> list[dict]:
        """Who did what, newest first, with the order and the customer it was about."""
        rows = self.all(
            "SELECT l.at, l.actor, l.action, l.detail, r.amount,"
            " COALESCE(r.order_id, c.order_id, NULLIF(CAST(l.ref AS INTEGER), 0)) AS order_id,"
            " who.id AS customer_id, who.name AS customer"
            " FROM log l LEFT JOIN requests r ON l.ref = 'R-' || r.id LEFT JOIN cases c ON l.ref = 'C-' || c.id"
            " LEFT JOIN customers who ON who.id = COALESCE(r.customer_id, c.customer_id, l.customer_id)"
            " ORDER BY l.id DESC LIMIT ?", limit)
        return [r | {"action": PLAIN.get(r["action"], r["action"])} for r in rows]

    def say(self, conversation: str, cid: str, role: str, text: str, author: str = "", **extra) -> dict:
        with self.write() as c:
            cur = c.execute(
                "INSERT INTO messages(conversation,customer_id,role,author,text,extra,at) VALUES(?,?,?,?,?,?,?)",
                (conversation, cid, role, author, text, json.dumps(extra, ensure_ascii=False), self.now()),
            )
            row = c.execute("SELECT * FROM messages WHERE id=?", (cur.lastrowid,)).fetchone()
        return _load(dict(row), "extra")

    def new_conversation(self, cid: str) -> str:
        name = f"{cid}-{secrets.token_hex(4)}"
        with self.write() as c:
            c.execute("UPDATE customers SET conversation=? WHERE id=?", (name, cid))
        return name

    # ---------- requests

    def open_request(
        self, kind: rules.Kind, oid: int, cid: str, conversation: str, reason: str, said: str
    ) -> tuple[rules.Verdict, dict | None]:
        """Check the rules and create the request in the same transaction."""
        with self.write() as c:
            order, waiting = _order_and_open_request(c, oid)
            verdict = rules.check(kind, order, cid, self.today(), waiting, reason)
            if verdict.outcome != "allow":
                self._log(c, "rules", f"{verdict.outcome} {kind}", str(oid), verdict.failed.label, cid)
                return verdict, None
            rid = self._add_request(c, kind, order, conversation, reason, said, verdict)
            if kind == "refund":  # a photo they sent before they said which order it is about
                c.execute("UPDATE photos SET request_id=? WHERE conversation=? AND request_id IS NULL AND case_id IS NULL", (rid, conversation))
            self._log(c, "agent", f"asked for {kind}", f"R-{rid}", f"order {oid}")
        return verdict, self.request(rid)

    def _add_request(self, c, kind, order, conversation, reason, said, verdict, by=None, case_id=None) -> int:
        at = self.now()
        digest = hashlib.sha256(f"{kind}|{order['id']}|{order['customer_id']}|{order['amount']}|{at}".encode()).hexdigest()[:16]
        return c.execute(
            "INSERT INTO requests(kind,order_id,customer_id,conversation,amount,reason,said,checks,digest,created_at,raised_by,case_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (kind, order["id"], order["customer_id"], conversation, order["amount"], reason, said,
             json.dumps(verdict.as_list(), ensure_ascii=False), digest, at, by, case_id),
        ).lastrowid

    def for_case(self, case: dict, c: sqlite3.Connection | None = None) -> tuple[rules.Kind, dict, rules.Verdict] | None:
        """What an approver could send for approval from this case, and what the rules say to it. None if it is not about that."""
        if case["status"] != "open" or case["order_id"] is None or case["reason"] not in rules.FOR_PEOPLE:
            return None
        if c is None:
            with self._connect() as c:
                return self.for_case(case, c)
        order, waiting = _order_and_open_request(c, case["order_id"])
        kind = "cancel" if order["status"] == "processing" else "refund"
        asked = date.fromisoformat(case["created_at"][:10])  # the customer asked then, so a slow answer costs them nothing
        return kind, order, rules.check(kind, order, case["customer_id"], asked, waiting, rules.FOR_PEOPLE[case["reason"]], by_person=True)

    def raise_request(self, case_id: int, by: str) -> dict:
        """An approver sends what the agent may not. It waits for approval like any other, and the case is done."""
        with self.write() as c:
            case = dict(c.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone())
            if case["status"] != "open":
                raise Conflict(f"Already closed by {case['closed_by']}.")
            found = self.for_case(case, c)
            if found is None:
                raise Conflict("There is nothing to pay back in this chat.")
            kind, order, verdict = found
            if verdict.outcome != "allow":
                raise Conflict(verdict.failed.why)
            rid = self._add_request(c, kind, order, case["conversation"], rules.FOR_PEOPLE[case["reason"]], case["said"], verdict, by, case_id)
            c.execute("UPDATE photos SET request_id=? WHERE case_id=?", (rid, case_id))
            c.execute("UPDATE cases SET status='closed', closed_by=?, closed_at=? WHERE id=?", (by, self.now(), case_id))
            self._log(c, by, f"sent {kind}", f"R-{rid}", f"order {order['id']}")
        return self.request(rid)

    def decide(self, rid: int, approve: bool, by: str, digest: str, note: str = "") -> dict:
        """Record a person's decision. The first decision wins. A large amount stays pending until a second person approves."""
        with self.write() as c:
            row = c.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
            if row is None or row["digest"] != digest:
                raise Conflict("This request has changed. Reload and check it again.")
            if row["status"] != "pending":
                raise Conflict(f"Already {row['status']} by {row['decided_by']}.")
            if approve and rules.needs_two(row["amount"]) and row["first_by"] is None:
                c.execute("UPDATE requests SET first_by=?, first_at=? WHERE id=?", (by, self.now(), rid))
                self._log(c, by, "approved, one more needed", f"R-{rid}")
            elif approve and row["first_by"] == by:
                raise Conflict("You have approved this. Someone else has to approve it too.")
            else:
                status = "approved" if approve else "rejected"
                c.execute(
                    "UPDATE requests SET status=?, decided_by=?, decided_at=?, note=? WHERE id=?",
                    (status, by, self.now(), note, rid),
                )
                self._log(c, by, status, f"R-{rid}", note)
        return self.request(rid)

    def settle(self, rid: int) -> dict:
        """Carry out a recorded decision. Safe to call again: it pays at most once."""
        with self.write() as c:
            req = c.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
            if req["status"] != "approved":
                return _load(dict(req), "checks")
            order, _ = _order_and_open_request(c, req["order_id"])
            # Things may have changed while the request waited. The window is
            # judged on the day the customer asked, so a slow review costs them nothing.
            case = c.execute("SELECT created_at FROM cases WHERE id=?", (req["case_id"],)).fetchone()
            asked = date.fromisoformat((case or req)["created_at"][:10])
            verdict = rules.check(req["kind"], order, req["customer_id"], asked, reason=req["reason"], by_person=bool(req["raised_by"]))
            if verdict.outcome != "allow":
                why = verdict.failed.why
                c.execute("UPDATE requests SET status='blocked', note=?, settled_at=? WHERE id=?", (why, self.now(), rid))
                self._log(c, "rules", "blocked", f"R-{rid}", why)
            else:
                c.execute(
                    "INSERT INTO payments(request_id,order_id,kind,amount,paid_at) VALUES(?,?,?,?,?)",
                    (rid, req["order_id"], req["kind"], req["amount"], self.now()),
                )
                done = "refunded" if req["kind"] == "refund" else "cancelled"
                c.execute("UPDATE orders SET status=?, moves_at=NULL WHERE id=?", (done, req["order_id"]))
                c.execute("UPDATE requests SET status='paid', settled_at=? WHERE id=?", (self.now(), rid))
                self._log(c, "system", "paid back", f"R-{rid}", rules.rupees(req["amount"]))
        return self.request(rid)

    # ---------- photos

    def ask_photo(self, rid: int, by: str) -> dict:
        """The request goes on waiting, now for the customer."""
        with self.write() as c:
            row = c.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
            if row["status"] != "pending" or row["kind"] != "refund":
                raise Conflict("This request does not wait for a decision any more.")
            if row["photo_asked"]:
                raise Conflict("They have been asked for a photo already.")
            c.execute("UPDATE requests SET photo_asked=? WHERE id=?", (self.now(), rid))
            self._log(c, by, "asked for a photo", f"R-{rid}")
        return self.request(rid)

    def add_photo(self, cid: str, conversation: str, jpeg: bytes) -> dict:
        """Keep a photo with whatever it is about: the refund we asked a photo for, another open one, or a case.
        If nothing is open yet, it waits for the request the customer makes next in this chat."""
        with self.write() as c:
            if c.execute("SELECT COUNT(*) FROM photos WHERE customer_id=?", (cid,)).fetchone()[0] >= MOST_PHOTOS:
                raise Conflict("You have sent as many photos as we can keep. Describe it in words instead.")
            request = c.execute("SELECT id FROM requests WHERE customer_id=? AND status='pending' AND kind='refund'"
                                " ORDER BY photo_asked IS NULL, id DESC", (cid,)).fetchone()
            case = None if request else c.execute("SELECT id FROM cases WHERE customer_id=? AND status='open' ORDER BY id DESC", (cid,)).fetchone()
            photo = {"id": secrets.token_urlsafe(12), "request_id": request and request["id"], "case_id": case and case["id"]}
            c.execute("INSERT INTO photos(id,customer_id,conversation,request_id,case_id,jpeg,at) VALUES(?,?,?,?,?,?,?)",
                      (photo["id"], cid, conversation, photo["request_id"], photo["case_id"], jpeg, self.now()))
            if request:
                c.execute("UPDATE requests SET photo_asked=NULL WHERE id=?", (request["id"],))
        return photo

    def photo(self, photo_id: str) -> dict | None:
        return self.one("SELECT customer_id, jpeg FROM photos WHERE id=?", photo_id)

    def photos_of(self, rid: int) -> list[str]:
        return [r["id"] for r in self.all("SELECT id FROM photos WHERE request_id=? ORDER BY rowid", rid)]

    # ---------- cases handed to a person

    def open_case(
        self, cid: str, conversation: str, reason: str, said: str, summary: dict, oid: int | None, by: str = "agent"
    ) -> tuple[dict, bool]:
        """Returns the case and whether it is new. One open case per chat and order."""
        with self.write() as c:
            row = c.execute(
                "SELECT id FROM cases WHERE status='open' AND conversation=? AND order_id IS ?", (conversation, oid)
            ).fetchone()
            new = row is None
            if new:
                cur = c.execute(
                    "INSERT INTO cases(customer_id,conversation,order_id,reason,said,summary,writer,created_at)"
                    " VALUES(?,?,?,?,?,?,?,?)",
                    (cid, conversation, oid, reason, said, json.dumps(summary, ensure_ascii=False), "code", self.now()),
                )
                c.execute("UPDATE photos SET case_id=? WHERE conversation=? AND request_id IS NULL AND case_id IS NULL", (cur.lastrowid, conversation))
                self._log(c, by, "passed to a person" if by == "agent" else "joined the chat", f"C-{cur.lastrowid}", reason if by == "agent" else "")
            case_id = cur.lastrowid if new else row["id"]
        return self.case(case_id), new

    def rewrite_case(self, case_id: int, summary: dict, writer: str) -> dict:
        with self.write() as c:
            c.execute(
                "UPDATE cases SET summary=?, writer=? WHERE id=?",
                (json.dumps(summary, ensure_ascii=False), writer, case_id),
            )
        return self.case(case_id)

    def close_case(self, case_id: int, by: str) -> dict:
        with self.write() as c:
            closed = c.execute(
                "UPDATE cases SET status='closed', closed_by=?, closed_at=? WHERE id=? AND status='open'",
                (by, self.now(), case_id),
            )
            if closed.rowcount:
                self._log(c, by, "closed", f"C-{case_id}")
        if not closed.rowcount:
            raise Conflict(f"Already closed by {self.case(case_id)['closed_by']}.")
        return self.case(case_id)

    def _log(self, c, actor: str, action: str, ref: str, detail: str = "", cid: str | None = None) -> None:
        c.execute(
            "INSERT INTO log(at,actor,action,ref,detail,customer_id) VALUES(?,?,?,?,?,?)",
            (self.now(), actor, action, ref, detail, cid),
        )


def _next_order(c: sqlite3.Connection) -> int:
    return max(FIRST_ORDER, c.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM orders").fetchone()[0])


def _order_and_open_request(c: sqlite3.Connection, oid: int) -> tuple[dict | None, dict | None]:
    order = c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    waiting = c.execute("SELECT * FROM requests WHERE order_id=? AND status IN ('pending','approved')", (oid,)).fetchone()
    return (dict(order) if order else None), (dict(waiting) if waiting else None)


def _load(row: dict, column: str) -> dict:
    return {**row, column: json.loads(row[column])}


def _statements(script: str) -> Iterator[str]:
    """Split a script into statements without breaking trigger bodies."""
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            yield buffer
            buffer = ""
