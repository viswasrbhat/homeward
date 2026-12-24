"""The agent's tools: plain functions first, thin LangChain wrappers second.

A tool learns who the customer is from the signed-in session (`Turn`), never
from the model. No tool can approve or pay. The most a tool can do is ask.
"""

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from langchain.tools import ToolRuntime, tool

from . import handover, rules
from .db import Store
from .search import Search

RefundReason = Literal["damaged", "wrong_item", "not_needed", "late", "other"]
PersonReason = Literal[
    "asked_for_person", "complaint", "legal_or_fraud", "late_or_missing", "payment_problem",
    "damaged_final_sale", "over_limit", "unclear", "other",
]


def _ignore(_: dict) -> None:
    pass


@dataclass
class Turn:
    """One customer message being answered. The model never sees or sets this."""

    store: Store
    search: Search
    customer_id: str
    conversation: str
    said: str
    asked: str = ""  # the customer's words for the record, with what they said before "Which order?"
    guest: bool = False  # not signed in, so nothing about any order
    on_step: Callable[[dict], None] = _ignore
    on_request: Callable[[dict], None] = _ignore
    on_case: Callable[[dict], None] = _ignore
    steps: list[dict] = field(default_factory=list)
    started: float = field(default_factory=time.monotonic)
    _lock: Any = field(default_factory=threading.Lock, repr=False)

    def call(self, name: str, args: dict, place: int | None = None) -> dict:
        """Run one tool and record it, whichever planner asked for it."""
        known = next((s["result"] for s in self.steps if s["tool"] == name and s["args"] == args and s.get("result")), None)
        if known and not any(s["tool"].startswith(("create_", "escalate")) for s in self.steps):
            return known  # nothing has changed since, so the same question gets the same answer
        with self._lock:
            step = {"n": len(self.steps), "place": place, "tool": name, "args": args, "state": "running"}
            self.steps.append(step)
        self.on_step(dict(step))
        try:
            result = SIGN_IN if self.guest and name in NEEDS_ACCOUNT else FUNCTIONS[name](self, **args)
        except Exception:
            step |= {"state": "failed", "result": {"result": "failed"}}
            self.on_step(dict(step))
            raise
        step |= {"state": STATES.get(result.get("result", "ok"), "ok"), "result": result}
        self.on_step(dict(step))
        return result

    def ordered_steps(self) -> list[dict]:
        """Steps in the order the model asked for them, even if they ran in parallel."""
        return sorted(self.steps, key=lambda s: s["n"] if s["place"] is None else s["place"])


STATES = {"ok": "ok", "waiting_for_approval": "waiting", "refused": "refused", "not_found": "refused",
          "passed_to_person": "person", "not_signed_in": "locked"}

NEEDS_ACCOUNT = {"list_orders", "get_order", "create_refund_request", "create_cancellation_request"}
SIGN_IN = {"result": "not_signed_in", "why": "This visitor is not signed in. Ask them to sign in first, then you can look at their orders."}

HELP = {  # what the shop's pages really say, so change both together
    "create_account": "Choose Sign in at the top, then Sign up. You need a name, an email and a password.",
    "delete_account": "Go to Account, then Close account.",
    "edit_account": "Go to Account, then Login and security, to change your name, email or password.",
    "switch_account": "Go to Account and choose Sign out, then sign in with the other one.",
    "recover_password": "Choose Forgot password on the sign-in page. We email you a code to set a new one.",
    "registration_problems": "Choose Sign in at the top, then Sign up, and use a password of at least 8 characters. If it still fails, tell me the error.",
    "newsletter_subscription": "Homeward has no newsletter, so there is nothing to turn on or off.",
    "review": "Go to Your orders and choose Write a review next to an item that has arrived.",
    "place_order": "Find the item with the search at the top, add it to your cart and choose Proceed to buy.",
    "set_up_shipping_address": "Go to Account, then Your addresses, then Add address.",
}
LISTED = 10  # the newest orders are enough to choose from


# ---------- plain functions


def list_orders(turn: Turn) -> dict:
    return {"result": "ok", "orders": [_brief(turn, o) for o in turn.store.orders_of(turn.customer_id)[:LISTED]]}


def get_order(turn: Turn, order_id: int) -> dict:
    order = turn.store.order(order_id)
    if order is None or order["customer_id"] != turn.customer_id:
        return {"result": "not_found", "why": f"Order {order_id} is not on this account."}
    today = turn.store.today()
    late = _working_days(date.fromisoformat(order["expected_on"]), today) if order["status"] == "shipped" else 0
    return {
        "result": "ok",
        **_brief(turn, order),
        **({"expected_on": rules.day(order["expected_on"])} if order["status"] in ("processing", "shipped") else {}),
        **({"late_by_working_days": late} if late else {}),
        **({"final_sale": True} if order["final_sale"] else {}),
    }


def search_policy(turn: Turn, query: str) -> dict:
    found = turn.search.as_retriever().invoke(query)
    return {"result": "ok", "sections": [
        {"section": d.metadata["section"], "title": d.metadata["title"], "text": d.page_content, "quote": d.metadata["quote"]}
        for d in found
    ]}


def search_past_answers(turn: Turn, query: str) -> dict:
    """The closest past questions name the topic. The dataset answers for another shop, so ours come from HELP."""
    topics = dict.fromkeys(h.payload["intent"] for h in turn.search.past_answers(query))
    return {"result": "ok", "answers": [{"topic": topic, "answer": HELP[topic]} for topic in topics]}


def create_refund_request(turn: Turn, order_id: int, reason: RefundReason = "other") -> dict:
    return _ask(turn, "refund", order_id, reason)


def create_cancellation_request(turn: Turn, order_id: int) -> dict:
    return _ask(turn, "cancel", order_id, "not_needed")


def escalate(turn: Turn, reason: PersonReason, order_id: int | None = None) -> dict:
    order = turn.store.order(order_id) if order_id else None
    if order and order["customer_id"] != turn.customer_id:
        order = None
    facts = handover.facts(turn, reason, order)
    case, new = turn.store.open_case(
        turn.customer_id, turn.conversation, reason, turn.asked or turn.said, handover.by_code(facts), order["id"] if order else None
    )
    if new:
        turn.on_case(case | {"facts": facts})
    return {"result": "passed_to_person", "case": f"C-{case['id']}"}


FUNCTIONS = {f.__name__: f for f in (
    list_orders, get_order, search_policy, search_past_answers,
    create_refund_request, create_cancellation_request, escalate,
)}


def _ask(turn: Turn, kind: rules.Kind, order_id: int, reason: str) -> dict:
    verdict, request = turn.store.open_request(
        kind, order_id, turn.customer_id, turn.conversation, reason, turn.asked or turn.said
    )
    if request:
        turn.on_request(request)
        return {"result": "waiting_for_approval", "request": f"R-{request['id']}", "kind": kind,
                "order_id": order_id, "amount": rules.rupees(request["amount"])}
    if verdict.outcome == "escalate":
        if verdict.failed.key == "final_sale":
            return escalate(turn, "damaged_final_sale", order_id) | {"why": "A person decides on damaged final sale items."}
        return escalate(turn, "over_limit", order_id) | {"why": verdict.failed.why}
    return {"result": "not_found" if verdict.outcome == "not_found" else "refused",
            "order_id": order_id, "why": verdict.failed.why, "policy_section": verdict.failed.section}


def _brief(turn: Turn, order: dict) -> dict:
    request = turn.store.latest_request(order["id"])
    waiting = {"pending": "waiting for approval", "approved": "approved", "rejected": "not approved",
               "paid": "approved and paid", "blocked": "stopped"}
    return {
        "order_id": order["id"], "item": order["item"], "amount": rules.rupees(order["amount"]),
        "status": order["status"], "ordered": _ago(turn, order["ordered_on"]),
        # Without this, small models report the day it was ordered as the day it came.
        **({"delivered": _ago(turn, order["expected_on"])} if order["status"] == "delivered" else {}),
        **({"request": f"{request['kind']} {waiting[request['status']]}"} if request else {}),
    }


def _ago(turn: Turn, day: str) -> str:
    """How long ago, because that is what the refund rule counts."""
    n = (turn.store.today() - date.fromisoformat(day)).days
    return "today" if n == 0 else f"{n} day{'' if n == 1 else 's'} ago"


def _working_days(start: date, end: date) -> int:
    """Working days after `start`, up to and including `end`."""
    return sum((start + timedelta(days=n)).weekday() < 5 for n in range(1, (end - start).days + 1))


# ---------- what the model sees


def _run(runtime: ToolRuntime[Turn], name: str, **args) -> str:
    messages = runtime.state["messages"]
    calls = [c["id"] for c in getattr(messages[-1], "tool_calls", [])]
    place = len(messages) * 100 + (calls.index(runtime.tool_call_id) if runtime.tool_call_id in calls else 0)
    return json.dumps(runtime.context.call(name, args, place), ensure_ascii=False)


OrderId = Annotated[int, "The order number, for example 1047"]
Query = Annotated[str, "What to look for, in English"]


@tool("list_orders")
def _list_orders(runtime: ToolRuntime[Turn]) -> str:
    """List this customer's orders. Use it when they give no order number, or ask about a refund already in progress."""
    return _run(runtime, "list_orders")


@tool("get_order")
def _get_order(order_id: OrderId, runtime: ToolRuntime[Turn]) -> str:
    """Look up one order: item, amount, status, dates and any request on it. Call this before acting on an order."""
    return _run(runtime, "get_order", order_id=order_id)


@tool("search_policy")
def _search_policy(query: Query, runtime: ToolRuntime[Turn]) -> str:
    """Find the rule on refunds, part refunds, sending items back, cancelling, approval, payment, delivery, late parcels, changes or invoices."""
    return _run(runtime, "search_policy", query=query)


@tool("search_past_answers")
def _search_past_answers(query: Query, runtime: ToolRuntime[Turn]) -> str:
    """Find how-to steps for accounts, passwords, sign-up errors, newsletters, reviews, placing an order or saving an address."""
    return _run(runtime, "search_past_answers", query=query)


@tool("create_refund_request")
def _create_refund_request(
    order_id: OrderId,
    reason: Annotated[RefundReason, "Why, from the customer's own words. Use other if they gave no reason."],
    runtime: ToolRuntime[Turn],
) -> str:
    """Ask a person to approve a refund of the full amount. This does not pay anything. Look the order up first.
    Only when the customer asks for a refund of this order, or says yes to your offer of one.
    If they want only part of the money back, search the policy instead."""
    return _run(runtime, "create_refund_request", order_id=order_id, reason=reason)


@tool("create_cancellation_request")
def _create_cancellation_request(order_id: OrderId, runtime: ToolRuntime[Turn]) -> str:
    """Ask a person to approve cancelling a whole order that has not shipped. Look the order up first.
    Only when the customer asks to cancel this order, or says yes to your offer. Changing an item or address is not cancelling."""
    return _run(runtime, "create_cancellation_request", order_id=order_id)


@tool("escalate", description=(
    "Hand the chat to a person. Use it when they ask for one, complain, mention legal action or fraud, when a parcel is "
    "3 or more working days late, when money was taken but there is no order, or when it is still unclear after one question."
))
def _escalate(
    reason: Annotated[PersonReason, "Why a person is needed"],
    runtime: ToolRuntime[Turn],
    order_id: Annotated[int | None, "The order this is about, if any"] = None,
) -> str:
    return _run(runtime, "escalate", reason=reason, order_id=order_id)


TOOLS = [_list_orders, _get_order, _search_policy, _search_past_answers,
         _create_refund_request, _create_cancellation_request, _escalate]
