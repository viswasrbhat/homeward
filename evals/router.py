"""The brief's stretch goal: a router in front of two specialists.

The app does not use this. It is here so evals/run.py can check whether the
extra model call and moving parts earn their place against the single agent.
"""

from typing import Literal

from langchain.agents.middleware import dynamic_prompt
from pydantic import BaseModel, Field

from lineclear.agent import ModelPlanner, history, system_prompt
from lineclear.tools import TOOLS, Turn

ORDERS = ("list_orders", "get_order", "create_refund_request", "create_cancellation_request", "escalate")
HELP = ("search_policy", "search_past_answers", "escalate")

ROUTE = """Pick who must answer the customer's last message.
orders: their own orders, a refund or cancellation they want, a delivery on its way, a complaint, or a request for a person.
help: questions about rules, fees, times, payment methods, accounts or how to do something.
Pick both only when the message asks for both."""


class Route(BaseModel):
    desks: list[Literal["orders", "help"]] = Field(min_length=1, max_length=2)


def _specialist(model, names: tuple[str, ...], job: str) -> ModelPlanner:
    @dynamic_prompt
    def prompt(request) -> str:
        return f"{system_prompt(request.runtime.context)}\n\nYou handle {job}. A colleague answers the rest, so leave it out."

    return ModelPlanner(model, prompt=prompt, tools=[t for t in TOOLS if t.name in names])


class RouterPlanner:
    name = "router"

    def __init__(self, model):
        self.router = model.with_structured_output(Route)
        self.desks = {
            "orders": _specialist(model, ORDERS, "this customer's orders, refunds and cancellations"),
            "help": _specialist(model, HELP, "questions about rules and accounts"),
        }

    def answer(self, turn: Turn) -> str:
        route = self.router.invoke([("system", ROUTE), *history(turn)])
        return " ".join(self.desks[name].answer(turn) for name in dict.fromkeys(route.desks))
