"""Produce synthetic vectors on stdout. No credentials or files are read."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[2])]
from signing import sign_request
from snapshot import build_snapshot, digest, MAX_BYTES
from editorial import evaluate

NOW = 1800000000
SOURCE = dict(name="Public Journal", url="https://journal.example/rss", verified=True,
              publication_approved=True, priority=8, minutes=15, trust="journalism",
              hint="Startups & Funding")
KEY = bytes(range(32))  # Public deterministic test input only.


def story(i):
    return evaluate("Acme raises US$150 million in Series A", "The round was led by Alpha Ventures.",
                    f"https://journal.example/post/{i}", NOW, SOURCE, NOW)


def wire(rows):
    state = {"version": 2, "stories": {r["id"]: r for r in rows}}
    return build_snapshot(state, [SOURCE], generated_at=NOW)


def vector(rows):
    body = wire(rows)
    request = sign_request(body, key=KEY, audience="offline-test", key_id="test-a",
                           timestamp=NOW, nonce="01"*16)
    request["body"] = body.decode()
    request["row_hashes"] = [digest(r) for r in json.loads(body)["records"]]
    return request


def maximum():
    rows = [story(i) for i in range(256)]
    # Pad one related path per story to reach exactly the transport ceiling.
    for row in rows:
        row["related"] = ["https://journal.example/public/"]
    remaining = MAX_BYTES - len(wire(rows))
    for row in rows:
        n = min(remaining, 1500 - len(row["related"][0]))
        row["related"][0] += "a" * n
        remaining -= n
    assert remaining == 0
    return wire(rows).decode()


unicode_row = dict(story(1), headline="🚀"*220,
                   summary='中文 café e\u0301 "quoted" \\ @acme/sdk <news>',
                   related=["https://journal.example/𐀀", "https://journal.example/Ｚ"],
                   amount=None, currency=None, company=None, stage=None, investors=None)
print(json.dumps(dict(now=NOW, source=SOURCE, empty=vector([]), sample=vector([story(0), unicode_row]),
                      maximum=maximum(), key=KEY.hex()), ensure_ascii=False))
