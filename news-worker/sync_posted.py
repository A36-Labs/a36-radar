"""Publish one confirmed-post snapshot. This entry point runs only when opted in."""
import json
import os
import re
import time

from signing import PATH, sign_request
from snapshot import build_snapshot, load_registry
from storage import load_state
from transport import checked_url, request


def synchronize():
    if os.getenv("NEWS_INGEST_ENABLED") != "true":
        return
    host = os.environ["NEWS_INGEST_HOST"]
    url = "https://" + host + PATH
    parts = checked_url(url)
    if parts.netloc != host or parts.path != PATH or parts.query or parts.fragment:
        raise ValueError
    key = os.environ["NEWS_INGEST_SIGNING_KEY"]
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError
    generated_at = int(time.time())
    body = build_snapshot(load_state(), load_registry(), generated_at=generated_at, published_only=True)
    signed = sign_request(body, key=bytes.fromhex(key), audience=os.environ["NEWS_INGEST_AUDIENCE"],
                          key_id=os.environ["NEWS_INGEST_KEY_ID"])
    status, _, reply = request(url, headers=signed["headers"], raw_json=body, limit=1024)
    if status != 200 or json.loads(reply) not in ({"result": "committed"}, {"result": "replay"}):
        raise ValueError


if __name__ == "__main__":
    try:
        synchronize()
    except Exception:
        raise SystemExit("News snapshot synchronization failed. Check ingest configuration and availability.") from None
