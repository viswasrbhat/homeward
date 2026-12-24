"""The web app as a whole: two sites, what a browser may load, live updates, and starting it."""

import asyncio
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from conftest import HERE, PASSWORD, approver, browser, customer

from lineclear import shop
from lineclear.events import Bus, Shift

STATIC = Path(shop.__file__).parent / "static"
SHOP, DESK = "http://localhost:8000", "http://localhost:8001"


# ---------- two sites


@pytest.fixture
def both(web):
    web.service.sites = {8000: "shop", 8001: "desk"}
    return web


def test_neither_site_answers_for_the_other(both):
    at_shop, at_desk = browser(both, SHOP, follow_redirects=False), browser(both, DESK, follow_redirects=False)
    for path in ("/", "/cart", "/sign-in", "/c/kitchen", "/p/electric-kettle", "/api/shop", "/api/me"):
        assert at_shop.get(path).status_code == 200, path
    for path in ("/cart", "/sign-in", "/c/kitchen", "/api/shop", "/api/me", "/api/state"):
        assert at_desk.get(path).status_code == 404, path
    for path in ("/desk", "/desk/sign-in", "/demo", "/results", "/api/desk/state", "/api/desk/door", "/api/demo/people"):
        assert at_shop.get(path).status_code == 404, path
    assert at_shop.post("/api/desk/code", json={"code": both.service.codes.of["Priya"]}).status_code == 404
    assert at_desk.get("/").headers["location"] == "/desk" and at_desk.get("/desk/sign-in").status_code == 200
    assert at_shop.get("/healthz").json() == at_desk.get("/healthz").json()


@pytest.mark.parametrize(("seen_as", "other"), [
    ({}, "http://localhost:8001/desk"),
    ({"x-forwarded-host": "abc-8000.example.com"}, "http://abc-8001.example.com/desk"),  # how VS Code names a forwarded port
])
def test_the_sites_link_to_each_other_from_any_address(both, seen_as, other):
    assert browser(both, SHOP).get("/api/shop", headers=seen_as).json()["approvers"] == other


def test_on_one_address_the_links_stay_there(web):
    assert browser(web).get("/api/shop").json()["approvers"] == "/desk"
    assert browser(web).get("/api/desk/door").json()["shop"] == "/"


def test_google_shows_only_where_google_knows_the_address(start):
    web = start(GOOGLE_CLIENT_ID="our-shop", GOOGLE_HOSTS="shop.example.com")
    offered = lambda host: browser(web, f"http://{host}").get("/api/shop").json()["google"]  # noqa: E731
    assert offered("localhost:8000") == offered("localhost:8001") == offered("shop.example.com") == "our-shop"
    # A button there would only lead to Google's "Access blocked" page.
    assert offered("localhost:8012") == offered("127.0.0.1:8000") == offered("192.168.1.20:8000") == ""


# ---------- what a browser may do


def test_other_sites_cannot_post(web):
    desk = approver(web)
    assert desk.post("/api/demo/reset", headers={"origin": "https://evil.example"}).status_code == 403
    assert desk.post("/api/demo/reset", headers={"origin": HERE}).status_code == 204
    forwarded = {"origin": "https://abc-8000.example.com", "x-forwarded-host": "abc-8000.example.com"}
    assert desk.post("/api/demo/reset", headers=forwarded).status_code == 204


def test_a_phone_on_the_same_wifi_can_chat_but_not_approve(web):
    phone = browser(web, "http://192.168.1.20:8000")
    assert phone.post("/api/chat", json={"text": "hello"}, headers={"origin": "http://192.168.1.20:8000"}).status_code == 200
    assert phone.get("/api/desk/state").status_code == 401


def test_pages_are_locked_down(web):
    client = approver(web)
    for path in ("/", "/checkout", "/desk", "/desk/chats", "/demo", "/desk/sign-in", "/results", "/static/app.css", "/api/results"):
        reply = client.get(path)
        assert reply.status_code == 200, path
        policy = reply.headers["content-security-policy"]
        assert "script-src 'self';" in policy and "frame-ancestors 'none'" in policy and "google.com" not in policy
        assert reply.headers["cache-control"] == ("no-store" if path.startswith("/api") else "no-cache")
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


def test_google_opens_only_its_own_door(start):
    policy = browser(start(GOOGLE_CLIENT_ID="our-shop")).get("/sign-in").headers["content-security-policy"]
    assert "script-src 'self' https://accounts.google.com/gsi/client;" in policy and "unsafe" not in policy


def test_every_file_a_page_asks_for_is_there(web):
    client = approver(web)
    pages = {"/": "", "/desk": "", "/desk/sign-in": "", "/demo": "", "/results": "", "/nothing": ""}
    wanted = {link for page in pages for link in re.findall(r'(?:src|href)="(/static/[^"#?]+)', client.get(page, headers={"accept": "text/html"}).text)}
    for script in STATIC.rglob("*.js"):
        for name in re.findall(r'(?:from|import) "(\.[^"]+)"', script.read_text(encoding="utf-8")):
            wanted.add("/static/" + (script.parent / name).resolve().relative_to(STATIC.resolve()).as_posix())
    assert len(wanted) > 20 and [w for w in wanted if client.get(w).status_code != 200] == []


def test_a_wrong_address_gets_a_page_and_a_wrong_call_gets_json(web):
    client = browser(web)
    for path in ("/nothing", "/c/nothing", "/p/nothing"):
        page = client.get(path, headers={"accept": "text/html"})
        assert page.status_code == 404 and "No train to this page" in page.text, path
    assert client.get("/api/nothing", headers={"accept": "text/html"}).json() == {"detail": "Not Found"}


def test_health_says_when_it_is_ready(web):
    client = browser(web)
    assert (client.get("/healthz").status_code, client.get("/healthz").json()) == (200, {"status": "ok", "id": web.service.id})
    web.service.desk = None
    assert client.get("/healthz").status_code == client.get("/api/state").status_code == client.get("/api/me").status_code == 503
    assert client.get("/").status_code == client.get("/api/shop").status_code == 200  # people can look around already


def test_a_customer_and_an_approver_can_share_a_browser(web):
    both = approver(web)
    both.post("/api/sign-up", json={"name": "Nisha", "email": "nisha@example.com", "password": PASSWORD})
    assert both.get("/api/me").json()["name"] == "Nisha" and both.get("/api/desk/state").json()["name"] == "Priya"
    assert set(both.get("/api/state").json()) == set(customer(web, "Ravi", "ravi@example.com").get("/api/state").json())  # it adds nothing here


# ---------- live updates


def test_events_only_reach_their_audience():
    async def run():
        bus = Bus()
        bus.attach(asyncio.get_running_loop())
        asha, desk = bus.listen({"everyone", "asha"}), bus.listen({"everyone", "desk"})
        first = [asyncio.ensure_future(anext(x)) for x in (asha, desk)]
        await asyncio.sleep(0)
        await asyncio.to_thread(bus.publish, "ravi", "message", {"secret": 1})
        await asyncio.to_thread(bus.publish, {"asha", "desk"}, "refused", {"n": 1})
        assert await asyncio.gather(*first) == [("refused", {"n": 1})] * 2
        await asyncio.to_thread(bus.publish, "desk", "request", {"n": 2})
        assert await anext(desk) == ("request", {"n": 2})
        await asha.aclose()
        await desk.aclose()
        assert not bus._listeners

    asyncio.run(run())


def test_a_line_closes_with_the_session(web, monkeypatch):
    signed_in = ["Priya"]
    monkeypatch.setattr(web, "_signed_in", lambda request: signed_in and signed_in[0])

    async def run():
        web.service.bus.attach(asyncio.get_running_loop())
        line = web.desk_events("Priya", None)
        assert (await anext(line)).event == "hello"
        waiting = asyncio.ensure_future(anext(line, "closed"))
        await asyncio.sleep(0)
        signed_in.clear()
        web.service.bus.publish("desk", "request", {"n": 1})
        assert await waiting == "closed"

    asyncio.run(run())


def test_two_tabs_of_one_person_count_once():
    shift = Shift()
    shift.look("a", "Priya", "r1")
    shift.look("b", "Priya", "chat:asha")
    shift.look("c", "Kabir")
    assert shift.people() == [{"name": "Priya", "at": ["chat:asha", "r1"]}, {"name": "Kabir", "at": []}]
    shift.leave("a")
    shift.leave("b")
    assert [p["name"] for p in shift.people()] == ["Kabir"] and not shift.has("a", "Priya")


# ---------- starting it


@pytest.fixture
def launch(web, monkeypatch):
    """Run `python -m lineclear` with someone already on the ports. Returns what it opened or started."""
    import lineclear.__main__ as launcher

    def run(*args, laptop=None, network=None):
        did = []
        monkeypatch.setattr(sys, "argv", ["lineclear", *args])
        monkeypatch.setattr(launcher, "_address", lambda: "192.168.1.5")
        monkeypatch.setattr(launcher, "_at", lambda host, port: laptop if host == "127.0.0.1" else network)
        monkeypatch.setattr(launcher.webbrowser, "open", did.append)
        monkeypatch.setattr(launcher, "Timer", lambda *a: threading.Thread())
        monkeypatch.setattr(launcher, "_serve", lambda app, host, ports: did.append((host, ports)))
        launcher.main()
        return did

    return run


def test_a_second_start_only_opens_the_first(web, launch, capsys):
    ours = web.service.id
    assert launch() == [("127.0.0.1", [8000, 8001])] and web.service.sites == {8000: "shop", 8001: "desk"}
    assert launch("--lan", "--port", "9000") == [("0.0.0.0", [9000, 9001])]
    assert launch(laptop=ours) == ["http://localhost:8000"] and "already runs" in capsys.readouterr().out
    assert launch("--lan", laptop=ours, network=ours) == ["http://localhost:8000"]
    assert launch("--no-browser", laptop=ours) == []


def test_a_start_that_cannot_work_says_why(web, launch):
    with pytest.raises(SystemExit, match="only for this computer. Stop it"):
        launch("--lan", laptop=web.service.id)
    for other in ("", "another-copy"):
        with pytest.raises(SystemExit, match=r"Port 8000 is in use(.|\n)*add --port 8010"):
            launch(laptop=other)


def test_it_can_tell_itself_from_other_programs():
    from lineclear.__main__ import _at

    class Other(BaseHTTPRequestHandler):
        says = b""

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(self.says)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Other)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for says, expected in ((b'{"id": "abc"}', "abc"), (b'{"status": "ok"}', ""), (b"<html>", ""), (b"[]", "")):
            Other.says = says
            assert _at("127.0.0.1", port) == expected
    finally:
        server.shutdown()
        server.server_close()
    assert _at("127.0.0.1", port) is None
