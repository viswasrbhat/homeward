"""How support is doing, in numbers. Everything is counted from what is already on record."""

from collections import Counter
from datetime import date, datetime, timedelta
from statistics import median

from .db import Store

WHY_REFUND = {"damaged": "Damaged or faulty", "wrong_item": "Wrong item", "not_needed": "Not needed", "late": "Came late", "other": "No reason given"}
WHY_PERSON = {
    "asked_for_person": "Asked for a person", "complaint": "Complaint", "legal_or_fraud": "Legal or fraud", "late_or_missing": "Late or missing parcel",
    "payment_problem": "Payment problem", "damaged_final_sale": "Damaged final sale item", "over_limit": "Over ₹10,000", "unclear": "Not clear", "other": "Something else",
}


def report(store: Store, days: int) -> dict:
    """The last `days` days, today included."""
    first = store.today() - timedelta(days=days - 1)
    since = first.isoformat()
    requests = store.all("SELECT kind, reason, status, created_at, decided_at FROM requests WHERE created_at >= ?1 OR decided_at >= ?1", since)
    asked = [r for r in requests if r["created_at"] >= since]
    decided = [r for r in requests if r["decided_at"] and r["decided_at"] >= since]
    waits = [_seconds(r["created_at"], r["decided_at"]) for r in decided]
    paid = store.one("SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM payments WHERE paid_at >= ?", since)
    cases = store.all("SELECT reason FROM cases WHERE created_at >= ? AND reason != 'joined'", since)
    chats = _chats(store, first, days)
    return {
        "days": days, "chats": chats, "alone": sum(d["alone"] for d in chats), "passed": sum(d["passed"] for d in chats),
        "wait": round(median(waits)) if waits else None,
        "paid": paid["total"], "outcomes": {
            "approved": sum(r["status"] == "paid" for r in decided), "rejected": sum(r["status"] == "rejected" for r in decided),
            "refused": len(store.refusals(since)),
        },
        "refunds": _ranked(Counter(WHY_REFUND[r["reason"]] for r in asked if r["kind"] == "refund")),
        "handed": _ranked(Counter(WHY_PERSON[c["reason"]] for c in cases)),
    }


def _chats(store: Store, first: date, days: int) -> list[dict]:
    """How many chats began each day, and how many of them the agent finished alone. A chat with a case had a person in it."""
    rows = store.all(
        "SELECT substr(MIN(m.at), 1, 10) AS day, EXISTS (SELECT 1 FROM cases c WHERE c.conversation = m.conversation) AS passed"
        " FROM messages m WHERE m.role = 'customer' GROUP BY m.conversation HAVING day >= ?", first.isoformat())
    n = Counter((r["day"], r["passed"]) for r in rows)
    every = [(first + timedelta(days=i)).isoformat() for i in range(days)]
    return [{"day": day, "alone": n[day, 0], "passed": n[day, 1]} for day in every]


def _ranked(found: Counter) -> list[dict]:
    return [{"label": label, "n": n} for label, n in found.most_common(6)]


def _seconds(start: str, end: str) -> float:
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
