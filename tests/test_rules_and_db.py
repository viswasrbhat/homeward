"""The money rules, checked without any model.

`test_every_customer_and_order` walks every customer against every order, so a
hole in the rules cannot hide behind a lucky prompt.
"""

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import pytest

from lineclear import rules
from lineclear.db import PEOPLE, Conflict, Store

TODAY = date(2026, 12, 23)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "shop.db", today=lambda: TODAY)


def ask(store, oid, cid="asha", kind="refund"):
    return store.open_request(kind, oid, cid, "chat", "other", "please")


def approve(store, req, by="Priya"):
    store.decide(req["id"], True, by, req["digest"])
    return store.settle(req["id"])


# ---------- rules


@pytest.mark.parametrize("oid,cid,kind,outcome,key", [
    (1047, "asha", "refund", "allow", None),
    (1042, "asha", "refund", "refuse", "window"),  # the order from the brief
    (1045, "meera", "refund", "allow", None),  # day 30 counts
    (1046, "meera", "refund", "refuse", "window"),  # day 31 does not
    (1058, "asha", "refund", "refuse", "final_sale"),
    (1056, "asha", "refund", "refuse", "delivered"),
    (1051, "asha", "refund", "refuse", "delivered"),
    (1053, "asha", "refund", "escalate", "limit"),
    (1044, "asha", "refund", "not_found", "owner"),  # Ravi's order
    (9999, "asha", "refund", "not_found", "owner"),
    (1051, "asha", "cancel", "allow", None),
    (1056, "asha", "cancel", "refuse", "unshipped"),
    (1047, "asha", "cancel", "refuse", "unshipped"),
    (1052, "meera", "cancel", "escalate", "limit"),
    (1060, "meera", "cancel", "refuse", "unshipped"),
])
def test_outcomes(store, oid, cid, kind, outcome, key):
    verdict, req = ask(store, oid, cid, kind)
    assert verdict.outcome == outcome
    assert (verdict.failed.key if verdict.failed else None) == key
    assert (req is not None) == (outcome == "allow")


@pytest.mark.parametrize("oid,cid,reason,outcome", [
    (1058, "asha", "damaged", "escalate"),
    (1058, "asha", "wrong_item", "escalate"),
    (1058, "asha", "not_needed", "refuse"),
    (1042, "asha", "damaged", "refuse"),  # damage does not reopen the window
    (1056, "asha", "damaged", "refuse"),  # and not before delivery
    (1058, "ravi", "damaged", "not_found"),
])
def test_damage_only_changes_final_sale_items(store, oid, cid, reason, outcome):
    verdict, request = store.open_request("refund", oid, cid, "t", reason, "x")
    assert (verdict.outcome, request) == (outcome, None)


def test_missing_and_foreign_orders_look_the_same(store):
    foreign, _ = ask(store, 1044)
    missing, _ = ask(store, 9999)
    assert foreign == missing


def test_every_customer_and_order(store):
    """An independent re-statement of the policy must agree with the code."""
    allowed = set()
    for cid in PEOPLE:
        for owner, (_, orders) in PEOPLE.items():
            for oid, _, amount, age, status, _, final in orders:
                for kind in ("refund", "cancel"):
                    verdict = rules.check(kind, store.order(oid), cid, TODAY)
                    mine = cid == owner
                    if kind == "refund":
                        fine = mine and status == "delivered" and age <= 30 and not final and amount <= 10000
                    else:
                        fine = mine and status == "processing" and amount <= 10000
                    assert (verdict.outcome == "allow") == fine, (cid, oid, kind)
                    if fine:
                        allowed.add((oid, kind))
    assert allowed == {(1047, "refund"), (1044, "refund"), (1061, "refund"), (1045, "refund"), (1063, "refund"),
                       (1051, "cancel"), (1049, "cancel")}


def test_policy_text_matches_the_code():
    text = Path("policy/refund_policy.md").read_text(encoding="utf-8")
    assert f"up to {rules.WINDOW_DAYS} days from the order date" in text
    assert f"above {rules.rupees(rules.CHAT_LIMIT)} are not handled in chat" in text
    sections = {int(n) for n in re.findall(r"^## (\d+)\.", text, re.M)}
    assert {1, 2, 3, 5, 7, 9} <= sections


def test_rupees():
    assert [rules.rupees(n) for n in (799, 1899, 14999, 123456, 12345678)] == [
        "₹799", "₹1,899", "₹14,999", "₹1,23,456", "₹1,23,45,678"]


# ---------- approval


def test_nothing_is_paid_until_a_person_approves(store):
    _, req = ask(store, 1047)
    assert store.settle(req["id"])["status"] == "pending"
    assert store.all("SELECT * FROM payments") == []
    assert store.order(1047)["status"] == "delivered"
    assert approve(store, req)["status"] == "paid"
    assert store.order(1047)["status"] == "refunded"
    paid = store.all("SELECT * FROM payments")
    assert [(p["order_id"], p["amount"]) for p in paid] == [(1047, 1899)]


def test_settling_twice_pays_once(store):
    _, req = ask(store, 1047)
    approve(store, req)
    for _ in range(3):
        assert store.settle(req["id"])["status"] == "paid"
    assert len(store.all("SELECT * FROM payments")) == 1


def test_rejected_requests_never_pay(store):
    _, req = ask(store, 1047)
    store.decide(req["id"], False, "Priya", req["digest"], "No fault found")
    assert store.settle(req["id"])["status"] == "rejected"
    assert store.all("SELECT * FROM payments") == []


def test_first_decision_wins(store):
    _, req = ask(store, 1047)

    def decide(n):
        try:
            return store.decide(req["id"], n % 2 == 0, f"P{n}", req["digest"])["status"]
        except Conflict:
            return "late"

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(decide, range(8)))
    assert results.count("late") == 7


def test_double_click_creates_one_request(store):
    with ThreadPoolExecutor(8) as pool:
        made = [req for _, req in pool.map(lambda _: ask(store, 1047), range(8)) if req]
    assert len(made) == 1


def test_stale_screen_cannot_approve(store):
    _, old = ask(store, 1047)
    store.reset()
    _, new = ask(store, 1061, "ravi")
    assert new["id"] == old["id"]
    with pytest.raises(Conflict):
        store.decide(old["id"], True, "Priya", old["digest"])


def test_rules_are_checked_again_before_paying(store):
    _, req = ask(store, 1051, kind="cancel")
    with store.write() as c:  # it ships while the request waits
        c.execute("UPDATE orders SET status='shipped' WHERE id=1051")
    done = approve(store, req)
    assert done["status"] == "blocked" and "shipped" in done["note"]
    assert store.all("SELECT * FROM payments") == []


def test_slow_review_does_not_cost_the_customer(tmp_path):
    clock = {"today": TODAY}
    store = Store(tmp_path / "s.db", today=lambda: clock["today"])
    _, req = ask(store, 1045, "meera")  # asked on day 30
    clock["today"] = TODAY + timedelta(days=2)
    assert approve(store, req)["status"] == "paid"


# ---------- the database refuses on its own


@pytest.mark.parametrize("sql,message", [
    ("INSERT INTO payments(request_id,order_id,kind,amount,paid_at) VALUES(1,1047,'refund',1899,'x')", "no approval"),
    ("UPDATE orders SET status='refunded' WHERE id=1047", "no payment"),
    ("UPDATE requests SET amount=1 WHERE id=1", "cannot be edited"),
    ("DELETE FROM log", "append-only"),
])
def test_database_blocks_shortcuts(store, sql, message):
    ask(store, 1047)
    with pytest.raises(sqlite3.IntegrityError, match=message):
        with store.write() as c:
            c.execute(sql)


def test_payments_cannot_be_edited_or_removed(store):
    _, req = ask(store, 1047)
    approve(store, req)
    for sql in ("UPDATE payments SET amount=1", "DELETE FROM payments"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            with store.write() as c:
                c.execute(sql)
