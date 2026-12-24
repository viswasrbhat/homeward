"""The web app: two sites from one program.

The shop       for customers. Browse, buy, follow a parcel, and ask for help from the icon at the side
The approvers  /desk behind a sign-in, and /demo with both sides next to each other. DEMO=off removes that

`python -m lineclear` gives each site its own port, and neither answers for the other.
Served any other way, both share one address.
"""

import asyncio
import csv
import hashlib
import io
import json
import logging
import secrets
import threading
from collections.abc import AsyncIterable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import accounts, catalogue, config, handover, insights, mail, photos, shop
from .access import Codes, Limit, Resets, Sessions
from .agent import ModelPlanner, load_model
from .catalogue import ITEMS
from .db import Conflict, Store
from .desk import Desk, public
from .events import Bus, Shift
from .search import Search, load_policy

log = logging.getLogger("lineclear")
STATIC = Path(__file__).parent / "static"
RESULTS = config.ROOT / "evals" / "results"
VERSION = "3"  # raise it when an older copy that still runs must not be mistaken for this one


class Service:
    """Everything the endpoints share. The desk appears once search is ready."""

    def __init__(self) -> None:
        self.settings = config.load()
        self.settings.data.mkdir(parents=True, exist_ok=True)
        self.bus, self.shift = Bus(), Shift()
        self.desk: Desk | None = None
        self.search: Search | None = None
        self.problem = ""
        self.sites: dict[int, str] = {}  # port -> "shop" or "desk". Empty means one address for both
        secret = self._secret()
        self.sessions = Sessions(secret, lambda role, who: self.desk.store.key_of(role, who) if self.desk else "")
        self.codes = Codes(secret, self.settings.approvers)
        self.resets = Resets()
        self.id = hashlib.sha256(f"id:{VERSION}:{secret}".encode()).hexdigest()[:12]  # how a second start knows this one
        self.sign_ins, self.messages, self.buys, self.mails = Limit(10), Limit(20), Limit(20), Limit(3)  # for one person
        self.pictures = Limit(6)
        self.doors, self.new_people, self.searches = Limit(60), Limit(60), Limit(300)  # for one address, which a whole campus can share
        self.closing = threading.Event()

    def _secret(self) -> str:
        path = self.settings.data / "secret.txt"
        if not path.exists():
            path.write_text(secrets.token_urlsafe(32), encoding="utf-8")
        return path.read_text(encoding="utf-8")

    def open(self) -> None:
        try:
            s = self.settings
            search = self.search = Search(s.qdrant_url, s.qdrant_key, None if s.qdrant_url else s.data / "qdrant").build()
            store = Store(s.data / "shop-2.db", pace=30 if s.demo else 0)
            planner, writers = None, []
            if s.lyzr_key and s.lyzr_agent:
                writers.append(handover.LyzrWriter(s.lyzr_key, s.lyzr_agent))
            if s.has_model:
                model = load_model(s.model, s.thinking)
                planner = ModelPlanner(model, [load_model(name, s.thinking) for name in s.fallbacks])
                writers.append(handover.ModelWriter(model))
            desk = Desk(store, search, s.data / "threads.db", planner, writers, self.bus.publish)
            desk.approvals.recover()
            self.sessions.ended |= store.ended()
            self.desk = desk
            self.bus.publish("everyone", "ready", {})
        except Exception as error:
            log.exception("could not start: %s", error)
            self.problem = "It could not start. The terminal says why."
            return
        while not self.closing.wait(1):  # from here on this thread is the courier
            try:
                desk.deliver()
            except Exception as error:
                log.exception("a parcel is stuck: %s", error)


service = Service()


@asynccontextmanager
async def lifespan(_: FastAPI):
    service.bus.attach(asyncio.get_running_loop())
    threading.Thread(target=service.open, name="courier", daemon=True).start()
    yield
    service.closing.set()
    if service.desk:
        service.desk.close()
        service.search.close()


app = FastAPI(title="Homeward", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ---------- the whole site

GOOGLE = "https://accounts.google.com/gsi/"


def _security_headers(google: bool) -> dict[str, str]:
    """Nothing may load from anywhere else, except Google's sign-in button where that is set up."""
    script, frame, connect, style = (f"{GOOGLE}client", f"{GOOGLE}", f"{GOOGLE}", f"{GOOGLE}style") if google else [""] * 4
    policy = (
        f"default-src 'self'; img-src 'self' data:; connect-src 'self' {connect}; script-src 'self' {script}; "
        f"style-src 'self' {style} https://fonts.googleapis.com; font-src https://fonts.gstatic.com; frame-src 'self' {frame}; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    return {
        "Content-Security-Policy": policy.replace(" ;", ";").replace("  ", " "),
        "X-Content-Type-Options": "nosniff",
        # Google's button checks which site it is on, and opens a window that has to talk back to the page.
        "Referrer-Policy": "no-referrer-when-downgrade" if google else "no-referrer",
        "Cross-Origin-Opener-Policy": "same-origin-allow-popups" if google else "same-origin",
    }


HEADERS = _security_headers(bool(service.settings.google_client))
STAFF = ("/desk", "/demo", "/results", "/api/desk", "/api/demo", "/api/results")
SHARED = ("/static/", "/healthz")


def _host(request: Request) -> str:
    """The address the visitor sees. A forwarder, such as the one in VS Code, passes it on in a header of its own."""
    return request.headers.get("x-forwarded-host") or request.headers.get("host", "")


@app.middleware("http")
async def harden(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1] not in (request.headers.get("host"), _host(request)):
            return Response("wrong origin", 403)
    path = request.url.path
    site = service.sites.get((request.scope.get("server") or ("", 0))[1])
    if site == "desk" and path == "/":
        response = RedirectResponse("/desk", 303)
    else:
        if site and not path.startswith(SHARED) and path.startswith(STAFF) != (site == "desk"):
            request.scope["path"] = "/not-on-this-site"  # each site answers as if the other did not exist
        response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers[name] = value
    response.headers.setdefault("Cache-Control", "no-store" if path.startswith("/api") else "no-cache")
    return response


@app.exception_handler(404)
async def not_here(request: Request, error: HTTPException) -> Response:
    if request.scope["path"].startswith(("/api", "/static")) or "text/html" not in request.headers.get("accept", ""):
        return await http_exception_handler(request, error)
    return FileResponse(STATIC / "missing.html", 404)


@app.exception_handler(Conflict)
def too_late(_: Request, error: Conflict) -> Response:
    return JSONResponse({"detail": str(error)}, 409)  # someone else was first


FIX = {
    "email": "Enter an email address like name@example.com.", "password": "Use a password of at least 8 characters.",
    "name": "Enter a name.", "phone": "Enter a 10-digit mobile number.", "pin": "Enter a 6-digit PIN code.",
    "line": "Enter the house number and street.", "city": "Enter the city.", "state": "Choose a state.",
    "stars": "Choose from 1 to 5 stars.", "text": "Write between 1 and 1,000 characters.", "qty": f"You can buy up to {shop.MOST_OF_ONE} of one item.",
}


@app.exception_handler(RequestValidationError)
def not_valid(_: Request, error: RequestValidationError) -> Response:
    """One sentence a person can act on, and which field it is about."""
    field = next((str(part) for e in error.errors() for part in reversed(e["loc"]) if part in FIX), "")
    return JSONResponse({"detail": FIX.get(field, "Something in that form is not right. Check it and try again."), "field": field}, 422)


@app.get("/healthz")
def health(response: Response) -> dict:
    response.status_code = 200 if service.desk else 503
    return {"status": "ok" if service.desk else service.problem or "starting", "id": service.id}


# ---------- who is asking


def _desk() -> Desk:
    if service.desk is None:
        raise HTTPException(503, service.problem or "Starting")
    return service.desk


DeskDep = Annotated[Desk, Depends(_desk)]


def _visitor(request: Request) -> dict | None:
    """The customer, or the guest who has a chat and no account. None for someone who has done neither."""
    cid = service.sessions.who(request, "customer")
    return service.desk.store.customer(cid) if cid and service.desk else None


def _signed_in_customer(request: Request) -> str:
    who = _visitor(request)
    return who["id"] if who and who["kind"] != "guest" else ""


def _customer(request: Request, desk: DeskDep) -> str:
    return _signed_in_customer(request) or _please_sign_in()


def _signed_in(request: Request) -> str:
    """The approver's name. Taking someone off the list ends their session too."""
    name = service.sessions.who(request, "approver")
    return name if name in service.codes.of else ""


def _approver(request: Request) -> str:
    return _signed_in(request) or _please_sign_in()


def _please_sign_in():
    raise HTTPException(401, "Sign in first.")


Customer = Annotated[str, Depends(_customer)]
Approver = Annotated[str, Depends(_approver)]


def _address(request: Request) -> str:
    return request.client.host if request.client else ""


def _slow_down(limit: Limit, *keys: str) -> None:
    if not all([limit.ok(key) for key in keys]):
        raise HTTPException(429, "Too many tries. Wait a minute.")


def _may_try(request: Request, account: str = "") -> None:
    """Slows down whoever guesses passwords or codes, for one account much sooner than for everyone at one address."""
    _slow_down(service.doors, _address(request))
    if account:
        _slow_down(service.sign_ins, account)


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s.]{2,}$")]
Password = Annotated[str, StringConstraints(min_length=8, max_length=200)]


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class GoogleToken(BaseModel):
    credential: str = Field(max_length=5000)
    join: bool = False  # only the sign-up page may make an account


def _check_login(role: str, body: Login, request: Request) -> dict:
    """The customer or approver with this email and password."""
    email = body.email.strip()
    _may_try(request, f"{role}:{email.lower()}")
    person = _desk().store.by_login(role, "email", email)
    if not accounts.matches(body.password, person and person["password"]):
        raise HTTPException(403, "That email and password do not match.")
    return person


def _ask_google(body: GoogleToken, request: Request) -> dict:
    if not service.settings.google_client:
        raise HTTPException(404, "Google sign-in is not set up here.")
    _may_try(request)
    try:
        return accounts.from_google(body.credential, service.settings.google_client)
    except ValueError as error:
        log.warning("google sign-in refused: %s", error)
        raise HTTPException(403, "Google could not confirm who you are. Try again.") from error


# ---------- the shop's pages. One file, and the browser draws the page that fits the address


def _shop_page() -> Response:
    return FileResponse(STATIC / "shop.html")


for _path in ("/", "/search", "/cart", "/checkout", "/orders", "/orders/{order_id}", "/orders/{order_id}/invoice", "/thanks/{purchase_id}",
              "/account", "/account/login", "/account/addresses", "/sign-in", "/sign-up", "/forgot-password"):
    app.get(_path)(_shop_page)


@app.get("/c/{category}")
def category_page(category: str) -> Response:
    return _shop_page() if category in {row[0] for row in catalogue.CATEGORIES} else _missing()


@app.get("/p/{product}")
def item_page(product: str) -> Response:
    return _shop_page() if product in ITEMS else _missing()


# ---------- items


@app.get("/api/shop")
def shop_window(request: Request) -> dict:
    s = service.settings
    left = service.desk.store.left() if service.desk else {item.id: item.stock for item in ITEMS.values()}
    return {
        **catalogue.for_shop(), "left": left, "demo": s.demo, "google": _google_client(request), "mail": bool(s.mail_user and s.mail_password),
        "approvers": _link(request, "desk", "/desk") if s.demo else "",
        "delivery": {"free_above": shop.FREE_ABOVE, "standard": shop.STANDARD, "express": shop.EXPRESS, "most": shop.MOST_OF_ONE,
                     "dates": {speed: shop.arrives(_today(), speed).isoformat() for speed in shop.WORKING_DAYS}},
    }


def _link(request: Request, site: str, path: str) -> str:
    """The address of a page on the other site, which has its own port when `python -m lineclear` runs both."""
    port = next((port for port, name in service.sites.items() if name == site), None)
    if not port:
        return path
    host, here = _host(request).partition(":")[0], request.scope["server"][1]
    if f"-{here}." in host:  # a forwarded address has the port in its name: abc-8000.example.com
        return f"{request.url.scheme}://{host.replace(f'-{here}.', f'-{port}.')}{path}"
    return f"{request.url.scheme}://{host}:{port}{path}"


def _google_client(request: Request) -> str:
    """Google's button only works on an address that is set up with Google, port included. Anywhere else, people use their email."""
    return service.settings.google_client if _host(request) in service.settings.google_hosts else ""


def _today():
    return service.desk.store.today() if service.desk else shop.date.today()


@app.get("/api/search")
def find_items(q: Annotated[str, Query(max_length=100)], request: Request, desk: DeskDep) -> dict:
    _slow_down(service.searches, _address(request))
    items, meant = desk.search.products(q)
    return {"items": items, "meant": meant}


def _item(product: str) -> str:
    return product if product in ITEMS else _missing()


Product = Annotated[str, Depends(_item)]


@app.get("/api/items/{product}")
def item_details(product: Product, request: Request, desk: DeskDep) -> dict:
    me = _signed_in_customer(request)
    reviews = [{"name": r["name"].split()[0], "stars": r["stars"], "text": r["text"], "at": r["at"], "mine": r["customer_id"] == me}
               for r in desk.store.reviews(product)]
    return {"left": desk.store.left()[product], "reviews": reviews, "with": catalogue.goes_with(product), "similar": desk.search.similar(product)}


class Review(BaseModel):
    stars: int = Field(ge=1, le=5)
    text: Text


@app.post("/api/items/{product}/review", status_code=204)
def write_review(product: Product, body: Review, cid: Customer, desk: DeskDep) -> None:
    desk.store.review(cid, product, body.stars, body.text)


# ---------- a customer's account


class NewAccount(BaseModel):
    name: Name
    email: Email
    password: Password


class Address(BaseModel):
    name: Name
    phone: Annotated[str, StringConstraints(pattern=r"^[6-9]\d{9}$")]
    pin: Annotated[str, StringConstraints(pattern=r"^[1-9]\d{5}$")]
    line: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    area: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    city: Name
    state: Name


class Details(BaseModel):
    """What may change about an account. A new email or password needs the current password first."""

    name: Name | None = None
    email: Email | None = None
    password: Password | None = None
    current: str = Field("", max_length=200)


def _me(cid: str) -> dict:
    person = _desk().store.customer(cid)
    return {"name": person["name"], "email": person["email"], "google": bool(person["google"]), "password": bool(person["password"]),
            "addresses": json.loads(person["addresses"])}


def _welcome(request: Request, response: Response, cid: str) -> dict:
    before = _visitor(request)
    if before and before["kind"] == "guest":
        service.desk.bring_chat(before["id"], cid)
    service.sessions.start(request, response, "customer", cid)
    return _me(cid)


@app.get("/api/me")
def who_am_i(request: Request) -> dict | None:
    if service.desk is None:
        raise HTTPException(503, service.problem or "Starting")
    cid = _signed_in_customer(request)
    return _me(cid) if cid else None


@app.post("/api/sign-up")
def sign_up(body: NewAccount, request: Request, response: Response, desk: DeskDep) -> dict:
    _slow_down(service.new_people, _address(request))
    return _welcome(request, response, desk.store.join(body.name, body.email, accounts.scramble(body.password)))


@app.post("/api/sign-in")
def sign_in(body: Login, request: Request, response: Response) -> dict:
    return _welcome(request, response, _check_login("customer", body, request)["id"])


@app.post("/api/google")
def google_sign_in(body: GoogleToken, request: Request, response: Response, desk: DeskDep) -> dict:
    """Opens the account that belongs to a Google account. Makes a new one only for someone who came to sign up."""
    who = _ask_google(body, request)
    known = desk.store.by_login("customer", "google", who["google"])
    if known:
        return _welcome(request, response, known["id"])
    known = desk.store.by_login("customer", "email", who["email"])
    if known:
        # Google has checked this email and we never did, so a password someone else may have set goes.
        desk.store.change("customer", known["id"], google=who["google"], password=None)
        return _welcome(request, response, known["id"])
    if not body.join:
        raise HTTPException(404, "There is no Homeward account for that Google account yet. Sign up first.")
    return _welcome(request, response, desk.store.join(who["name"][:60], who["email"], google=who["google"]))


@app.post("/api/sign-out", status_code=204)
def sign_out(request: Request, response: Response) -> None:
    _end_session(request, response, "customer")


def _end_session(request: Request, response: Response, role: str) -> None:
    session = service.sessions.end(request, response, role)
    if session and service.desk:
        service.desk.store.end_session(session)


@app.patch("/api/me")
def change_details(body: Details, request: Request, response: Response, cid: Customer, desk: DeskDep) -> dict:
    person = desk.store.customer(cid)
    if (body.email or body.password) and person["password"]:
        _may_try(request, f"customer:{person['email'].lower()}")
        if not accounts.matches(body.current, person["password"]):
            raise HTTPException(403, "That is not your current password.")
    if body.email and person["google"] and body.email.lower() != person["email"].lower():
        raise HTTPException(409, "This account signs in with Google, so the email stays the same.")
    new = {"name": body.name, "email": body.email, "password": body.password and accounts.scramble(body.password)}
    if changes := {field: value for field, value in new.items() if value}:
        desk.store.change("customer", cid, **changes)
    return _welcome(request, response, cid)


@app.put("/api/me/addresses")
def save_addresses(body: Annotated[list[Address], Field(max_length=6)], cid: Customer, desk: DeskDep) -> dict:
    desk.store.change("customer", cid, addresses=json.dumps([a.model_dump() for a in body], ensure_ascii=False))
    return _me(cid)


class Goodbye(BaseModel):
    password: str = Field("", max_length=200)


@app.post("/api/me/close", status_code=204)
def close_account(body: Goodbye, request: Request, response: Response, cid: Customer, desk: DeskDep) -> None:
    person = desk.store.customer(cid)
    if person["password"]:
        _may_try(request, f"customer:{person['email'].lower()}")
        if not accounts.matches(body.password, person["password"]):
            raise HTTPException(403, "That is not your password.")
    desk.close_account(cid)
    _end_session(request, response, "customer")


class Forgot(BaseModel):
    email: Email


class NewPassword(Forgot):
    code: str = Field(max_length=20)
    password: Password


@app.post("/api/forgot-password", status_code=204)
def forgot_password(body: Forgot, request: Request, desk: DeskDep) -> None:
    """Answers the same whether or not the account exists."""
    s = service.settings
    if not (s.mail_user and s.mail_password):
        raise HTTPException(404, "This shop cannot send email yet.")
    _may_try(request)
    _slow_down(service.mails, body.email.lower())
    if desk.store.by_login("customer", "email", body.email):
        text = f"Your code is {service.resets.make(body.email)}. It works for {Resets.minutes} minutes.\n\nIf you did not ask for it, you can ignore this email."
        threading.Thread(target=_post, args=(body.email, "Your code for a new Homeward password", text), daemon=True).start()


def _post(to: str, subject: str, text: str) -> None:
    try:
        mail.send(service.settings.mail_user, service.settings.mail_password, to, subject, text)
    except OSError as error:  # smtplib's errors are all of this kind
        log.warning("an email could not be sent: %s", error)


@app.post("/api/new-password")
def new_password(body: NewPassword, request: Request, response: Response, desk: DeskDep) -> dict:
    _may_try(request, f"customer:{body.email.lower()}")
    person = desk.store.by_login("customer", "email", body.email)
    if not service.resets.ok(body.email, body.code) or not person:
        raise HTTPException(403, "That code is wrong or too old. Ask for a new one.")
    desk.store.change("customer", person["id"], password=accounts.scramble(body.password))
    return _welcome(request, response, person["id"])


# ---------- buying


class Line(BaseModel):
    product: str
    size: str = ""
    qty: int = Field(ge=1, le=shop.MOST_OF_ONE)


class Checkout(BaseModel):
    token: str = Field(min_length=8, max_length=64)
    lines: list[Line] = Field(min_length=1, max_length=shop.MOST_LINES)
    speed: shop.Speed
    paid_by: shop.Payment
    address: Address
    total: int


@app.post("/api/checkout")
def check_out(body: Checkout, cid: Customer, desk: DeskDep) -> dict:
    _slow_down(service.buys, cid)
    for line in body.lines:
        item = ITEMS.get(line.product)
        if not item:
            raise HTTPException(409, "One of the items is no longer sold. Take it out of your cart.")
        if bool(item.sizes) != bool(line.size) or (line.size and line.size not in item.sizes):
            raise HTTPException(409, f"Choose a size for {item.name}.")
    purchase = desk.store.buy(cid, body.token, [line.model_dump() for line in body.lines], body.speed, body.paid_by,
                              body.address.model_dump(), body.total)
    bought = [o for o in desk.store.orders_of(cid) if o["purchase_id"] == purchase["id"]]
    return {"id": purchase["id"], "orders": desk.store.as_seen(bought)}


@app.get("/api/orders")
def my_orders(cid: Customer, desk: DeskDep) -> list[dict]:
    return desk.store.as_seen(desk.store.orders_of(cid))


@app.post("/api/orders/{order_id}/hurry")
def hurry(order_id: int, cid: Customer, desk: DeskDep) -> dict:
    """Send a parcel to its next stop now, to show a delivery without waiting for it. Only in the demo."""
    order = desk.store.order(order_id)
    if not service.settings.demo or not order or order["customer_id"] != cid:
        _missing()
    desk.move(order_id)
    return desk.store.as_seen([desk.store.order(order_id)])[0]


# ---------- help. Everything here is the customer's own, with the inner workings left out
# Someone who is not signed in can ask too. They get general answers, and never anything about an order


class Say(BaseModel):
    text: Text


def _their_view(desk: Desk, cid: str) -> dict:
    person = desk.store.customer(cid)
    return {"ready": True, "customer": {"id": cid, "name": person["name"], "guest": person["kind"] == "guest"}, "orders": desk.store.as_seen(desk.store.orders_of(cid)),
            "messages": desk.store.messages(person["conversation"]), "requests": desk.requests_of(cid)}


async def _stream(audiences: set[str], still_allowed: Callable[[], object], view: Callable = lambda _, data: data) -> AsyncIterable[ServerSentEvent]:
    yield ServerSentEvent(data={}, event="hello")
    async for item in service.bus.listen(audiences):
        if not still_allowed():  # an open tab must not outlive its session
            return
        if item is None:
            yield ServerSentEvent(comment="still here")
        elif (data := view(*item)) is not None:
            yield ServerSentEvent(data=data, event=item[0])


def _answer(desk: Desk, cid: str, text: str) -> dict:
    if not service.messages.ok(cid):
        raise HTTPException(429, "That's a lot of messages. Wait a minute.")
    return {k: v for k, v in desk.chat(cid, text).items() if k != "raw"}


def _asking(request: Request, desk: DeskDep) -> str:
    who = _visitor(request)
    return who["id"] if who else _please_sign_in()


Asking = Annotated[str, Depends(_asking)]


@app.get("/api/state")
def customer_state(request: Request, desk: DeskDep) -> dict:
    who = _visitor(request)
    if not who:  # nobody we know, and nothing said yet
        return {"ready": True, "customer": None, "orders": [], "messages": [], "requests": []}
    view = _their_view(desk, who["id"])
    return view | {"messages": [public("message", m) for m in view["messages"]]}


@app.get("/api/events", response_class=EventSourceResponse)
async def customer_events(cid: Asking, request: Request) -> AsyncIterable[ServerSentEvent]:
    async for event in _stream({"everyone", cid}, lambda: service.sessions.who(request, "customer"), public):
        yield event


@app.post("/api/chat")
def customer_chat(body: Say, request: Request, response: Response, desk: DeskDep) -> dict:
    who = _visitor(request)
    if who:
        cid = who["id"]
    else:  # a guest's first question starts their chat
        _slow_down(service.new_people, _address(request))
        cid = desk.store.add_guest()
        service.sessions.start(request, response, "customer", cid)
    return public("message", _answer(desk, cid, body.text))


async def _photo(request: Request) -> bytes:
    """The photo in a request, made safe to keep. The page sends the bytes and nothing else."""
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > photos.MOST_BYTES:
            raise HTTPException(413, "That photo is too large. Send one under 8 MB.")
    try:
        return await run_in_threadpool(photos.clean, bytes(data))
    except ValueError as error:
        raise HTTPException(422, "That is not a photo we can open. Send a JPEG or PNG.") from error


def _may_send_photo(cid: str) -> None:
    if not service.pictures.ok(cid):
        raise HTTPException(429, "That's a lot of photos. Wait a minute.")


def _picture(photo: dict | None) -> Response:
    if not photo:
        _missing()
    return Response(photo["jpeg"], media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.post("/api/chat/photo")
async def customer_photo(request: Request, cid: Customer, desk: DeskDep) -> list[dict]:
    """Only for someone who is signed in, because a photo is always about an order."""
    _may_send_photo(cid)
    return [public("message", m) for m in await run_in_threadpool(desk.photo, cid, await _photo(request))]


@app.get("/api/photos/{photo_id}")
def my_photo(photo_id: str, cid: Customer, desk: DeskDep) -> Response:
    photo = desk.store.photo(photo_id)
    return _picture(photo if photo and photo["customer_id"] == cid else None)


@app.post("/api/chat/new", status_code=204)
def customer_new_chat(cid: Asking, desk: DeskDep) -> None:
    desk.store.new_conversation(cid)


# ---------- the approvers' pages


def _staff_page(request: Request, page: str, code: str) -> Response:
    here = request.url.path
    if code:  # a link with a staff code in it
        response = RedirectResponse(here, 303)
        try:
            _use_code(request, response, code)
        except HTTPException:
            return RedirectResponse(f"/desk/sign-in?next={here}&wrong=1", 303)
        return response
    if not _signed_in(request):
        return RedirectResponse(f"/desk/sign-in?next={here}", 303)
    return FileResponse(STATIC / page)


def _use_code(request: Request, response: Response, code: str) -> str:
    _may_try(request)
    name = service.codes.owner(code)
    if service.desk:
        service.desk.store.note(name or "someone", "signed in" if name else "tried a wrong code")
    if not name:
        raise HTTPException(403, "That code is not right.")
    service.sessions.start(request, response, "approver", name)
    return name


def desk_page(request: Request, code: str = ""):
    return _staff_page(request, "desk.html", code)


for _path in ("/desk", "/desk/chats", "/desk/customers", "/desk/insights", "/desk/history"):
    app.get(_path)(desk_page)


@app.get("/desk/sign-in")
def desk_sign_in_page():
    return FileResponse(STATIC / "sign-in.html")


# ---------- how an approver signs in: once with their code, then with a login of their own


class Code(BaseModel):
    code: str = Field(max_length=40)


class StaffLogin(BaseModel):
    email: Email
    password: Password


def _staff_view(name: str) -> dict:
    person = service.desk.store.person("approver", name) if service.desk else None
    return {"name": name, "email": person["email"] if person else None, "google": bool(person and person["google"])}


@app.get("/api/desk/door")
def door(request: Request) -> dict:
    """What the sign-in page may offer."""
    return {"google": _google_client(request), "shop": _link(request, "shop", "/")}


@app.post("/api/desk/code")
def sign_in_with_code(body: Code, request: Request, response: Response) -> dict:
    return _staff_view(_use_code(request, response, body.code))


@app.post("/api/desk/sign-in")
def staff_sign_in(body: Login, request: Request, response: Response) -> dict:
    return _start_shift(request, response, _check_login("approver", body, request)["name"])


@app.post("/api/desk/google")
def staff_google(body: GoogleToken, request: Request, response: Response, desk: DeskDep) -> dict:
    """Opens the desk for a Google account an approver has connected. Connects it, if they are signed in already."""
    who, name = _ask_google(body, request), _signed_in(request)
    if name:
        desk.store.change("approver", name, google=who["google"], email=who["email"])
        return _start_shift(request, response, name)
    known = desk.store.by_login("approver", "google", who["google"])
    if not known:  # the page asks for their staff code next, and then connects the account
        raise HTTPException(404, f"{who['email']} is not connected to an approver yet.")
    return _start_shift(request, response, known["name"])


def _start_shift(request: Request, response: Response, name: str) -> dict:
    if name not in service.codes.of:
        raise HTTPException(403, "You are no longer on the list of approvers.")
    service.desk.store.note(name, "signed in")
    service.sessions.start(request, response, "approver", name)
    return _staff_view(name)


@app.post("/api/desk/sign-out", status_code=204)
def staff_sign_out(request: Request, response: Response) -> None:
    name = _signed_in(request)
    _end_session(request, response, "approver")
    if name and service.desk:
        service.desk.store.note(name, "signed out")
    service.bus.publish("desk", "left", {})  # makes every open page check its session again


# ---------- the approver. One lock on the whole section


class Decision(BaseModel):
    approve: bool
    digest: str
    note: str = Field("", max_length=200)


staff = APIRouter(prefix="/api/desk", dependencies=[Depends(_approver)])


@staff.post("/login")
def choose_login(body: StaffLogin, name: Approver, request: Request, response: Response, desk: DeskDep) -> dict:
    desk.store.change("approver", name, email=body.email, password=accounts.scramble(body.password))
    service.sessions.start(request, response, "approver", name)  # the new password has ended the old session
    return _staff_view(name)


@staff.get("/state")
def desk_state(name: Approver, request: Request) -> dict:
    s, desk = service.settings, service.desk
    if desk is None:
        return {"ready": False, "problem": service.problem}
    return {
        "ready": True, **_staff_view(name), "now": desk.store.now(), "demo": s.demo, "shop": _link(request, "shop", "/"),
        "model": s.model_label if desk.planner.name == "model" else "",
        "policy": {p["section"]: {"title": p["title"], "text": p["text"]} for p in load_policy()},
        **desk.queue(), "chats": desk.chats(), "shift": service.shift.people(),
    }


Tab = Annotated[str, StringConstraints(max_length=40)]


@staff.get("/events", response_class=EventSourceResponse)
async def desk_events(name: Approver, request: Request, tab: Tab = "") -> AsyncIterable[ServerSentEvent]:
    """Live updates. For as long as the line is open, the others see that this person is on shift."""
    if tab:
        _tell_shift(service.shift.look, tab, name)
    try:
        async for event in _stream({"everyone", "desk"}, lambda: _signed_in(request)):
            yield event
    finally:
        if tab:
            _tell_shift(service.shift.leave, tab)


def _tell_shift(change: Callable, *args) -> None:
    change(*args)
    service.bus.publish("desk", "shift", {"people": service.shift.people()})


class Looking(BaseModel):
    tab: Tab
    at: str = Field("", max_length=60)


@staff.post("/looking", status_code=204)
def looking(body: Looking, name: Approver) -> None:
    """What this person has open, so that two people do not work on the same thing."""
    if service.shift.has(body.tab, name):
        _tell_shift(service.shift.look, body.tab, name, body.at)


@staff.post("/requests/{request_id}/decision")
def decide(request_id: int, body: Decision, name: Approver, desk: DeskDep) -> dict:
    return desk.decide(request_id, body.approve, name, body.digest, body.note)


@staff.post("/requests/{request_id}/photo")
def ask_for_photo(request_id: int, name: Approver, desk: DeskDep) -> dict:
    _ = desk.store.request(request_id) or _missing()
    return desk.ask_photo(request_id, name)


@staff.get("/photos/{photo_id}")
def any_photo(photo_id: str, desk: DeskDep) -> Response:
    return _picture(desk.store.photo(photo_id))


@staff.post("/cases/{case_id}/request")
def send_for_approval(case_id: int, name: Approver, desk: DeskDep) -> dict:
    _ = desk.store.case(case_id) or _missing()
    return desk.raise_request(case_id, name)


@staff.post("/cases/{case_id}/reply")
def reply(case_id: int, body: Say, name: Approver, desk: DeskDep) -> dict:
    _ = desk.store.case(case_id) or _missing()
    return desk.answer_case(case_id, name, body.text)


@staff.post("/cases/{case_id}/close")
def close(case_id: int, name: Approver, desk: DeskDep) -> dict:
    _ = desk.store.case(case_id) or _missing()
    return desk.close_case(case_id, name)


def _anybody(cid: str, desk: DeskDep) -> str:
    return cid if desk.store.customer(cid) else _missing()


Anybody = Annotated[str, Depends(_anybody)]


@staff.get("/customers")
def find_customers(desk: DeskDep, q: Annotated[str, Query(max_length=100)] = "") -> list[dict]:
    return desk.store.find_customers(q)


@staff.get("/customers/{cid}")
def customer_details(cid: Anybody, desk: DeskDep) -> dict:
    return desk.about(cid)


@staff.post("/customers/{cid}/reply")
def write_to_customer(cid: Anybody, body: Say, name: Approver, desk: DeskDep) -> dict:
    return desk.reply(cid, name, body.text)


@staff.post("/customers/{cid}/hand-back", status_code=204)
def hand_back(cid: Anybody, name: Approver, desk: DeskDep) -> None:
    desk.hand_back(cid, name)


@staff.get("/insights")
def how_it_goes(desk: DeskDep, days: Annotated[int, Query(ge=1, le=90)] = 7) -> dict:
    return insights.report(desk.store, days)


@staff.get("/history")
def history(desk: DeskDep) -> list[dict]:
    return desk.store.history()


@staff.get("/history.csv")
def history_csv(desk: DeskDep) -> Response:
    text = io.StringIO()
    rows = csv.writer(text)
    rows.writerow(["When", "Who", "What", "Order", "Customer", "Amount", "Note"])
    for r in desk.store.history(limit=-1):
        rows.writerow(_cell(v) for v in (r["at"].replace("T", " "), r["actor"], r["action"], r["order_id"], r["customer"], r["amount"], r["detail"]))
    return Response("\ufeff" + text.getvalue(), media_type="text/csv; charset=utf-8",  # the mark makes Excel read ₹ and names right
                    headers={"Content-Disposition": 'attachment; filename="homeward-history.csv"'})


def _cell(value: object) -> object:
    """A spreadsheet runs text that starts like a formula, and people choose their own names."""
    return f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _missing():
    raise HTTPException(404, "It is not there any more.")


app.include_router(staff)


# ---------- the demo. The approver may look through any sample customer's eyes, and start again

demo = APIRouter(prefix="/api/demo", dependencies=[Depends(_approver)])


show = APIRouter()


@show.get("/demo")
def demo_page(request: Request, code: str = ""):
    return _staff_page(request, "demo.html", code)


@show.get("/results")
def results_page():
    return FileResponse(STATIC / "results.html")


@show.get("/api/results")
def results() -> dict:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"))}


def _anyone(cid: str, desk: DeskDep) -> str:
    """A sample customer or a guest. An account that someone signs in to stays private, also from the demo."""
    person = desk.store.customer(cid)
    return cid if person and person["kind"] != "customer" else _missing()


Anyone = Annotated[str, Depends(_anyone)]


@demo.get("/people")
def demo_people(desk: DeskDep) -> list[dict]:
    return [{"id": p["id"], "name": p["name"]} for p in desk.store.people()]


@demo.get("/as/{cid}/state")
def demo_state(cid: Anyone, desk: DeskDep) -> dict:
    return _their_view(desk, cid)


@demo.get("/as/{cid}/events", response_class=EventSourceResponse)
async def demo_events(cid: Anyone, request: Request) -> AsyncIterable[ServerSentEvent]:
    async for event in _stream({"everyone", "desk", cid}, lambda: _signed_in(request)):  # one line for both sides
        yield event


@demo.post("/as/{cid}/chat")
def demo_chat(cid: Anyone, body: Say, desk: DeskDep) -> dict:
    return _answer(desk, cid, body.text)


@demo.post("/as/{cid}/chat/photo")
async def demo_photo(cid: Anyone, request: Request, desk: DeskDep) -> list[dict]:
    _may_send_photo(cid)
    return await run_in_threadpool(desk.photo, cid, await _photo(request))


@demo.post("/as/{cid}/chat/new", status_code=204)
def demo_new_chat(cid: Anyone, desk: DeskDep) -> None:
    desk.store.new_conversation(cid)


@demo.post("/reset", status_code=204)
def reset(desk: DeskDep) -> None:
    desk.reset()
    service.bus.publish("everyone", "ready", {})


if service.settings.demo:
    app.include_router(show)
    app.include_router(demo)

app.mount("/static", StaticFiles(directory=STATIC), name="static")
