"""What only people can do: refund the cases the agent passes on, approve large amounts in pairs, and look at photos."""

import sqlite3
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from conftest import TODAY, approver, arrived, browser, buy, customer
from PIL import Image

from evals import audit
from lineclear import insights, photos
from lineclear.db import PEOPLE, Conflict, Store


def picture(kind: str = "JPEG", size=(1600, 1200), **more) -> bytes:
    out = BytesIO()
    Image.new("RGB", size, "#c33").save(out, kind, **more)
    return out.getvalue()


def passed_on(desk, cid="asha", say="refund order 1053") -> dict:
    """The case after a customer asked for something the agent may not request."""
    desk.chat(cid, say)
    return desk.queue()["cases"][-1]


def paid(desk) -> list[int]:
    return [p["order_id"] for p in desk.store.all("SELECT * FROM payments")]


def broken_rules(desk) -> list[str]:
    return audit.database(desk.store.path)


# ---------- the cases the agent passes on


def test_a_large_refund_needs_two_different_people(make):
    desk = make()
    case = passed_on(desk)
    assert case["may_send"] == {"kind": "refund", "money": "₹14,999"}
    request = desk.raise_request(case["id"], "Priya")
    assert (request["status"], request["raised_by"], request["two"]) == ("pending", "Priya", True) and paid(desk) == []

    first = desk.decide(request["id"], True, "Priya", request["digest"])
    assert (first["status"], first["first_by"], first["decided_by"]) == ("pending", "Priya", None) and paid(desk) == []
    assert desk.approvals.is_waiting(request["id"])
    with pytest.raises(Conflict, match="Someone else"):
        desk.decide(request["id"], True, "Priya", request["digest"])
    assert paid(desk) == []

    last = desk.decide(request["id"], True, "Kabir", request["digest"])
    assert (last["status"], last["first_by"], last["decided_by"]) == ("paid", "Priya", "Kabir") and paid(desk) == [1053]
    assert desk.store.order(1053)["status"] == "refunded" and broken_rules(desk) == []


def test_the_second_person_can_still_say_no(make):
    desk = make()
    request = desk.raise_request(passed_on(desk)["id"], "Priya")
    desk.decide(request["id"], True, "Priya", request["digest"])
    assert desk.decide(request["id"], False, "Kabir", request["digest"], "Not this one.")["status"] == "rejected"
    assert paid(desk) == [] and "Not this one." in desk.store.messages(desk.store.customer("asha")["conversation"])[-1]["text"]


def test_a_large_order_that_has_not_shipped_is_cancelled(make):
    desk = make()
    request = desk.raise_request(passed_on(desk, "meera", "cancel order 1052")["id"], "Priya")
    assert (request["kind"], request["amount"]) == ("cancel", 12499)
    for name in ("Priya", "Kabir"):
        desk.decide(request["id"], True, name, request["digest"])
    assert desk.store.order(1052)["status"] == "cancelled" and broken_rules(desk) == []


def test_one_person_decides_on_a_damaged_final_sale_item(make):
    desk = make()
    request = desk.raise_request(passed_on(desk, say="refund order 1058, it arrived broken")["id"], "Priya")
    assert "Final sale, damaged" in [c["label"] for c in request["checks"]] and not request["two"]
    assert desk.decide(request["id"], True, "Priya", request["digest"])["status"] == "paid"
    assert paid(desk) == [1058] and broken_rules(desk) == []


def test_the_customer_is_told_and_the_agent_has_the_chat_again(make):
    desk = make()
    case = passed_on(desk)
    desk.raise_request(case["id"], "Priya")
    last = desk.store.messages(case["conversation"])[-1]
    assert (last["role"], last["author"]) == ("person", "Priya")
    assert last["text"] == "I've sent your refund of ₹14,999 for order 1053 for approval. Two people check it."
    assert desk.store.case(case["id"])["closed_by"] == "Priya"
    assert desk.chat("asha", "any news on order 1053?")["text"] == "The refund for order 1053 is waiting for approval."


def test_a_case_is_sent_once_and_only_if_it_is_about_money(make):
    desk = make()
    case = passed_on(desk)
    desk.raise_request(case["id"], "Priya")
    with pytest.raises(Conflict, match="Already closed by Priya"):
        desk.raise_request(case["id"], "Kabir")
    other = passed_on(desk, "ravi", "I want to talk to a human")
    assert other["may_send"] is None
    with pytest.raises(Conflict, match="nothing to pay back"):
        desk.raise_request(other["id"], "Priya")


def test_a_person_cannot_go_round_the_other_rules(make):
    desk = make()
    case = passed_on(desk)
    with desk.store.write() as c:
        c.execute("UPDATE orders SET ordered_on=? WHERE id=1053", ((TODAY - timedelta(days=31)).isoformat(),))
    assert desk.view_case(desk.store.case(case["id"]))["may_send"] is None
    with pytest.raises(Conflict, match="Refunds close after 30 days"):
        desk.raise_request(case["id"], "Priya")
    assert desk.queue()["requests"] == []


def test_a_slow_answer_to_a_case_does_not_cost_the_customer(make):
    desk = make()
    with desk.store.write() as c:
        c.execute("UPDATE orders SET ordered_on=? WHERE id=1053", ((TODAY - timedelta(days=30)).isoformat(),))
    case = passed_on(desk)
    desk.store.today = lambda: TODAY + timedelta(days=2)
    request = desk.raise_request(case["id"], "Priya")
    for name in ("Priya", "Kabir"):
        desk.decide(request["id"], True, name, request["digest"])
    assert paid(desk) == [1053] and broken_rules(desk) == []


def test_the_first_of_two_survives_a_restart(make):
    first = make()
    request = first.raise_request(passed_on(first)["id"], "Priya")
    first.decide(request["id"], True, "Priya", request["digest"])
    first.close()
    again = make()
    assert again.approvals.recover() == 0 and paid(again) == []
    again.decide(request["id"], True, "Kabir", request["digest"])
    assert paid(again) == [1053]


@pytest.mark.parametrize("first", ["NULL", "'Priya'"])
def test_the_database_itself_refuses_one_person_on_a_large_amount(make, first):
    desk = make()
    request = desk.raise_request(passed_on(desk)["id"], "Priya")
    with pytest.raises(sqlite3.IntegrityError, match="no approval"), desk.store.write() as c:
        c.execute(f"UPDATE requests SET status='approved', first_by={first}, decided_by='Priya' WHERE id=?", (request["id"],))
        c.execute("INSERT INTO payments(request_id,order_id,kind,amount,paid_at) VALUES(?,1053,'refund',14999,'x')", (request["id"],))
    assert paid(desk) == []


@pytest.mark.parametrize("sql", ["UPDATE requests SET first_by='Kabir'", "UPDATE requests SET raised_by='Kabir'"])
def test_names_on_a_request_cannot_be_changed(make, sql):
    desk = make()
    request = desk.raise_request(passed_on(desk)["id"], "Priya")
    desk.decide(request["id"], True, "Priya", request["digest"])
    with pytest.raises(sqlite3.IntegrityError), desk.store.write() as c:
        c.execute(sql)


def test_the_rule_checker_finds_what_slipped_through(make):
    desk = make()
    with desk.store.write() as c:
        for trigger in ("payment_needs_approval", "paid_back_needs_payment"):
            c.execute(f"DROP TRIGGER {trigger}")
        for rid, order, amount in ((1, 1053, 14999), (2, 1058, 799)):
            c.execute("INSERT INTO requests(id,kind,order_id,customer_id,conversation,amount,reason,said,checks,digest,created_at,status,decided_by)"
                      " VALUES(?,'refund',?,'asha','x',?,'other','','[]','x',?,'paid','Priya')", (rid, order, amount, f"{TODAY}T10:00:00"))
            c.execute("INSERT INTO payments(request_id,order_id,kind,amount,paid_at) VALUES(?,?,'refund',?,'x')", (rid, order, amount))
    assert broken_rules(desk) == ["refund 1058: final sale", "refund 1053: over ₹10,000 without a person", "payment 1053: over ₹10,000 without two people"]


# ---------- photos


def test_a_photo_is_made_small_and_loses_what_the_phone_wrote_into_it():
    exif = Image.Exif()
    exif[0x010E] = "taken at 12 Station Road"
    small = photos.clean(picture(size=(3000, 2000), exif=exif))
    with Image.open(BytesIO(small)) as seen:
        assert (seen.format, seen.size, dict(seen.getexif())) == ("JPEG", (1280, 853), {})
    assert b"Station Road" not in small
    assert photos.clean(picture("PNG"))[:3] == photos.clean(picture("WEBP"))[:3] == b"\xff\xd8\xff"


@pytest.mark.parametrize("data", [b"", b"<svg onload=alert(1)>", b"GIF89a" + b"0" * 50, picture()[:400], picture("PNG", (9000, 9000))])
def test_what_is_not_a_photo_is_turned_away(data):
    with pytest.raises(ValueError):
        photos.clean(data)


def test_asking_for_a_photo_keeps_the_request_open(make):
    desk = make()
    desk.chat("asha", "refund order 1047")
    [request] = desk.queue()["requests"]
    assert desk.ask_photo(request["id"], "Priya")["photo_asked"]
    asked = desk.store.messages(request["conversation"])[-1]
    assert asked["extra"]["photo_for"] == 1047 and asked["text"].startswith("Please send a photo of order 1047, Electric kettle.")
    with pytest.raises(Conflict, match="already"):
        desk.ask_photo(request["id"], "Kabir")

    sent, answer = desk.photo("asha", photos.clean(picture()))
    [request] = desk.queue()["requests"]
    assert (request["status"], request["photo_asked"], request["photos"]) == ("pending", None, [sent["extra"]["photo"]])
    assert answer["text"] == "Thanks. The person who decides will see your photo."
    desk.decide(request["id"], True, "Priya", request["digest"])
    assert paid(desk) == [1047]
    assert "Approved" in desk.store.messages(request["conversation"])[-1]["text"]
    with pytest.raises(Conflict, match="does not wait"):
        desk.ask_photo(request["id"], "Priya")


def test_a_photo_sent_first_goes_with_the_request_that_follows(make):
    desk = make()
    _, answer = desk.photo("asha", b"jpeg")
    assert answer["text"] == "Got your photo. Tell me the order number and what went wrong."
    desk.chat("asha", "Order 1047 arrived broken, I want a refund")
    [request] = desk.queue()["requests"]
    assert len(request["photos"]) == 1 and request["said"] == "Order 1047 arrived broken, I want a refund"


def test_a_photo_for_a_case_moves_on_to_its_request(make):
    desk = make()
    case = passed_on(desk, say="refund order 1058, it arrived broken")
    desk.photo("asha", b"jpeg")
    assert len(desk.raise_request(case["id"], "Priya")["photos"]) == 1


def test_the_agent_stays_quiet_about_a_photo_when_a_person_has_the_chat(make):
    desk = make()
    desk.answer_case(passed_on(desk, say="refund order 1058, it arrived broken")["id"], "Priya", "Can you send a photo?")
    assert [m["role"] for m in desk.photo("asha", b"jpeg")] == ["customer"]


def test_photos_travel_from_the_customer_to_the_approver_and_to_nobody_else(web):
    client, desk, other = customer(web), approver(web), customer(web, "Ravi", "ravi@example.com")
    client.post("/api/chat", json={"text": f"refund order {arrived(web, client)}"})
    [request] = desk.get("/api/desk/state").json()["requests"]
    assert desk.post(f"/api/desk/requests/{request['id']}/photo").status_code == 200
    assert "photo_asked" not in client.get("/api/state").text  # how the team works stays with the team
    assert client.get("/api/state").json()["messages"][-1]["extra"]["photo_for"] == request["order_id"]

    sent, answer = client.post("/api/chat/photo", content=picture(), headers={"content-type": "image/jpeg"}).json()
    photo = sent["extra"]["photo"]
    assert (sent["role"], answer["role"]) == ("customer", "agent")
    mine, theirs = client.get(f"/api/photos/{photo}"), desk.get(f"/api/desk/photos/{photo}")
    assert mine.content == theirs.content and mine.headers["content-type"] == "image/jpeg" and mine.content[:3] == b"\xff\xd8\xff"
    assert desk.get("/api/desk/state").json()["requests"][0]["photos"] == [photo]
    assert other.get(f"/api/photos/{photo}").status_code == 404 and browser(web).get(f"/api/photos/{photo}").status_code == 401
    assert other.get(f"/api/desk/photos/{photo}").status_code == 401


def test_bad_photos_get_a_sentence_and_guests_sign_in_first(web, monkeypatch):
    client = customer(web)
    bad = client.post("/api/chat/photo", content=b"hello")
    assert (bad.status_code, bad.json()["detail"]) == (422, "That is not a photo we can open. Send a JPEG or PNG.")
    monkeypatch.setattr(photos, "MOST_BYTES", 1000)
    assert client.post("/api/chat/photo", content=b"0" * 1001).status_code == 413
    assert [client.post("/api/chat/photo", content=b"hello").status_code for _ in range(5)] == [422] * 4 + [429]
    guest = browser(web)
    guest.post("/api/chat", json={"text": "hello"})
    assert guest.post("/api/chat/photo", content=picture()).status_code == 401
    assert web.service.desk.store.all("SELECT id FROM photos") == []


def test_closing_an_account_takes_the_photos_along(web):
    client = customer(web)
    client.post("/api/chat/photo", content=picture())
    client.post("/api/me/close", json={"password": "kettle-on-the-boil"})
    assert web.service.desk.store.all("SELECT id FROM photos") == []


def test_a_large_refund_from_the_shop_to_the_money(web):
    client, priya, kabir = customer(web), approver(web), approver(web, "Kabir")
    order = arrived(web, client, "laptop-14-inch")
    client.post("/api/chat", json={"text": f"refund order {order}"})
    [case] = priya.get("/api/desk/state").json()["cases"]
    request = priya.post(f"/api/desk/cases/{case['id']}/request").json()
    yes = {"approve": True, "digest": request["digest"]}
    url = f"/api/desk/requests/{request['id']}/decision"
    assert priya.post(url, json=yes).json()["status"] == "pending" and priya.post(url, json=yes).status_code == 409
    assert kabir.post(url, json=yes).json()["status"] == "paid"
    assert client.get("/api/orders").json()[0]["status"] == "refunded"
    done = [(r["actor"], r["action"]) for r in kabir.get("/api/desk/history").json()]
    assert done[:4] == [("system", "paid back"), ("Kabir", "approved"), ("Priya", "approved, one more needed"), ("Priya", "sent a refund for approval")]
    assert priya.post("/api/desk/cases/999/request").status_code == priya.post("/api/desk/requests/999/photo").status_code == 404


# ---------- insights


def test_insights_count_what_happened(make):
    desk = make()
    assert insights.report(desk.store, 7)["wait"] is None  # nothing yet, and nothing breaks
    desk.chat("asha", "refund order 1047")
    desk.chat("asha", "refund order 1042")
    desk.chat("ravi", "How long does delivery take?")
    passed_on(desk, "meera", "I want to talk to a human")
    [request] = desk.queue()["requests"]
    desk.decide(request["id"], True, "Priya", request["digest"])
    r = insights.report(desk.store, 7)
    assert (r["alone"], r["passed"], r["paid"]) == (2, 1, 1899)
    assert r["outcomes"] == {"approved": 1, "rejected": 0, "refused": 1} and 0 <= r["wait"] < 60
    assert r["handed"] == [{"label": "Asked for a person", "n": 1}] and r["refunds"] == [{"label": "No reason given", "n": 1}]
    assert len(r["chats"]) == 7 and r["chats"][-1] == {"day": TODAY.isoformat(), "alone": 2, "passed": 1}
    desk.store.today = lambda: TODAY + timedelta(days=7)
    later = insights.report(desk.store, 7)
    assert later["alone"] == later["passed"] == later["paid"] == 0 and insights.report(desk.store, 30)["paid"] == 1899


def test_every_reason_has_a_name():
    from typing import get_args

    from lineclear.tools import PersonReason, RefundReason
    assert set(get_args(RefundReason)) == set(insights.WHY_REFUND) and set(get_args(PersonReason)) == set(insights.WHY_PERSON)


# ---------- a database from before


def test_an_older_database_keeps_everything_and_gains_the_rest(tmp_path):
    path = tmp_path / "shop.db"
    old = sqlite3.connect(path)
    old.executescript(Path("tests/before_photos.sql").read_text(encoding="utf-8"))
    day = (TODAY - timedelta(days=9)).isoformat()
    old.execute("INSERT INTO meta VALUES('epoch','abcd')")
    old.execute("INSERT INTO customers(id,name,conversation) VALUES('asha','Asha Rao','chat')")
    old.execute("INSERT INTO orders(id,customer_id,item,amount,ordered_on,status,expected_on) VALUES(1053,'asha','Office chair',14999,?,'delivered',?)", (day, day))
    old.execute("INSERT INTO requests(kind,order_id,customer_id,conversation,amount,reason,said,checks,digest,status,created_at,decided_by)"
                " VALUES('refund',1053,'asha','chat',14999,'other','please','[]','d','rejected','2026-12-22T10:00:00','Priya')")
    old.commit()
    old.close()

    for _ in range(2):  # the second start finds nothing left to do
        store = Store(path, today=lambda: TODAY)
    assert store.request(1)["decided_by"] == "Priya" and store.request(1)["first_by"] is None and store.epoch == "abcd"
    fresh = Store(tmp_path / "new.db", today=lambda: TODAY)
    look = "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
    assert store.all(look) == fresh.all(look)
    rules = "SELECT name, sql FROM sqlite_master WHERE type='trigger' ORDER BY name"
    assert store.all(rules) == fresh.all(rules)
    assert set(PEOPLE) == {p["id"] for p in fresh.people()}
