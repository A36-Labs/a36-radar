"""Produce local contract vectors without reading settings or making requests."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[2])]
from editorial import MAX_AGE, SELECTION_MAX_AGE, content_digest, editorial_score, evaluate
from publication import prepare_message
from signing import sign_request
from snapshot import MAX_BYTES, MAX_RECORDS, PROTOCOL, build_snapshot, canonical, decode_snapshot, digest

NOW = 1800000000
SOURCE = dict(name="Public Journal", url="https://journal.example/rss", verified=True,
              publication_approved=True, priority=8, minutes=15, trust="journalism",
              hint="Startups & Funding")
KEY = bytes(range(32))  # Public deterministic test input only.
RELATED_PREFIX = "https://journal.example/public/"


def reviewed_row(i):
    """Construct a fictitious, already reviewed wire row for contract tests."""
    return dict(
        id=digest([SOURCE["name"], i]), version=2,
        headline="Acme raises US$150 million in Series A", summary="The round was led by Alpha Ventures.",
        category=SOURCE["hint"], source=SOURCE["name"], url=f"https://journal.example/post/{i}",
        published=NOW, discovered=NOW, expires_at=NOW + MAX_AGE, importance=80,
        company="Acme", amount="US$150 million", currency="USD", stage="Series A",
        investors=["Alpha Ventures"], related=[], update=None, verification="single-source",
        approved=True, stale=False, publication_eligible=True, independently_verified=False, correction=False,
    )


def contract_wire(rows):
    records = sorted(rows, key=lambda row: row["id"])
    body = dict(protocol=PROTOCOL, complete=True, generated_at=NOW, count=len(records), records=records)
    return canonical(dict(body, sha256=digest(body)))


def vector(body):
    request = sign_request(body, key=KEY, audience="offline-test", key_id="test-a",
                           timestamp=NOW, nonce="01"*16)
    request["body"] = body.decode()
    request["row_hashes"] = [digest(r) for r in json.loads(body)["records"]]
    return request


def maximum():
    rows = [dict(reviewed_row(i), related=[RELATED_PREFIX]) for i in range(MAX_RECORDS)]
    remaining = MAX_BYTES - len(contract_wire(rows))
    for row in rows:
        padding = min(remaining, 1500 - len(RELATED_PREFIX))
        row["related"][0] += "a" * padding
        remaining -= padding
        if remaining == 0:
            break
    body = contract_wire(rows)
    assert len(body) == MAX_BYTES == 524288
    assert decode_snapshot(body, [SOURCE], now=NOW)["count"] == MAX_RECORDS
    return body.decode()


def real_clearance():
    source = dict(name="Federal Reserve", url="https://www.federalreserve.gov/feeds/press_all.xml",
                  verified=True, publication_approved=True, priority=8, minutes=30,
                  trust="primary", hint="Markets, IPOs & M&A")
    url = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm"
    private_summary = "Protected synthetic feed description."
    story = evaluate("Federal Reserve announces interest rates cut", private_summary, url, NOW, source, NOW)
    state = dict(version=2, stories={story["id"]: story})
    empty = build_snapshot(dict(version=2, stories={}), [source], generated_at=NOW)
    assert build_snapshot(state, [source], generated_at=NOW) == empty
    source["article_clearances"] = {
        story["id"]: dict(digest=content_digest(story), rights="board-original-public-domain",
                          canonical_url=url, reviewed=True, reviewed_at=NOW, expires_at=NOW + 3600,
                          lower_percent=475, upper_percent=500, change_bp=-50)
    }
    body = build_snapshot(state, [source], generated_at=NOW)
    row, = decode_snapshot(body, [source], now=NOW)["records"]
    assert row["id"] == story["id"] and row["related"] == []
    assert "50 basis points" in row["summary"] and private_summary not in body.decode()
    return dict(vector(body), source=source)


def confirmed_headline():
    source = dict(SOURCE, verified=False, publication_approved=False)
    published = NOW - 23 * 3600
    story = evaluate("Acme launches open source developer tools", "The tools support local software development.",
                     "https://journal.example/toolkit", published, source, NOW)
    story["importance"] = 24
    score = editorial_score(story, NOW, window=SELECTION_MAX_AGE)
    assert score == 25
    message = prepare_message(story, [source], NOW, headline_since=NOW - 86400)
    story.update(delivery={"channel": "sent"}, receipts={"channel": {"message_id": 1, "sent_at": NOW}},
                 public_post=dict(message.public_copy, score=score, digest=message.digest, headline_link=True))
    body = build_snapshot({"version": 2, "stories": {story["id"]: story}}, [source],
                          generated_at=NOW, published_only=True)
    assert decode_snapshot(body, [source], now=NOW)["count"] == 1
    return dict(vector(body), source=source)


if __name__ == "__main__":
    unicode_row = dict(reviewed_row(1), headline="🚀"*220,
                       summary='中文 café e\u0301 "quoted" \\ @acme/sdk <news>',
                       related=["https://journal.example/Ｚ", "https://journal.example/𐀀"],
                       amount=None, currency=None, company=None, stage=None, investors=None)
    sample = contract_wire([reviewed_row(0), unicode_row])
    assert decode_snapshot(sample, [SOURCE], now=NOW)["count"] == 2
    empty = build_snapshot(dict(version=2, stories={}), [SOURCE], generated_at=NOW)
    assert decode_snapshot(empty, [SOURCE], now=NOW)["count"] == 0
    print(json.dumps(dict(now=NOW, source=SOURCE, empty=vector(empty), sample=vector(sample),
                          maximum=maximum(), clearance=real_clearance(), headline=confirmed_headline(),
                          key=KEY.hex()), ensure_ascii=False))
