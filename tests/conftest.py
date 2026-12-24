import importlib
import os
import secrets
from datetime import date

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from lineclear import shop
from lineclear.agent import ModelPlanner
from lineclear.catalogue import ITEMS
from lineclear.db import Store
from lineclear.desk import Desk
from lineclear.search import Search

TODAY = date(2026, 12, 23)


class Scripted(GenericFakeChatModel):
    """A stand-in model that says exactly what a test tells it to."""

    def bind_tools(self, tools, **kwargs):
        return self


def calls(*tool_calls) -> AIMessage:
    return AIMessage("", tool_calls=[
        {"name": name, "args": args, "id": f"{name}-{i}-{id(args)}"} for i, (name, args) in enumerate(tool_calls)
    ])


def scripted(*steps) -> ModelPlanner:
    """Steps are strings (final replies), lists of tool calls, or exceptions to raise."""

    used = []

    def play():
        for step in steps:
            used.append(step)
            if isinstance(step, Exception):
                raise step
            yield AIMessage(step) if isinstance(step, str) else calls(*step)

    planner = ModelPlanner(Scripted(messages=play()))
    planner.used = used
    return planner


@pytest.fixture(scope="session")
def search():
    # Set TEST_INDEX to run test files side by side: a local index opens in one process at a time.
    index = Search(path=os.environ.get("TEST_INDEX", "var/test-qdrant")).build()
    yield index
    index.close()


@pytest.fixture
def make(tmp_path, search):
    """Build a desk. Calling it again with the same folder is like restarting the app."""
    desks = []

    def build(planner=None, folder="a", **options) -> Desk:
        store = Store(tmp_path / folder / "shop.db", today=lambda: TODAY)
        desk = Desk(store, search, tmp_path / folder / "threads.db", planner, **options)
        desks.append(desk)
        return desk

    yield build
    for desk in desks:
        desk.close()


# ---------- the web app, and the people who use it

HERE = "http://localhost:8000"
PASSWORD = "kettle-on-the-boil"
ADDRESS = {"name": "Nisha Verma", "phone": "9876543210", "pin": "560019", "line": "12 Station Road", "area": "", "city": "Bengaluru", "state": "Karnataka"}


@pytest.fixture
def start(make, monkeypatch, tmp_path):
    """The web app with a folder of its own and nobody's keys, whatever is in .env."""

    def build(**env):
        nothing = dict.fromkeys(("GOOGLE_API_KEY", "GOOGLE_CLIENT_ID", "GOOGLE_HOSTS", "MAIL_USER", "MAIL_PASSWORD", "QDRANT_URL", "LYZR_API_KEY"), "")
        for name, value in {**nothing, "DATA_DIR": str(tmp_path / "data"), "APPROVERS": "Priya, Kabir", "DEMO": "on", **env}.items():
            monkeypatch.setenv(name, value)
        import lineclear.web

        module = importlib.reload(lineclear.web)
        monkeypatch.setattr(module.service, "open", lambda: None)
        module.service.desk = make(publish=module.service.bus.publish)
        return module

    return build


@pytest.fixture
def web(start):
    return start()


def browser(web, at: str = HERE, **options) -> TestClient:
    return TestClient(web.app, base_url=at, **options)


def customer(web, name: str = "Nisha Verma", email: str = "nisha@example.com") -> TestClient:
    client = browser(web)
    assert client.post("/api/sign-up", json={"name": name, "email": email, "password": PASSWORD}).status_code == 200
    return client


def approver(web, name: str = "Priya") -> TestClient:
    client = browser(web)
    assert client.post("/api/desk/code", json={"code": web.service.codes.of[name]}).json()["name"] == name
    return client


def cart(*lines, speed: str = "standard", **changes) -> dict:
    """What the checkout page sends. A line is an item, or an item with its size and how many."""
    lines = [(line, "", 1) if isinstance(line, str) else line for line in lines]
    goods = sum(ITEMS[product].price * qty for product, _, qty in lines)
    return {"token": secrets.token_hex(8), "lines": [{"product": p, "size": s, "qty": n} for p, s, n in lines], "speed": speed,
            "paid_by": "UPI", "address": ADDRESS, "total": goods + shop.delivery_fee(goods, speed), **changes}


def buy(client, *lines, **options) -> list[dict]:
    reply = client.post("/api/checkout", json=cart(*lines, **options))
    assert reply.status_code == 200, reply.text
    return reply.json()["orders"]


def arrived(web, client, product: str = "electric-kettle") -> int:
    """The number of an order that has just been delivered."""
    [order] = buy(client, product)
    for _ in range(shop.HOME):
        web.service.desk.move(order["id"])
    return order["id"]
