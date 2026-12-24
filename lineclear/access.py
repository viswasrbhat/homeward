"""Who is signed in, and how often they may try.

Customers and approvers hold separate signed sessions, and both run out.
"""

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer

LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # nothing that can be mistaken for something else


class Sessions:
    hours = {"customer": 7 * 24, "approver": 12}  # a week, and one shift

    def __init__(self, secret: str, key_of: Callable[[str, str], str] = lambda role, name: ""):
        # A salt per role, so a customer's cookie can never be replayed as an approver's.
        self._sign = {role: URLSafeTimedSerializer(secret, salt=role) for role in self.hours}
        self._key_of = key_of  # changes with the password, which ends every session that carries the old one
        self.ended: set[str] = set()

    def who(self, request: Request, role: str) -> str:
        """The name in the session. Empty if there is none, it was forged, it has run out or it was ended."""
        name, session, key = self._read(request, role)
        return name if name and session not in self.ended and key == self._key_of(role, name) else ""

    def _read(self, request: Request, role: str) -> tuple[str, str, str]:
        try:
            name, session, key = self._sign[role].loads(request.cookies.get(role, ""), max_age=self.hours[role] * 3600)
            return name, session, key
        except (BadSignature, ValueError):
            return "", "", ""

    def start(self, request: Request, response: Response, role: str, name: str) -> None:
        session = [name, secrets.token_hex(8), self._key_of(role, name)]
        response.set_cookie(role, self._sign[role].dumps(session), max_age=self.hours[role] * 3600,
                            httponly=True, samesite="lax", secure=request.url.scheme == "https")

    def end(self, request: Request, response: Response, role: str) -> str:
        """Ends it here on the server, so a copy of the cookie is worth nothing. Returns which one it was."""
        session = self._read(request, role)[1]
        self.ended.add(session)
        response.delete_cookie(role)
        return session


class Codes:
    """Every approver has their own code, so the record shows who really approved."""

    def __init__(self, secret: str, names: tuple[str, ...]):
        self.of = {name: self._make(secret, name) for name in names}

    @staticmethod
    def _make(secret: str, name: str) -> str:
        digest = hmac.new(secret.encode(), f"code:{name}".encode(), hashlib.sha256).digest()
        letters = "".join(LETTERS[b % len(LETTERS)] for b in digest[:8])
        return f"{letters[:4]}-{letters[4:]}"

    def owner(self, typed: str) -> str:
        """Whose code this is. Small letters, spaces and a missing dash are fine."""
        typed = re.sub(r"[^A-Z0-9]", "", typed.upper())
        return next((name for name, code in self.of.items() if hmac.compare_digest(typed, code.replace("-", ""))), "")


class Resets:
    """Six digits sent by email, to set a new password. Good for 15 minutes and five tries."""

    minutes, tries = 15, 5

    def __init__(self) -> None:
        self._sent: dict[str, tuple[str, float, int]] = {}
        self._lock = threading.Lock()

    def make(self, email: str) -> str:
        code = f"{secrets.randbelow(10**6):06}"
        with self._lock:
            now = time.monotonic()
            self._sent = {e: s for e, s in self._sent.items() if s[1] > now}
            self._sent[email.lower()] = (code, now + self.minutes * 60, self.tries)
        return code

    def ok(self, email: str, typed: str) -> bool:
        with self._lock:
            code, until, left = self._sent.pop(email.lower(), ("", 0, 0))
            if not left or time.monotonic() > until:
                return False
            if hmac.compare_digest(code, re.sub(r"[^0-9]", "", typed)):
                return True
            self._sent[email.lower()] = (code, until, left - 1)
            return False


class Limit:
    """At most this many goes a minute, for each key."""

    def __init__(self, most: int):
        self.most = most
        self._goes: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def ok(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._goes) > 5000:  # forget everyone who has been quiet
                self._goes = defaultdict(deque, {k: g for k, g in self._goes.items() if g and now - g[-1] < 60})
            goes = self._goes[key]
            while goes and now - goes[0] >= 60:
                goes.popleft()
            if len(goes) >= self.most:
                return False
            goes.append(now)
            return True
