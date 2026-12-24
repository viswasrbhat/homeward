"""Homeward Support: signing in, approving, chats, customers, who is on shift, and the record of it all."""

import asyncio
import csv
from datetime import timedelta

import pytest
from conftest import PASSWORD, approver, arrived, browser, buy, customer

from lineclear import accounts


def ask_for_a_refund(web, client, desk) -> dict:
    client.post("/api/chat", json={"text": f"refund order {arrived(web, client)}"})
    return desk.get("/api/desk/state").json()["requests"][-1]


def decide(desk, request, approve=True, **more):
    return desk.post(f"/api/desk/requests/{request['id']}/decision", json={"approve": approve, "digest": request["digest"], **more})


def who(client) -> str:
    return client.get("/api/state").json()["customer"]["id"]


# ---------- signing in


STAFF_ONLY = [
    ("GET", "/api/desk/state"), ("GET", "/api/desk/events"), ("POST", "/api/desk/looking"), ("POST", "/api/desk/login"),
    ("POST", "/api/desk/requests/1/decision"), ("POST", "/api/desk/cases/1/reply"), ("POST", "/api/desk/cases/1/close"),
    ("POST", "/api/desk/requests/1/photo"), ("GET", "/api/desk/photos/1"), ("POST", "/api/desk/cases/1/request"), ("GET", "/api/desk/insights"),
    ("GET", "/api/desk/customers"), ("GET", "/api/desk/customers/asha"), ("POST", "/api/desk/customers/asha/reply"),
    ("POST", "/api/desk/customers/asha/hand-back"), ("GET", "/api/desk/history"), ("GET", "/api/desk/history.csv"),
    ("GET", "/api/demo/people"), ("GET", "/api/demo/as/asha/state"), ("GET", "/api/demo/as/asha/events"),
    ("POST", "/api/demo/as/asha/chat"), ("POST", "/api/demo/as/asha/chat/photo"), ("POST", "/api/demo/as/asha/chat/new"), ("POST", "/api/demo/reset"),
]


def test_a_customer_cannot_reach_the_staff_side(web):
    client = customer(web)
    for method, path in STAFF_ONLY:
        assert client.request(method, path, json={} if method == "POST" else None).status_code == 401, path


def test_the_list_above_is_complete(web):
    open_to_all = {"/api/desk/door", "/api/desk/code", "/api/desk/sign-in", "/api/desk/google", "/api/desk/sign-out"}
    paths = {r.path for r in web.app.routes if getattr(r, "path", "").startswith(("/api/desk", "/api/demo"))} - open_to_all
    listed = {p.replace("/requests/1", "/requests/{request_id}").replace("/cases/1", "/cases/{case_id}").replace("/photos/1", "/photos/{photo_id}").replace("/asha", "/{cid}") for _, p in STAFF_ONLY}
    assert paths <= listed


@pytest.mark.parametrize("page", ["/desk", "/desk/chats", "/desk/customers", "/desk/insights", "/desk/history", "/demo"])
def test_staff_pages_ask_for_a_sign_in(web, page):
    client = browser(web, follow_redirects=False)
    assert client.get(page).headers["location"] == f"/desk/sign-in?next={page}"
    assert client.get(f"{page}?code=WRONG").headers["location"] == f"/desk/sign-in?next={page}&wrong=1"
    link = client.get(f"{page}?code={web.service.codes.of['Kabir']}")
    assert (link.status_code, link.headers["location"]) == (303, page)  # the code leaves the address bar
    assert client.get(page).status_code == 200
    assert client.get("/api/desk/state").json()["name"] == "Kabir"


def test_a_code_can_be_typed_loosely_but_not_guessed(web):
    code, client = web.service.codes.of["Priya"], browser(web)
    assert client.post("/api/desk/code", json={"code": f" {code.lower().replace('-', ' ')} "}).status_code == 200
    assert client.post("/api/desk/code", json={"code": ""}).status_code == 403
    assert client.post("/api/desk/code", json={"code": code[:-1]}).status_code == 403


def test_guessing_codes_is_slowed_down_and_logged(web):
    client = browser(web)
    tries = [client.post("/api/desk/code", json={"code": f"AAAA-{n:04}"}).status_code for n in range(62)]
    assert tries == [403] * 60 + [429] * 2
    assert client.post("/api/desk/code", json={"code": web.service.codes.of["Priya"]}).status_code == 429
    assert [r["action"] for r in web.service.desk.store.history()] == ["tried a wrong code"] * 60


def test_forged_and_borrowed_cookies_do_nothing(web):
    for role, cookie in (("approver", "Priya"), ("approver", customer(web).cookies["customer"]), ("customer", "asha")):
        client = browser(web, cookies={role: cookie})
        assert client.get("/api/desk/state").status_code == 401
        assert client.get("/api/me").json() is None and client.get("/api/state").json()["customer"] is None


def test_a_session_ends_on_sign_out_with_time_or_when_the_name_is_taken_off(web, monkeypatch):
    desk = approver(web)
    assert desk.get("/api/desk/state").status_code == 200
    monkeypatch.setitem(web.service.sessions.hours, "approver", -1)
    assert desk.get("/api/desk/state").status_code == 401
    monkeypatch.undo()

    with monkeypatch.context() as gone:
        gone.delitem(web.service.codes.of, "Priya")
        assert desk.get("/api/desk/state").status_code == 401

    other_device, copied = approver(web), desk.cookies["approver"]
    assert desk.post("/api/desk/sign-out").status_code == 204
    assert desk.get("/api/desk/state").status_code == 401
    desk.cookies.set("approver", copied)
    assert desk.get("/api/desk/state").status_code == 401  # a copied cookie died with it
    assert web.service.sessions._sign["approver"].loads(copied)[1] in web.service.desk.store.ended()  # and stays dead after a restart
    assert other_device.get("/api/desk/state").status_code == 200
    assert desk.post("/api/desk/sign-out").status_code == 204  # twice is fine


def test_an_approver_can_choose_a_login_of_their_own(web):
    desk, tablet = approver(web), approver(web)
    login = {"email": "priya@example.com", "password": PASSWORD}
    assert browser(web).post("/api/desk/sign-in", json=login).status_code == 403
    assert desk.post("/api/desk/login", json=login).json() == {"name": "Priya", "email": "priya@example.com", "google": False}
    assert desk.get("/api/desk/state").status_code == 200 and tablet.get("/api/desk/state").status_code == 401  # a new password ends old sessions
    assert browser(web).post("/api/desk/sign-in", json=login).json()["name"] == "Priya"
    taken = approver(web, "Kabir").post("/api/desk/login", json=login)
    assert (taken.status_code, taken.json()["detail"]) == (409, "Someone else already uses that email.")
    del web.service.codes.of["Priya"]
    assert browser(web).post("/api/desk/sign-in", json=login).status_code == 403  # off the list, out of the desk


def test_a_customers_login_does_not_open_the_desk(web):
    customer(web)
    assert browser(web).post("/api/desk/sign-in", json={"email": "nisha@example.com", "password": PASSWORD}).status_code == 403


def test_google_opens_the_desk_only_for_an_account_an_approver_connected(start, monkeypatch):
    web = start(GOOGLE_CLIENT_ID="our-shop")
    monkeypatch.setattr(accounts, "from_google", lambda token, _: {"google": f"g-{token}", "email": f"{token}@example.com", "name": token})
    stranger = browser(web)
    refused = stranger.post("/api/desk/google", json={"credential": "priya", "join": True})
    assert (refused.status_code, refused.json()["detail"]) == (404, "priya@example.com is not connected to an approver yet.")
    assert stranger.get("/api/desk/state").status_code == 401 and web.service.desk.store.person("approver", "Priya") is None  # nothing was saved
    assert approver(web).post("/api/desk/google", json={"credential": "priya"}).json()["google"] is True  # signed in with a staff code, so it is theirs
    assert browser(web).post("/api/desk/google", json={"credential": "priya"}).json()["name"] == "Priya"


# ---------- approving


def test_the_first_decision_wins_and_carries_a_name(web):
    client, priya, kabir = customer(web), approver(web), approver(web, "Kabir")
    request = ask_for_a_refund(web, client, priya)
    assert client.get("/api/state").json()["requests"][0]["status"] == "pending"
    assert decide(priya, request | {"digest": "stale"}).status_code == 409
    done = decide(kabir, request).json()
    assert (done["status"], done["decided_by"]) == ("paid", "Kabir")
    late = decide(priya, request, approve=False)
    assert (late.status_code, late.json()["detail"]) == (409, "Already paid by Kabir.")
    assert client.get("/api/state").json()["requests"][0]["status"] == "paid"
    assert client.get("/api/orders").json()[0]["status"] == "refunded"


def test_the_page_holds_todays_work_and_whatever_still_waits(web):
    client, desk = customer(web), approver(web)
    decide(desk, ask_for_a_refund(web, client, desk))
    client.post("/api/chat", json={"text": "I want to talk to a human"})
    [lamp] = buy(client, "desk-lamp")
    client.post("/api/chat", json={"text": f"cancel order {lamp['id']}"})
    seen = lambda: desk.get("/api/desk/state").json()  # noqa: E731
    assert [r["status"] for r in seen()["requests"]] == ["paid", "pending"] and len(seen()["cases"]) == 1

    store = web.service.desk.store
    tomorrow = store.today() + timedelta(days=1)
    store.today = lambda: tomorrow
    assert [r["status"] for r in seen()["requests"]] == ["pending"] and len(seen()["cases"]) == 1
    assert "paid back" in [r["action"] for r in desk.get("/api/desk/history").json()]  # nothing is lost


# ---------- chats


def test_every_chat_is_listed_with_who_has_to_act(web):
    client, guest, desk = customer(web), browser(web), approver(web)
    client.post("/api/chat", json={"text": "How long does delivery take?"})
    guest.post("/api/chat", json={"text": "I want to talk to a human"})
    first, second = desk.get("/api/desk/state").json()["chats"]
    assert (first["customer"], first["guest"], first["case"]["reason"]) == ("Guest 1", 1, "asked_for_person")
    assert (second["customer"], second["guest"], second["case"]) == ("Nisha Verma", 0, None)
    client.post("/api/me/close", json={"password": PASSWORD})
    assert [c["customer"] for c in desk.get("/api/desk/state").json()["chats"]] == ["Guest 1"]


def test_a_person_can_take_a_chat_over_and_hand_it_back(web):
    client, desk = customer(web), approver(web)
    client.post("/api/chat", json={"text": "How long does delivery take?"})
    cid = who(client)
    assert desk.post(f"/api/desk/customers/{cid}/reply", json={"text": "Hello, how can I help?"}).status_code == 200
    last = client.get("/api/state").json()["messages"][-1]
    assert (last["role"], last["author"], last["text"]) == ("person", "Priya", "Hello, how can I help?")

    client.post("/api/chat", json={"text": "Is it free?"})  # the agent keeps quiet
    seen = desk.get(f"/api/desk/customers/{cid}").json()
    assert [m["role"] for m in seen["messages"]] == ["customer", "agent", "person", "customer"]
    assert desk.get("/api/desk/state").json()["chats"][0]["case"]["since"] == ["Is it free?"]

    assert desk.post(f"/api/desk/customers/{cid}/hand-back").status_code == 204
    assert client.post("/api/chat", json={"text": "Is it free?"}).json()["role"] == "agent"
    late = desk.post(f"/api/desk/customers/{cid}/hand-back")
    assert (late.status_code, late.json()["detail"]) == (409, "The agent already has this chat again.")
    assert desk.post("/api/desk/customers/nobody/reply", json={"text": "Hello?"}).status_code == 404


def test_a_closed_chat_stays_closed(web):
    client, priya, kabir = customer(web), approver(web), approver(web, "Kabir")
    client.post("/api/chat", json={"text": "I want to talk to a human"})
    [case] = priya.get("/api/desk/state").json()["cases"]
    url = f"/api/desk/cases/{case['id']}"
    assert priya.post(f"{url}/close").json()["closed_by"] == "Priya"
    for late in (kabir.post(f"{url}/close"), kabir.post(f"{url}/reply", json={"text": "Hello?"})):
        assert (late.status_code, late.json()["detail"]) == (409, "Already closed by Priya.")
    assert "Hello?" not in client.get("/api/state").text
    assert [r["actor"] for r in kabir.get("/api/desk/history").json() if r["action"] == "finished the chat"] == ["Priya"]
    assert priya.post("/api/desk/cases/999/close").status_code == priya.post("/api/desk/cases/999/reply", json={"text": "x"}).status_code == 404


# ---------- customers


def test_a_customer_is_found_by_name_email_or_order(web):
    client, desk = customer(web), approver(web)
    browser(web).post("/api/chat", json={"text": "hello"})
    [order] = buy(client, "electric-kettle")
    find = lambda q: [c["name"] for c in desk.get("/api/desk/customers", params={"q": q}).json()]  # noqa: E731
    assert find("nisha") == find("NISHA@example") == find(str(order["id"])) == ["Nisha Verma"]
    assert find("1047") == ["Asha Rao"] and find("nobody") == find("guest") == find("%") == []
    assert find("") == ["Nisha Verma", "Meera Iyer", "Ravi Kumar", "Asha Rao"]  # whoever bought last comes first


def test_an_approver_sees_everything_about_one_customer(web):
    client, desk = customer(web), approver(web)
    request = ask_for_a_refund(web, client, desk)
    client.post("/api/chat/new")
    client.post("/api/chat", json={"text": "How long does delivery take?"})
    about = desk.get(f"/api/desk/customers/{who(client)}").json()
    assert (about["name"], about["email"], about["guest"]) == ("Nisha Verma", "nisha@example.com", False)
    assert [o["id"] for o in about["orders"]] == [request["order_id"]] and about["orders"][0]["picture"]["art"] == "kettle"
    assert [r["id"] for r in about["requests"]] == [request["id"]]
    assert [m["role"] for m in about["messages"]] == ["customer", "agent"] * 2 and about["messages"][1]["extra"]["steps"]  # both chats
    assert "password" not in str(about) and "google" not in str(about)
    assert desk.get("/api/desk/customers/nobody").status_code == 404


# ---------- who is on shift


def test_others_see_who_is_on_shift_and_what_they_have_open(web, monkeypatch):
    monkeypatch.setattr(web, "_signed_in", lambda request: "Priya")
    kabir = approver(web, "Kabir")
    shift = lambda: kabir.get("/api/desk/state").json()["shift"]  # noqa: E731

    async def run():
        web.service.bus.attach(asyncio.get_running_loop())
        line = web.desk_events("Priya", None, "tab-1")
        assert (await anext(line)).event == "hello"
        assert web.service.shift.people() == [{"name": "Priya", "at": []}]
        web.looking(web.Looking(tab="tab-1", at="r1"), "Priya")
        web.looking(web.Looking(tab="tab-1", at="r2"), "Kabir")  # not Kabir's tab
        news = await anext(line)
        while news.data["people"] != [{"name": "Priya", "at": ["r1"]}]:
            news = await anext(line)
        assert news.event == "shift"
        await line.aclose()

    asyncio.run(run())
    assert shift() == []


# ---------- the record


def test_history_says_who_did_what(web):
    client, desk = customer(web), approver(web)
    web.service.desk.chat("asha", "refund order 1042")
    request = ask_for_a_refund(web, client, desk)
    decide(desk, request)
    seen = [(r["actor"], r["action"], r["order_id"], r["customer"]) for r in desk.get("/api/desk/history").json()]
    order = request["order_id"]
    assert seen == [
        ("system", "paid back", order, "Nisha Verma"), ("Priya", "approved", order, "Nisha Verma"), ("agent", "asked for a refund", order, "Nisha Verma"),
        ("rules", "refused a refund", 1042, "Asha Rao"), ("Priya", "signed in", None, None),
    ]
    sheet = desk.get("/api/desk/history.csv")
    assert "homeward-history.csv" in sheet.headers["content-disposition"]
    rows = list(csv.reader(sheet.text.lstrip("\ufeff").splitlines()))
    assert rows[0][:3] == ["When", "Who", "What"] and [r[1] for r in rows[1:]] == [r[0] for r in seen]


def test_the_download_cannot_run_formulas(web):
    client, desk = customer(web, "=1+1"), approver(web)
    decide(desk, ask_for_a_refund(web, client, desk), approve=False, note="=HYPERLINK(1)")
    assert client.get("/api/state").json()["messages"][-1]["text"].endswith("was not approved. =HYPERLINK(1)")
    [row] = [r for r in csv.reader(desk.get("/api/desk/history.csv").text.splitlines()) if r[2] == "rejected"]
    assert (row[4], row[-1]) == ("'=1+1", "'=HYPERLINK(1)")


# ---------- the demo, and running without it


def test_the_demo_shows_a_sample_customer_with_the_steps(web):
    desk = approver(web)
    assert [p["id"] for p in desk.get("/api/demo/people").json()] == ["asha", "ravi", "meera"]
    assert desk.post("/api/demo/as/asha/chat", json={"text": "refund order 1047"}).json()["extra"]["steps"]
    assert desk.get("/api/demo/as/asha/state").json()["requests"][0]["status"] == "pending"
    assert desk.get("/api/demo/as/nobody/state").status_code == 404


def test_the_demo_never_opens_a_real_account(web):
    client, desk = customer(web), approver(web)
    assert "Nisha" not in desk.get("/api/demo/people").text
    assert desk.get(f"/api/demo/as/{who(client)}/state").status_code == 404
    assert desk.post(f"/api/demo/as/{who(client)}/chat", json={"text": "hello"}).status_code == 404


def test_a_demo_reset_keeps_accounts_and_sessions(web):
    client, desk = customer(web), approver(web)
    ask_for_a_refund(web, client, desk)
    gone = customer(web, "Ravi", "ravi@example.com")
    copied = gone.cookies["customer"]
    gone.post("/api/sign-out")
    assert desk.post("/api/demo/reset").status_code == 204
    state = desk.get("/api/desk/state").json()
    assert state["requests"] == state["chats"] == [] and state["name"] == "Priya"
    assert client.get("/api/me").json()["name"] == "Nisha Verma" and client.get("/api/orders").json() == []
    gone.cookies.set("customer", copied)
    assert gone.get("/api/me").json() is None


def test_without_the_demo_nothing_of_it_is_left(start):
    web = start(DEMO="off")
    desk = approver(web)
    for path in ("/demo", "/results", "/api/results", "/api/demo/people"):
        assert desk.get(path).status_code == 404, path
    assert desk.post("/api/demo/reset").status_code == 404
    assert desk.get("/api/desk/state").json()["demo"] is False
    assert browser(web).get("/api/shop").json()["approvers"] == ""  # and the shop does not point to the staff door
