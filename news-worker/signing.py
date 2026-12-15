"""Explicit offline request signing. Never load secrets or open a connection."""
import hashlib
import hmac
import re
import secrets
import time

PATH = "/v1/news/snapshot"
VERSION = "A36-NEWS-HMAC-v1"
OPERATION = "snapshot-ingest"


def signing_input(body, audience, key_id, timestamp, nonce):
    if (type(body) is not bytes or not 0 < len(body) <= 524288
            or not re.fullmatch(r"[a-z0-9-]{1,64}", audience)
            or not re.fullmatch(r"[a-z0-9-]{1,32}", key_id)
            or type(timestamp) is not int or not 0 < timestamp < 10**12
            or not re.fullmatch(r"[a-f0-9]{32}", nonce)):
        raise ValueError("Invalid signing parameters")
    fields = (VERSION, OPERATION, "POST", PATH, audience, key_id, str(timestamp),
              nonce, hashlib.sha256(body).hexdigest())
    return b"".join(len(field).to_bytes(4, "big") + field.encode("ascii") for field in fields)


def sign_request(body, *, key, audience, key_id, timestamp=None, nonce=None):
    """Provide 32 random key bytes. Timestamp and nonce overrides are for tests."""
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("Expected 32 key bytes")
    timestamp = int(time.time()) if timestamp is None else timestamp
    nonce = secrets.token_hex(16) if nonce is None else nonce
    message = signing_input(body, audience, key_id, timestamp, nonce)
    headers = {
        "Content-Type": "application/json",
        "X-News-Audience": audience,
        "X-News-Key": key_id,
        "X-News-Timestamp": str(timestamp),
        "X-News-Nonce": nonce,
        "X-News-Signature": hmac.digest(key, message, "sha256").hex(),
    }
    return {"method": "POST", "path": PATH, "headers": headers, "body": body}
