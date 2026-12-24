"""Signing in with an email and a password, or with Google."""

import hashlib
import hmac
import secrets

NOBODY = f"{'0' * 32}:{'0' * 128}"


def scramble(password: str) -> str:
    """What the database keeps instead of the password. It cannot be turned back."""
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_hash(password, salt)}"


def matches(password: str, stored: str | None) -> bool:
    """Takes just as long when nobody has that email, so the time it takes gives nothing away."""
    salt, _, known = (stored or NOBODY).partition(":")
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt)), known) and bool(stored)


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def from_google(token: str, client_id: str) -> dict:
    """Who Google says this is. Raises ValueError if the token is forged, too old or meant for another site."""
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import Request
    from google.oauth2 import id_token

    try:
        person = id_token.verify_oauth2_token(token, Request(), client_id, clock_skew_in_seconds=10)
    except GoogleAuthError as error:
        raise ValueError(str(error)) from error
    if not person.get("email_verified"):
        raise ValueError("Google has not checked this email address")
    return {"google": person["sub"], "email": person["email"], "name": person.get("name") or person["email"].split("@")[0]}
