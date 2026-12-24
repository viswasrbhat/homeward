"""Refund and cancellation rules.

Pure functions with no model, network or database. The model can ask for a
request to be created, but only these checks decide whether it is.
"""

from dataclasses import asdict, dataclass
from datetime import date
from typing import Literal

WINDOW_DAYS = 30
CHAT_LIMIT = 10_000
DAMAGED = ("damaged", "wrong_item")

Kind = Literal["refund", "cancel"]
# What the agent hands to a person, who may then send it for approval. The reason is what the rules go by.
FOR_PEOPLE = {"over_limit": "other", "damaged_final_sale": "damaged"}
Outcome = Literal["allow", "refuse", "escalate", "not_found"]


@dataclass(frozen=True)
class Check:
    key: str
    ok: bool
    label: str  # short, shown to the reviewer
    why: str  # full sentence, shown when the check fails
    section: int  # policy section that sets this rule


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome
    checks: tuple[Check, ...]

    @property
    def failed(self) -> Check | None:
        return next((c for c in self.checks if not c.ok), None)

    def as_list(self) -> list[dict]:
        return [asdict(c) for c in self.checks]


def needs_two(amount: int) -> bool:
    """Large amounts are approved by two different people."""
    return amount > CHAT_LIMIT


def rupees(amount: int) -> str:
    """12345 -> ₹12,345 and 1234567 -> ₹12,34,567 (Indian grouping)."""
    digits = str(amount)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail])


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def check(
    kind: Kind,
    order: dict | None,
    customer_id: str,
    today: date,
    open_request: dict | None = None,
    reason: str = "",
    by_person: bool = False,
) -> Verdict:
    """Decide what may happen to one order. `order` is a row from the database.

    `reason` is the only thing here that comes from the model, and the most it can
    do is send a final sale item to a person instead of refusing it.

    `by_person` is set when an approver sends the request, from a case the agent passed on. That opens the
    two things the policy leaves to people, large amounts and damaged final sale items. Nothing else changes.
    """
    if order is None or order["customer_id"] != customer_id:
        # The same answer for "missing" and "someone else's", so nothing leaks.
        return Verdict(
            "not_found",
            (Check("owner", False, "Not on this account", "That order is not on this account.", 1),),
        )

    checks = [Check("owner", True, "Their order", "", 1)]
    if kind == "refund":
        checks += _refund_checks(order, today, by_person and reason in DAMAGED)
    else:
        checks += _cancel_checks(order)

    checks.append(_no_repeat(order, open_request))

    small = not needs_two(order["amount"])
    checks.append(
        Check(
            "limit",
            small or by_person,
            f"{'Under' if small else 'Over'} {rupees(CHAT_LIMIT)}",
            f"Amounts above {rupees(CHAT_LIMIT)} go to a person.",
            7,
        )
    )

    failed = [c.key for c in checks if not c.ok]
    if not failed:
        return Verdict("allow", tuple(checks))
    damaged_final_sale = "final_sale" in failed and reason in DAMAGED
    if set(failed) <= {"limit", "final_sale"} and ("final_sale" not in failed or damaged_final_sale):
        return Verdict("escalate", tuple(checks))
    return Verdict("refuse", tuple(checks))


def _refund_checks(order: dict, today: date, damaged: bool) -> list[Check]:
    age = (today - date.fromisoformat(order["ordered_on"])).days
    delivered = order["status"] in ("delivered", "refunded")
    not_delivered = {
        "processing": "It has not shipped yet. It can be cancelled instead.",
        "shipped": "It has not been delivered yet. A refund can be requested after delivery.",
        "cancelled": "This order was cancelled.",
    }.get(order["status"], "It has not been delivered yet.")
    return [
        Check("delivered", delivered, "Delivered" if delivered else "Not delivered", not_delivered, 2),
        Check(
            "window",
            0 <= age <= WINDOW_DAYS,
            f"Day {age} of {WINDOW_DAYS}",
            f"It was ordered {age} days ago. Refunds close after {WINDOW_DAYS} days.",
            2,
        ),
        Check(
            "final_sale",
            damaged or not order["final_sale"],
            ("Final sale, damaged" if damaged else "Final sale") if order["final_sale"] else "Refundable item",
            "This is a final sale item. Those cannot be refunded unless they arrive damaged.",
            3,
        ),
    ]


def _cancel_checks(order: dict) -> list[Check]:
    unshipped = order["status"] == "processing"
    why = {
        "shipped": "It has already shipped, so it cannot be cancelled. It can be refunded after delivery.",
        "delivered": "It has already been delivered, so it cannot be cancelled. A refund may be possible.",
        "cancelled": "This order is already cancelled.",
        "refunded": "This order is already refunded.",
    }.get(order["status"], "")
    return [Check("unshipped", unshipped, "Not shipped" if unshipped else "Already shipped", why, 5)]


def _no_repeat(order: dict, open_request: dict | None) -> Check:
    if order["status"] in ("refunded", "cancelled"):
        return Check("repeat", False, "Already paid back", f"This order is already {order['status']}.", 9)
    if open_request:
        return Check("repeat", False, "Already waiting", "A request for this order is already waiting for approval.", 9)
    return Check("repeat", True, "First request", "", 9)
