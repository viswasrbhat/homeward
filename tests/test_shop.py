"""The shop as its customers meet it: items, an account, buying, parcels, and help from the icon at the side."""

import json
import re
from datetime import date
from pathlib import Path

import pytest
from conftest import ADDRESS, PASSWORD, approver, arrived, browser, buy, cart, customer

from lineclear import accounts, mail, shop
from lineclear.catalogue import ALSO, CATEGORIES, FEW, ITEMS, SETS, SIZES
from lineclear.desk import public
from lineclear.search import load_policy

STATIC = Path(shop.__file__).parent / "static"


# ---------- items


def test_every_item_has_a_drawing_a_fair_price_and_three_facts():
    drawings = set(re.findall(r"^  (\w+): \(", (STATIC / "art.js").read_text(encoding="utf-8"), re.M))
    for item in ITEMS.values():
        assert item.art in drawings, item.name
        assert item.price > 0 and (item.was == 0 or item.was > item.price), item.name
        assert len(item.facts) == 3 and all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in item.colors), item.name


def test_lists_about_items_only_name_items_that_exist():
    signs = [row[5] for row in CATEGORIES]
    assert {*signs, *SIZES, *FEW, *" ".join(SETS).split()} <= set(ITEMS)
    assert {row[0] for row in CATEGORIES} == {item.category for item in ITEMS.values()} == set(ALSO)


def test_an_item_page_shows_stock_and_what_goes_with_it(web):
    page = browser(web).get("/api/items/electric-kettle").json()
    assert page["left"] == 40 and page["reviews"] == [] and "electric-kettle" not in page["with"] + page["similar"]
    assert browser(web).get("/api/items/time-machine").status_code == 404


# ---------- an account


def test_signing_up_opens_an_account_and_a_second_one_is_refused(web):
    client = customer(web)
    assert client.get("/api/me").json() == {"name": "Nisha Verma", "email": "nisha@example.com", "google": False, "password": True, "addresses": []}
    again = browser(web).post("/api/sign-up", json={"name": "N", "email": "NISHA@example.com", "password": PASSWORD})
    assert (again.status_code, again.json()["detail"]) == (409, "That email already has an account. Sign in instead.")


def test_signing_in_never_makes_an_account(web):
    customer(web)
    wrong = [browser(web).post("/api/sign-in", json={"email": email, "password": password})
             for email, password in (("nobody@example.com", PASSWORD), ("nisha@example.com", "guess-guess"))]
    assert [(r.status_code, r.json()["detail"]) for r in wrong] == [(403, "That email and password do not match.")] * 2  # and never says which
    assert web.service.desk.store.by_login("customer", "email", "nobody@example.com") is None
    right = browser(web)
    assert right.post("/api/sign-in", json={"email": " Nisha@Example.com ", "password": PASSWORD}).status_code == 200
    assert right.get("/api/me").json()["name"] == "Nisha Verma"


@pytest.fixture
def google(start, monkeypatch):
    """A shop with Google sign-in, where Google vouches for whoever the test names."""
    web = start(GOOGLE_CLIENT_ID="our-shop")

    def who(token, client_id):
        if token == "forged":
            raise ValueError("Wrong number of segments")
        assert client_id == "our-shop"
        return {"google": f"g-{token}", "email": f"{token}@example.com", "name": token.title()}

    monkeypatch.setattr(accounts, "from_google", who)
    return web


def test_google_makes_an_account_only_on_the_sign_up_page(google):
    client = browser(google)
    refused = client.post("/api/google", json={"credential": "nisha"})
    assert (refused.status_code, refused.json()["detail"]) == (404, "There is no Homeward account for that Google account yet. Sign up first.")
    assert client.get("/api/me").json() is None
    assert client.post("/api/google", json={"credential": "nisha", "join": True}).json()["name"] == "Nisha"
    assert browser(google).post("/api/google", json={"credential": "nisha"}).status_code == 200
    assert browser(google).post("/api/google", json={"credential": "forged", "join": True}).status_code == 403


def test_google_takes_over_a_password_nobody_checked(google):
    """Someone may have signed up with an email that is not theirs. Its owner proves it with Google."""
    stranger = customer(google)
    assert browser(google).post("/api/google", json={"credential": "nisha"}).json()["password"] is False
    assert stranger.get("/api/me").json() is None
    assert browser(google).post("/api/sign-in", json={"email": "nisha@example.com", "password": PASSWORD}).status_code == 403


def test_without_a_client_id_there_is_no_google_sign_in(web):
    assert browser(web).get("/api/shop").json()["google"] == ""
    assert browser(web).post("/api/google", json={"credential": "nisha", "join": True}).status_code == 404


@pytest.mark.parametrize(("wrong", "field", "says"), [
    ({"email": "nisha"}, "email", "Enter an email address like name@example.com."),
    ({"password": "short"}, "password", "Use a password of at least 8 characters."),
    ({"name": "  "}, "name", "Enter a name."),
])
def test_a_form_says_what_to_fix(web, wrong, field, says):
    reply = browser(web).post("/api/sign-up", json={"name": "N", "email": "n@example.com", "password": PASSWORD} | wrong)
    assert (reply.status_code, reply.json()) == (422, {"detail": says, "field": field})


def test_a_new_password_needs_the_old_one_and_signs_out_everywhere_else(web):
    phone, laptop = customer(web), browser(web)
    laptop.post("/api/sign-in", json={"email": "nisha@example.com", "password": PASSWORD})
    assert phone.patch("/api/me", json={"password": "another-password", "current": "guess"}).status_code == 403
    assert phone.patch("/api/me", json={"password": "another-password", "current": PASSWORD}).status_code == 200
    assert phone.get("/api/me").json() and laptop.get("/api/me").json() is None
    assert phone.patch("/api/me", json={"name": "Nisha V"}).json()["name"] == "Nisha V"  # a name needs no password


def test_addresses_are_kept_and_checked(web):
    client = customer(web)
    assert client.put("/api/me/addresses", json=[ADDRESS]).json()["addresses"] == [ADDRESS]
    wrong = client.put("/api/me/addresses", json=[ADDRESS | {"pin": "0123"}])
    assert (wrong.status_code, wrong.json()["detail"]) == (422, "Enter a 6-digit PIN code.")
    assert browser(web).put("/api/me/addresses", json=[ADDRESS]).status_code == 401


def test_a_forgotten_password_is_set_with_a_code_by_email(start, monkeypatch):
    web, sent = start(MAIL_USER="shop@example.com", MAIL_PASSWORD="abcd efgh"), []
    monkeypatch.setattr(mail, "send", lambda user, password, to, subject, text: sent.append((to, re.search(r"\d{6}", text)[0])))
    monkeypatch.setattr(web.threading, "Thread", lambda target, args, daemon: type("Now", (), {"start": lambda _: target(*args)})())
    old = customer(web)
    client = browser(web)
    for email in ("nisha@example.com", "nobody@example.com"):  # the answer gives nothing away
        assert client.post("/api/forgot-password", json={"email": email}).status_code == 204
    [(to, code)] = sent
    assert to == "nisha@example.com"
    new = {"email": to, "password": "another-password"}
    assert client.post("/api/new-password", json=new | {"code": "000000" if code != "000000" else "111111"}).status_code == 403
    assert client.post("/api/new-password", json=new | {"code": code}).status_code == 200
    assert client.get("/api/me").json()["name"] == "Nisha Verma" and old.get("/api/me").json() is None
    assert client.post("/api/new-password", json=new | {"code": code}).status_code == 403  # good for one use


def test_a_code_dies_after_five_wrong_tries(web):
    resets = web.service.resets
    code = resets.make("Nisha@example.com")
    assert not any(resets.ok("nisha@example.com", "nothing") for _ in range(5))
    assert not resets.ok("nisha@example.com", code)
    assert resets.ok("nisha@example.com", f" {resets.make('nisha@example.com')} ")


def test_without_email_set_up_the_shop_says_so(web):
    assert browser(web).get("/api/shop").json()["mail"] is False
    assert browser(web).post("/api/forgot-password", json={"email": "nisha@example.com"}).status_code == 404


def test_guessing_a_password_is_slowed_down(web):
    client = browser(web)
    tries = [client.post("/api/sign-in", json={"email": "nisha@example.com", "password": f"guess-{n}"}).status_code for n in range(12)]
    assert tries == [403] * 10 + [429] * 2


def test_a_whole_campus_can_share_one_address(web):
    people = [f"person{n}@example.com" for n in range(8)]
    for email in people:
        customer(web, "Someone New", email)
    for email in people:  # two slips each, within the same minute
        tries = [browser(web).post("/api/sign-in", json={"email": email, "password": typed}).status_code for typed in ("slip-of-hand", "slip-of-hand", PASSWORD)]
        assert tries == [403, 403, 200]


def test_closing_an_account_forgets_the_person_and_keeps_the_books(web):
    client, desk = customer(web), web.service.desk
    [order] = buy(client, "electric-kettle")
    client.post("/api/chat", json={"text": "hello"})
    cid = client.get("/api/state").json()["customer"]["id"]
    assert client.post("/api/me/close", json={"password": "guess"}).status_code == 403
    waits = client.post("/api/me/close", json={"password": PASSWORD})
    assert (waits.status_code, waits.json()["detail"]) == (409, "A parcel is still on its way. Close the account once it has arrived.")
    for _ in range(shop.HOME):
        desk.move(order["id"])
    assert client.post("/api/me/close", json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/me").json() is None
    assert "nisha" not in json.dumps([desk.store.customer(cid), desk.about(cid), desk.store.purchase(1)]).lower()
    assert desk.store.order(order["id"])["amount"] == 1899
    customer(web)  # the email is free again


# ---------- buying


def test_a_cart_becomes_one_order_for_each_line(web):
    client = customer(web)
    socks, jacket = buy(client, ("rain-jacket", "M", 2), "ankle-socks-5-pairs", speed="express", token="cart-one")
    assert (jacket["item"], jacket["size"], jacket["qty"], jacket["status"]) == ("Rain jacket", "M", 2, "processing")
    assert jacket["delivery"] + socks["delivery"] == shop.EXPRESS  # shared, so refunding both returns every rupee
    assert jacket["amount"] + socks["amount"] == jacket["purchase"]["total"] == cart(("rain-jacket", "M", 2), "ankle-socks-5-pairs", speed="express")["total"]
    assert jacket["purchase"]["address"] == ADDRESS and jacket["expected_on"] == "2026-12-25"
    assert [o["id"] for o in client.get("/api/orders").json()] == [socks["id"], jacket["id"]]


def test_pressing_pay_twice_buys_once(web):
    client = customer(web)
    one = cart("electric-kettle")
    assert client.post("/api/checkout", json=one).json() == client.post("/api/checkout", json=one).json()
    assert len(client.get("/api/orders").json()) == 1
    buy(customer(web, "Ravi", "ravi@example.com"), "electric-kettle", token=one["token"])  # another customer's token is their own


@pytest.mark.parametrize(("order", "says"), [
    (cart("electric-kettle", total=1), "A price has changed. Go back to your cart and check it."),
    (cart("instant-camera"), "Instant camera is sold out."),
    (cart(("carrom-board", "", 3)), "Only 2 left of Carrom board. Change it in your cart."),
    (cart("rain-jacket"), "Choose a size for Rain jacket."),
    (cart(("electric-kettle", "M", 1)), "Choose a size for Electric kettle."),
])
def test_a_cart_that_cannot_be_bought_says_why(web, order, says):
    client = customer(web)
    reply = client.post("/api/checkout", json=order)
    assert (reply.status_code, reply.json()["detail"]) == (409, says)
    assert client.get("/api/orders").json() == []


def test_the_last_one_is_sold_once_and_comes_back_when_cancelled(web):
    one, two = customer(web), customer(web, "Ravi", "ravi@example.com")
    [board] = buy(one, ("carrom-board", "", 2))
    assert two.post("/api/checkout", json=cart("carrom-board")).status_code == 409
    one.post("/api/chat", json={"text": f"cancel order {board['id']}"})
    [request] = approver(web).get("/api/desk/state").json()["requests"]
    web.service.desk.decide(request["id"], True, "Priya", request["digest"])
    assert two.get("/api/shop").json()["left"]["carrom-board"] == 2


def test_only_someone_signed_in_can_buy(web):
    assert browser(web).post("/api/checkout", json=cart("electric-kettle")).status_code == 401


@pytest.mark.parametrize(("goods", "speed", "fee"), [(499, "standard", 49), (500, "standard", 0), (54990, "express", 99)])
def test_delivery_fees(goods, speed, fee):
    assert shop.delivery_fee(goods, speed) == fee
    assert all(sum(shop.share(fee, lines)) == fee for lines in range(1, 21))


def test_delivery_counts_working_days():
    friday = date(2026, 12, 25)
    assert shop.arrives(friday, "express") == date(2026, 12, 29) and shop.arrives(friday, "standard") == date(2026, 12, 31)


def test_the_policy_and_the_shop_promise_the_same():
    says = {p["section"]: p["text"] for p in load_policy()}
    assert f"free above ₹{shop.FREE_ABOVE} and costs ₹{shop.STANDARD} below" in says[10] and f"costs ₹{shop.EXPRESS}" in says[10]
    for speed, days in shop.WORKING_DAYS.items():
        low, high = re.search(rf"{speed} delivery takes (\d) to (\d) working days", says[10], re.I).groups()
        assert int(low) <= days <= int(high), speed
    assert all(way.lower() in says[13].lower().replace("cards", "card") for way in shop.Payment.__args__)


# ---------- parcels


def test_a_parcel_goes_from_stop_to_stop_until_it_is_home(web):
    client, seen = customer(web), []
    [order] = buy(client, "electric-kettle")
    for _ in range(shop.HOME + 1):
        now = client.get("/api/orders").json()[0]
        seen.append((shop.STOPS[now["stop"]], now["status"], len(now["stops"])))
        client.post(f"/api/orders/{order['id']}/hurry")
    assert seen == [("Ordered", "processing", 1), ("Packed", "processing", 2), ("Shipped", "shipped", 3),
                    ("Out for delivery", "shipped", 4), ("Delivered", "delivered", 5)]
    assert now["moving"] is False and now["expected_on"] == "2026-12-23"


def test_nobody_can_move_or_see_another_customers_parcel(web):
    [order] = buy(customer(web), "electric-kettle")
    other = customer(web, "Ravi", "ravi@example.com")
    assert other.post(f"/api/orders/{order['id']}/hurry").status_code == 404
    assert other.get("/api/orders").json() == [] and web.service.desk.store.order(order["id"])["stop"] == 0


def test_a_parcel_waits_while_a_request_is_open(web):
    client, store = customer(web), web.service.desk.store
    store.pace = -1  # every parcel is due at once
    [order] = buy(client, "electric-kettle")
    assert store.due() == [order["id"]]
    client.post("/api/chat", json={"text": f"cancel order {order['id']}"})
    web.service.desk.deliver()
    assert store.due() == [] and store.order(order["id"])["stop"] == 0


def test_without_the_demo_parcels_keep_to_the_promised_day(start):
    web = start(DEMO="off")
    client = customer(web)
    [order] = buy(client, "electric-kettle")
    assert client.post(f"/api/orders/{order['id']}/hurry").status_code == 404


def test_a_review_needs_the_item_to_have_arrived(web):
    client, review = customer(web), {"stars": 5, "text": "Boils in two minutes."}
    assert client.post("/api/items/electric-kettle/review", json=review).status_code == 409
    arrived(web, client)
    for text in (review["text"], "Still boils in two minutes."):  # a second one replaces the first
        assert client.post("/api/items/electric-kettle/review", json=review | {"text": text}).status_code == 204
    [mine] = client.get("/api/items/electric-kettle").json()["reviews"]
    assert (mine["name"], mine["text"], mine["mine"]) == ("Nisha", "Still boils in two minutes.", True)
    assert browser(web).get("/api/items/electric-kettle").json()["reviews"][0]["mine"] is False


# ---------- help


def test_looking_around_makes_no_record_of_anyone(web):
    client, before = browser(web), len(web.service.desk.store.people())
    assert client.get("/api/state").json() == {"ready": True, "customer": None, "orders": [], "messages": [], "requests": []}
    assert client.get("/api/events").status_code == 401 and not client.cookies
    assert len(web.service.desk.store.people()) == before


def test_a_guest_gets_general_answers_and_nothing_about_orders(web):
    guest = browser(web)
    assert "3 to 5 working days" in guest.post("/api/chat", json={"text": "How long does delivery take?"}).json()["text"]
    for text in ("refund order 1047", "where is my order?", "cancel 1051"):
        answer = guest.post("/api/chat", json={"text": text}).json()
        assert answer["text"].startswith("Sign in first") and answer["extra"]["sign_in"], text
    state = guest.get("/api/state").json()
    assert (state["customer"]["name"], state["customer"]["guest"], state["orders"], state["requests"]) == ("Guest 1", True, [], [])
    assert not web.service.desk.queue()["requests"] and guest.get("/api/orders").status_code == 401


def test_a_guest_can_reach_a_person(web):
    guest = browser(web)
    guest.post("/api/chat", json={"text": "Can I talk to a person?"})
    [case] = web.service.desk.queue()["cases"]
    assert (case["customer"], case["reason"]) == ("Guest 1", "asked_for_person")


@pytest.mark.parametrize("path", ["/api/sign-up", "/api/sign-in"])
def test_a_guests_chat_comes_along_when_they_sign_in(web, path):
    if path == "/api/sign-in":
        customer(web)
    guest = browser(web)
    guest.post("/api/chat", json={"text": "I want to talk to a human"})
    assert guest.post(path, json={"name": "Nisha Verma", "email": "nisha@example.com", "password": PASSWORD}).status_code == 200
    state = guest.get("/api/state").json()
    assert state["customer"]["guest"] is False and state["messages"][0]["text"] == "I want to talk to a human"
    assert [c["customer"] for c in web.service.desk.queue()["cases"]] == ["Nisha Verma"]
    assert not [p for p in web.service.desk.store.people() if p["kind"] == "guest"]


def test_a_customer_never_sees_how_the_agent_works(web):
    client, desk = customer(web), approver(web)
    client.post("/api/chat", json={"text": f"refund order {arrived(web, client)}"})
    [request] = desk.get("/api/desk/state").json()["requests"]
    desk.post(f"/api/desk/requests/{request['id']}/decision", json={"approve": True, "digest": request["digest"]})
    client.post("/api/chat", json={"text": "I want to talk to a human"})
    everything = json.dumps([client.get(p).json() for p in ("/api/state", "/api/orders", "/api/me")] + [client.post("/api/chat", json={"text": "where is it?"}).json()])
    for inside in ("steps", "planner", "basic", "tool", "digest", "checks", "summary", "decided_by", "Priya", "conversation"):
        assert f'"{inside}"' not in everything, inside
    assert client.get("/api/state").json()["requests"][0]["status"] == "paid"


def test_what_a_customer_may_see_is_a_short_list():
    step = {"n": 0, "tool": "get_order", "args": {"order_id": 1047}, "state": "ok", "result": {"amount": 1899}}
    assert public("step", step) == {"doing": "Checking order 1047"}
    assert public("step", {**step, "tool": "create_cancellation_request"}) == {"doing": "Checking order 1047"}
    assert public("refused", {"order_id": 1042, "label": "Day 45 of 30", "customer_id": "asha"}) == {"order_id": 1042}
    for staff_only in ("case", "chat", "shift", "something new"):
        assert public(staff_only, {"summary": "secret"}) is None


@pytest.mark.parametrize("text", ["", "x" * 1001])
def test_silly_messages_are_refused(web, text):
    assert customer(web).post("/api/chat", json={"text": text}).status_code == 422


def test_one_customer_cannot_flood_the_agent(web):
    web.service.messages.most = 2
    one, two = customer(web), customer(web, "Ravi", "ravi@example.com")
    assert [one.post("/api/chat", json={"text": "hi"}).status_code for _ in range(3)] == [200, 200, 429]
    assert two.post("/api/chat", json={"text": "hi"}).status_code == 200
