"""Ties it together: one object the web app and the evaluation both use."""

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from . import catalogue, handover, rules
from .agent import BasicPlanner, Planner, small_talk
from .approval import Approvals
from .db import Conflict, Store
from .reply import PASSED_ON, late_order, orders_in_play, polish, promises_a_person, truth
from .search import Search
from .tools import Turn

log = logging.getLogger(__name__)

Publish = Callable[[str | set[str], str, dict], None]  # who, event name, data
GOT_PHOTO = "Thanks. The person who decides will see your photo."
WHAT_PHOTO = "Got your photo. Tell me the order number and what went wrong."
LAST = 10**6  # after every step the model asked for


class Desk:
    def __init__(self, store: Store, search: Search, checkpoints, planner: Planner | None = None,
                 writers: list[handover.Writer] | None = None, publish: Publish | None = None):
        self.store = store
        self.search = search
        self.basic = BasicPlanner()
        self.planner = planner or self.basic
        self.writers = writers or []
        self.publish: Publish = publish or (lambda *_: None)
        self.approvals = Approvals(store, self._tell_customer, checkpoints)
        self._busy: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._background = ThreadPoolExecutor(2, thread_name_prefix="handover")

    # ---------- the customer

    def chat(self, customer_id: str, text: str) -> dict:
        """Answer one message. Messages in the same chat are answered in order.

        Once a person has joined, the agent stays quiet until they close the case.
        """
        text = text.strip()[:1000]
        who = self.store.customer(customer_id)
        conversation, guest = who["conversation"], who["kind"] == "guest"
        with self._busy[conversation]:
            mine = self.store.say(conversation, customer_id, "customer", text)
            self._show_message(mine)
            person = self._person_in(customer_id)
            if person:
                self.publish("desk", "case", person)
                return mine | {"raw": ""}
            turn = Turn(
                self.store, self.search, customer_id, conversation, text, asked=self._words(conversation), guest=guest,
                on_step=lambda step: self._step(customer_id, step),
                on_request=self._new_request, on_case=self._new_case,
            )
            planner = self.planner
            try:
                raw = small_talk(turn) or planner.answer(turn)
            except Exception as error:
                log.warning("%s planner failed: %s", planner.name, error)
                planner, raw = self._rescue(turn)
            text = polish(raw, turn)
            orders = orders_in_play(turn)
            promised, late = promises_a_person(text), late_order(turn)
            if (promised or late) and not self.store.awaits_a_person(customer_id, orders):
                # A small model can say a person is coming and call nobody, or see that a parcel is late and leave it there.
                about = late or (int(*orders) if len(orders) == 1 else None)
                turn.call("escalate", {"reason": "late_or_missing" if late else "other", "order_id": about}, place=LAST)
                text = text if promised else f"{text} {PASSED_ON}"
            steps = turn.ordered_steps()
            if self._person_in(customer_id) and not any(s["tool"].startswith("create_") for s in steps):
                return mine | {"raw": ""}  # someone joined while the agent was still writing
            answer = self.store.say(
                conversation, customer_id, "agent", text, steps=steps, planner=planner.name, choices=_choices(steps, text),
                **({"sign_in": True} if any(s["state"] == "locked" for s in steps) else {}),
            )
            self._show_message(answer)
            return answer | {"raw": raw}

    def photo(self, customer_id: str, jpeg: bytes) -> list[dict]:
        """A photo from a customer. Nobody claims to see what is on it: it goes to the person who decides."""
        conversation = self.store.customer(customer_id)["conversation"]
        with self._busy[conversation]:
            photo = self.store.add_photo(customer_id, conversation, jpeg)
            said = [self.store.say(conversation, customer_id, "customer", "Sent a photo", photo=photo["id"])]
            self._show_message(said[0])
            if photo["request_id"]:
                self._show(self.store.request(photo["request_id"]))
            elif photo["case_id"]:
                self._show_case(self.store.case(photo["case_id"]))
            if not self._person_in(customer_id):
                text = GOT_PHOTO if photo["request_id"] or photo["case_id"] else WHAT_PHOTO
                said.append(self.store.say(conversation, customer_id, "agent", text, steps=[], planner="basic", choices=[]))
                self._show_message(said[1])
            return said

    def _show_message(self, message: dict) -> None:
        self.publish({message["customer_id"], "desk"}, "message", message)
        self._show_chat(message["customer_id"])

    def _person_in(self, customer_id: str) -> dict | None:
        """The open case a person has already replied to, if there is one."""
        return next((c for c in map(self.view_case, self.store.open_cases(customer_id)) if c["replied"]), None)

    def _words(self, conversation: str) -> str:
        """What a reviewer should read. "Order 1047" alone means little without the message before it."""
        chat = [m for m in self.store.messages(conversation) if m["role"] in ("customer", "agent")][-3:]
        answers_a_question = len(chat) == 3 and chat[1]["role"] == "agent" and chat[1]["text"].endswith("?")
        return "\n".join(m["text"] for m in chat if m["role"] == "customer") if answers_a_question else chat[-1]["text"]

    def _step(self, customer_id: str, step: dict) -> None:
        self.publish(customer_id, "step", step)
        if step["state"] == "refused" and step["tool"].startswith("create_"):
            self.publish({customer_id, "desk"}, "refused", self.store.refusals(cid=customer_id)[-1])

    def _rescue(self, turn: Turn) -> tuple[Planner, str]:
        """The model is down. If it already asked for something, say so. If it only read, start over without it."""
        if any(s.get("result") and s["tool"].startswith(("create_", "escalate")) for s in turn.steps):
            return self.basic, truth(turn)
        turn.steps.clear()
        return self.basic, self.basic.answer(turn)

    def bring_chat(self, guest: str, customer_id: str) -> None:
        """A guest has signed in. Approvers who have their chat open see who it is from now on."""
        self.store.bring_chat(guest, customer_id)
        for case in self.store.open_cases(customer_id):
            self.publish("desk", "case", self.view_case(case))
        self._show_chat(guest)
        self._show_chat(customer_id)

    def close_account(self, customer_id: str) -> None:
        self.store.close_account(customer_id)
        self._show_chat(customer_id)  # their messages are gone, so it leaves the approvers' list too

    # ---------- the person who approves

    def _new_request(self, request: dict) -> None:
        self.approvals.start(request)
        self._show(request)

    def _show(self, request: dict) -> None:
        self.publish({request["customer_id"], "desk"}, "request", self.view_request(request))
        self._show_order(self.store.order(request["order_id"]))

    def decide(self, request_id: int, approve: bool, by: str, digest: str, note: str = "") -> dict:
        request = self.store.decide(request_id, approve, by, digest, note)
        if request["status"] == "pending":  # a large amount, and this was the first of two approvals
            self._show(request)
        else:
            self.approvals.resume(request_id)
        return self.view_request(self.store.request(request_id))

    def raise_request(self, case_id: int, by: str) -> dict:
        """An approver sends for approval what the agent had to pass on. The agent has the chat again after that."""
        request = self.store.raise_request(case_id, by)
        what = "refund" if request["kind"] == "refund" else "cancellation"
        two = " Two people check it." if rules.needs_two(request["amount"]) else ""
        self._write(request["customer_id"], by, f"I've sent your {what} of {rules.rupees(request['amount'])} for order {request['order_id']} for approval.{two}")
        self._new_request(request)
        self._show_case(self.store.case(case_id))
        return self.view_request(request)

    def ask_photo(self, request_id: int, by: str) -> dict:
        request = self.store.ask_photo(request_id, by)
        item = self.store.order(request["order_id"])["item"]
        self._write(request["customer_id"], by, f"Please send a photo of order {request['order_id']}, {item}. Then we can decide on your refund.", photo_for=request["order_id"])
        self._show(request)
        return self.view_request(request)

    def _write(self, customer_id: str, by: str, text: str, **extra) -> None:
        """Words from an approver that leave the chat with whoever has it."""
        self._show_message(self.store.say(self.store.customer(customer_id)["conversation"], customer_id, "person", text, author=by, **extra))

    def _tell_customer(self, request: dict) -> None:
        """The outcome, written by code. Sent once, even if the step runs twice."""
        if any(m["extra"].get("request") == request["id"] for m in self.store.updates_to(request["customer_id"])):
            return
        n, money = request["order_id"], rules.rupees(request["amount"])
        text = {
            "paid": f"Approved. {money} is on its way back to your original payment method.",
            "rejected": f"Your request for order {n} was not approved. {request['note']}".strip(),
            "blocked": f"Your request for order {n} was stopped. {request['note']}",
        }[request["status"]]
        chat = self.store.customer(request["customer_id"])["conversation"]  # they may have started a new one
        message = self.store.say(chat, request["customer_id"], "update", text,
                                 author=request["decided_by"], request=request["id"], status=request["status"], order=n)
        self._show_message(message)
        self._show(request)

    # ---------- chats handed to a person

    def _new_case(self, case: dict) -> None:
        facts = case.pop("facts")
        self._show_case(case)
        if self.writers:
            self._background.submit(self._improve, case["id"], facts)

    def _improve(self, case_id: int, facts: dict) -> None:
        better = handover.improve(facts, self.writers)
        if better:
            self._show_case(self.store.rewrite_case(case_id, *better))

    def _show_case(self, case: dict) -> dict:
        seen = self.view_case(case)
        self.publish("desk", "case", seen)
        self._show_chat(case["customer_id"])
        return seen

    def answer_case(self, case_id: int, by: str, text: str) -> dict:
        case = self.store.case(case_id)
        if case["status"] != "open":
            raise Conflict(f"Already closed by {case['closed_by']}.")
        cid = case["customer_id"]
        cases = [c["id"] for c in self.store.open_cases(cid)]  # one answer counts for everything they are waiting for
        message = self.store.say(self.store.customer(cid)["conversation"], cid, "person", text.strip()[:1000], author=by, cases=cases)
        self.store.note(by, "replied", f"C-{case_id}")
        self._show_message(message)
        self._show_case(case)
        return message

    def close_case(self, case_id: int, by: str) -> dict:
        return self._show_case(self.store.close_case(case_id, by))

    def reply(self, customer_id: str, by: str, text: str) -> dict:
        """A person writes in a chat. If the agent had it until now, they take it over."""
        waiting = self.store.open_cases(customer_id)
        case = waiting[0] if waiting else self.store.open_case(
            customer_id, self.store.customer(customer_id)["conversation"], "joined", "", handover.by_code({"reason": "joined", "by": by}), None, by)[0]
        return self.answer_case(case["id"], by, text)

    def hand_back(self, customer_id: str, by: str) -> None:
        """The person is done. The agent answers the next message."""
        waiting = self.store.open_cases(customer_id)
        if not waiting:
            raise Conflict("The agent already has this chat again.")
        for case in waiting:
            self.close_case(case["id"], by)

    # ---------- parcels on their way

    def deliver(self) -> None:
        """Move every parcel that is due. Called once a second."""
        for order_id in self.store.due():
            self.move(order_id)

    def move(self, order_id: int) -> None:
        order = self.store.move(order_id)
        if order:
            self._show_order(order)

    def _show_order(self, order: dict) -> None:
        self.publish(order["customer_id"], "order", self.store.as_seen([order])[0])

    # ---------- what each screen shows

    def view_request(self, request: dict) -> dict:
        order = self.store.order(request["order_id"])
        return {**request, "customer": self.store.customer(request["customer_id"])["name"], "item": order["item"],
                "qty": order["qty"], "size": order["size"], "picture": catalogue.picture(order["product"]),
                "ordered_on": order["ordered_on"], "money": rules.rupees(request["amount"]),
                "two": rules.needs_two(request["amount"]), "photos": self.store.photos_of(request["id"])}

    def view_case(self, case: dict) -> dict:
        """A case, plus what the customer has said since a person replied, and what could be sent for approval."""
        found = self.store.for_case(case)
        may_send = {"kind": found[0], "money": rules.rupees(found[1]["amount"])} if found and found[2].outcome == "allow" else None
        customer = self.store.customer(case["customer_id"])
        replies = [m for m in self.store.updates_to(case["customer_id"]) if case["id"] in m["extra"].get("cases", ())]
        since = [m["text"] for m in self.store.messages(customer["conversation"])
                 if m["role"] == "customer" and replies and m["id"] > replies[-1]["id"]]
        return {**case, "customer": customer["name"], "replied": replies[-1]["author"] if replies else "", "since": since[-3:], "may_send": may_send}

    def _view_chat(self, last: dict) -> dict:
        """One line in the list of chats: the last message, and what a person has to do about it, if anything."""
        cases = [self.view_case(c) for c in self.store.open_cases(last["customer_id"])]
        return {**last, "case": cases[0] if cases else None}

    def _show_chat(self, customer_id: str) -> None:
        last = self.store.last_words(customer_id)
        self.publish("desk", "chat", self._view_chat(last[0]) if last else {"customer_id": customer_id, "gone": True})

    def chats(self) -> list[dict]:
        return [self._view_chat(last) for last in self.store.last_words()]

    def about(self, customer_id: str) -> dict:
        """Everything that helps a person help this customer: who they are, their orders and requests, and every chat."""
        who, orders = self.store.customer(customer_id), self.store.orders_of(customer_id)
        requests = self.store.all("SELECT id FROM requests WHERE customer_id=? ORDER BY id DESC", customer_id)
        return {
            "id": customer_id, "name": who["name"], "email": who["email"], "guest": who["kind"] == "guest",
            "orders": [o | {"picture": catalogue.picture(o["product"])} for o in self.store.as_seen(orders)],
            "requests": [self.view_request(self.store.request(r["id"])) for r in requests],
            "messages": self.store.everything_said(customer_id),
        }

    def queue(self) -> dict:
        """Everything that waits, and what was settled today. The history has the rest."""
        today = self.store.today().isoformat()
        requests = self.store.all("SELECT id FROM requests WHERE status IN ('pending','approved') OR decided_at >= ? ORDER BY id", today)
        cases = self.store.all("SELECT id FROM cases WHERE status='open' OR closed_at >= ? ORDER BY id", today)
        return {"requests": [self.view_request(self.store.request(r["id"])) for r in requests],
                "cases": [self.view_case(self.store.case(c["id"])) for c in cases], "refused": self.store.refusals(today)}

    def requests_of(self, customer_id: str) -> list[dict]:
        rows = self.store.all("SELECT * FROM requests WHERE customer_id=? ORDER BY id", customer_id)
        return [public("request", r) for r in rows]

    def reset(self) -> None:
        self.store.reset()

    def close(self) -> None:
        self._background.shutdown(wait=True)
        self.approvals.close()


DOING = {
    "list_orders": "Looking at your orders", "get_order": "Checking order {order_id}", "search_policy": "Reading the policy",
    "search_past_answers": "Reading the help pages", "create_refund_request": "Checking order {order_id}",
    "create_cancellation_request": "Checking order {order_id}", "escalate": "Finding a person",
}


def public(event: str, data: dict) -> dict | None:
    """What a customer may see of an event. Anything not named here stays with the staff."""
    if event == "message":
        known = {k: data["extra"][k] for k in ("choices", "status", "sign_in", "photo", "photo_for") if k in data["extra"]}
        author = data["author"] if data["role"] == "person" else ""
        return {k: data[k] for k in ("id", "role", "text", "at")} | {"author": author, "extra": known}
    if event == "step":
        return {"doing": DOING[data["tool"]].format(**{"order_id": "", **data["args"]})}
    if event == "request":
        return {k: data[k] for k in ("id", "kind", "order_id", "amount", "status", "created_at")}
    if event == "order":
        return data  # already cut down by Store.as_seen
    return {"refused": {"order_id": data.get("order_id")}, "ready": {}}.get(event)


def _choices(steps: list[dict], text: str) -> list[dict]:
    """If the agent listed orders and is still asking which one, show them as buttons."""
    looked = all(s["tool"] in ("list_orders", "search_policy") for s in steps)
    acted = any(s["tool"].startswith(("create_", "escalate")) for s in steps)
    if acted or not (looked or text.endswith("?")):
        return []
    listed = next((s["result"]["orders"] for s in steps if s["tool"] == "list_orders" and s.get("result", {}).get("orders")), [])
    return [{k: o[k] for k in ("order_id", "item", "amount", "status")} for o in listed]
