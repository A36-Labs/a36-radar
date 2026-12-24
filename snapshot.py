"""Offline Radar full snapshots. No state writes, delivery calls or network I/O."""
import hashlib
import json
import logging
import re
from pathlib import Path
from urllib.parse import unquote

from editorial import (CATEGORY_RULES, MAX_AGE, SELECTION_MAX_AGE, SELECTION_MIN_SCORE, STAGE,
                       TRACKING, approved, content_digest, editorial_score, freshness, valid_clearance_record)
from storage import EXPORT_FIELDS, qualified_since, unique
from transport import checked_url
import reviewed_copy

PROTOCOL = 1
MAX_STORIES = 1200
MAX_RECORDS = 256
MAX_BYTES = 512 * 1024
MAX_RECORD_BYTES = 8192
MAX_SYNC_AGE = 45 * 60
FIELDS = set(EXPORT_FIELDS) | {
    "version", "approved", "stale", "expires_at", "publication_eligible",
    "independently_verified", "correction",
}
UPDATES = {None, "correction", "corrected", "update", "updated", "developing", "extends", "extension"}
VERIFICATION = {"single-source", "multiple reports, independence unknown"}
PACKAGE = re.compile(r"(?<!\S)@[a-z][a-z0-9-]{0,31}/[a-z][a-z0-9-]{0,63}(?=[.,!?]?(?:\s|$))")
TRACKING_KEYS = TRACKING | {"utm_source", "utm_medium", "utm_campaign", "utm_term",
                            "utm_content", "utm_id", "gclid", "fbclid"}


def require(condition):
    if not condition:
        raise ValueError("Invalid or incomplete news snapshot")


def integer(value, low=1, high=2**53 - 1):
    require(type(value) is int and low <= value <= high)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def text(value, maximum, *, empty=False, packages=False):
    require(isinstance(value, str) and len(value) <= maximum and (empty or value.strip()))
    require(all(c.isprintable() for c in value))
    require("@" not in (PACKAGE.sub("", value) if packages else value))
    # Always inspect the original text for secrets, including package-like values.
    require(not re.search(r"https?://|(?:bot)?\d{6,}:[\w-]{25,}|"
                          r"\bbearer\s+\S+|\b(?:api[_-]?key|token|chat_id|message_thread_id|password)\s*[:=]", value, re.I))


def checked_path(value):
    """Reject unsafe structures before considering any policy exclusion."""
    require(isinstance(value, str))
    parts = checked_url(value)
    path = unquote(parts.path, errors="strict")
    require(all(c.isprintable() for c in path))
    require(not re.search(r"[\\?#%]|(?:^|/)\.{1,2}(?:/|$)|\b(?:token|auth|key)=",
                          path, re.I))
    return parts, path


def shareable_path(path):
    return bool(path.strip("/")) and not re.search(r"[@\s]", path)


def public_url(value):
    parts, path = checked_path(value)
    require("?" not in value and "#" not in value and shareable_path(path))
    return parts.hostname, path.rstrip("/")


def load_registry(path=Path("sources.json")):
    """Read the full local file, rejecting duplicate JSON keys."""
    sources = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    registry_policy(sources)
    return sources


def registry_policy(sources):
    """Use the full registry, including disabled feeds, for every evaluation."""
    require(isinstance(sources, (tuple, list)) and 1 <= len(sources) <= 128)
    feeds, names, publishers, copy_terms, headline_publishers = set(), set(), {}, {}, {}
    for source in sources:
        require(isinstance(source, dict))
        name, url = source.get("name"), source.get("url")
        text(name, 100)
        require(isinstance(url, str) and name not in names)
        parts = checked_url(url)
        host = parts.hostname
        domain = source.get("domain", host.removeprefix("www."))
        require(isinstance(domain, str) and "." in domain and
                (host == domain or host.endswith("." + domain)))
        require(source.get("trust") in ("primary", "journalism")
                and source.get("hint") in CATEGORY_RULES)
        integer(source.get("priority"), 1, 10)
        integer(source.get("minutes"), 5, 60)
        require(type(source.get("enabled", True)) is bool
                and type(source.get("verified")) is bool
                and type(source.get("publication_approved")) is bool)
        require(not source["publication_approved"] or source["verified"])
        if source.get("enabled", True):
            headline_publishers[name] = domain
        if source.get("enabled", True) and source["publication_approved"]:
            publishers[name] = domain
            copy_terms[name] = reviewed_copy.policy_for(source)
        clearances = source.get("article_clearances", {})
        require(isinstance(clearances, dict))
        for key, record in clearances.items():
            require(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key)
                    and valid_clearance_record(record, source, key))
            checked_path(record["canonical_url"])
        names.add(name)
        feed = (host, unquote(parts.path, errors="strict").rstrip("/"))
        require(feed not in feeds)
        feeds.add(feed)
    return publishers, feeds, copy_terms, headline_publishers


def publisher_allows(host, path, policy, publisher, *, headline=False):
    publishers, feeds, _, headline_publishers = policy
    if headline:
        publishers = headline_publishers
    domains = publishers.values() if publisher is None else [publishers.get(publisher)]
    return (host, path) not in feeds and any(
        domain and (host == domain or host.endswith("." + domain)) for domain in domains)


def permitted_link(url, policy, publisher=None, *, headline=False):
    host, path = public_url(url)
    return publisher_allows(host, path, policy, publisher, headline=headline)


def project_link(value, policy, publisher=None, *, headline=False):
    """None means policy exclusion. Invalid input must still abort the build."""
    parts, path = checked_path(value)
    if not shareable_path(path) or parts.fragment:
        return None
    if not publisher_allows(parts.hostname, path.rstrip("/"), policy, publisher, headline=headline):
        return None
    if parts.query:
        for pair in parts.query.split("&"):
            key, sep, tracking_value = pair.partition("=")
            if (not sep or key.lower() not in TRACKING_KEYS
                    or not re.fullmatch(r"[A-Za-z0-9._~-]*", tracking_value)):
                return None
    return parts._replace(query="", fragment="").geturl()


def validate_content(row, generated, policy):
    require(isinstance(row, dict) and set(row) == FIELDS)
    integer(row["version"], 2, 3)
    require(isinstance(row["id"], str) and re.fullmatch("[0-9a-f]{64}", row["id"]))
    for field in ("published", "discovered", "expires_at"):
        integer(row[field])
    integer(row["importance"], 0, 100)
    require(row["discovered"] <= generated)
    require(row["approved"] is True and row["publication_eligible"] is True
            and row["stale"] is False and row["independently_verified"] is False)
    require(row["category"] in CATEGORY_RULES and row["verification"] in VERIFICATION
            and row["update"] in UPDATES
            and row["correction"] is (row["update"] in ("correction", "corrected")))
    summary = row["summary"]
    if row["version"] == 3:
        require(row["expires_at"] == row["published"] + SELECTION_MAX_AGE
                and freshness(row["published"], generated, SELECTION_MAX_AGE) is not None
                and row["importance"] >= SELECTION_MIN_SCORE
                and row["related"] == []
                and all(row[field] is None for field in ("company", "amount", "currency", "stage", "investors")))
        text(row["headline"], 220, packages=True)
        text(summary, 300, packages=True)
        require(reviewed_copy.ARTICLE_MARKER not in summary)
    elif isinstance(summary, str) and reviewed_copy.ARTICLE_MARKER in summary:
        fresh = freshness(row["published"], generated)
        require(len(summary) <= 320 and reviewed_copy.plain(row["headline"], 220)
                and reviewed_copy.valid_attribution(summary, policy[2].get(row["source"]), row["source"])
                and fresh is not None and row["importance"] + fresh >= 34
                and row["published"] <= generated <= row["expires_at"] <= row["published"] + MAX_AGE
                and row["related"] == []
                and all(row[field] is None for field in ("company", "amount", "currency", "stage", "investors")))
    else:
        require(row["expires_at"] == row["published"] + MAX_AGE
                and editorial_score(row, generated) >= 34)
        text(row["headline"], 220, packages=True)
        text(summary, 320, empty=True, packages=True)
    text(row["source"], 100)
    if row["company"] is not None:
        text(row["company"], 220)
    if row["stage"] is not None:
        text(row["stage"], 32)
        require(re.fullmatch(STAGE, row["stage"], re.I))
    investors = row["investors"]
    if investors is not None:
        require(type(investors) is list and 1 <= len(investors) <= 8)
        for investor in investors:
            text(investor, 160)
        require(len(set(investors)) == len(investors))
    amount = row["amount"]
    if amount is None:
        require(row["currency"] is None)
    else:
        text(amount, 64)
        match = re.fullmatch(r"(US\$|USD|EUR|GBP|[$€£])\s?(?:\d{1,3}(?:,\d{3})+|\d+)"
                             r"(?:\.\d+)?(?:\s?(?:million|billion|thousand|[MBKmbk]))?", amount)
        require(match is not None)
        currency = {"US$": "USD", "€": "EUR", "£": "GBP", "$": None}.get(match[1], match[1])
        require(row["currency"] == currency)


def validate_row(row, generated, policy):
    validate_content(row, generated, policy)
    require(permitted_link(row["url"], policy, row["source"], headline=row["version"] == 3))
    links = row["related"]
    require(type(links) is list and len(links) <= 6 and links == sorted(links))
    require(all(permitted_link(link, policy) for link in links) and len(set(links)) == len(links))
    require(len(canonical(row)) <= MAX_RECORD_BYTES)


def validate_story(key, story, generated_at):
    require(isinstance(story, dict) and isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key)
            and key == story.get("id") and type(story.get("version")) is int and story["version"] == 1
            and set(EXPORT_FIELDS).issubset(story) and isinstance(story.get("feed"), str))
    checked_url(story["feed"])
    text(story["source"], 100)
    integer(story["discovered"], 1, generated_at)
    integer(story["published"], 1, generated_at + 300)
    integer(story["importance"], 0, 100)
    require(type(story["related"]) is list and len(story["related"]) <= 6)
    require(isinstance(story["category"], str) and story["category"] in CATEGORY_RULES
            and isinstance(story["verification"], str) and story["verification"] in VERIFICATION
            and (story["update"] is None or isinstance(story["update"], str)
                 and story["update"] in UPDATES | {"funding change"})
            and story.get("trust", "journalism") in ("primary", "journalism")
            and isinstance(story["headline"], str) and story["headline"].strip()
            and len(story["headline"]) <= 220 and story["headline"].isprintable()
            and isinstance(story["summary"], str) and len(story["summary"]) <= 320
            and (not story["summary"] or story["summary"].isprintable()))
    for field in ("company", "amount", "stage"):
        require(story[field] is None or isinstance(story[field], str) and bool(story[field].strip()))
    currency = story["currency"]
    require(currency is None or isinstance(currency, str)
            and currency in {"USD", "EUR", "GBP"} and story["amount"] is not None)
    investors = story["investors"]
    require(investors is None or isinstance(investors, list) and bool(investors)
            and all(isinstance(name, str) and name.strip() for name in investors))


def confirmed_copy(story, generated_at):
    post = story.get("public_post")
    if post is None:
        return None
    require(type(post) is dict and set(post) == {
        "headline", "summary", "source", "headline_link", "score", "digest"})
    require(type(post["headline_link"]) is bool)
    integer(post["score"], 0, 100)
    if post["digest"] != content_digest(story):
        return None
    if not any(story["delivery"].get(dest) == "sent" and receipt["sent_at"] <= generated_at
               for dest, receipt in story.get("receipts", {}).items()):
        return None
    return post


def headline_row(story, post, link, generated_at):
    if (link is None or story["source"] != post["source"] or post["score"] < SELECTION_MIN_SCORE
            or freshness(story["published"], generated_at, SELECTION_MAX_AGE) is None):
        return None
    try:
        text(post["headline"], 220, packages=True)
        text(post["summary"], 300, packages=True)
    except ValueError:
        return None
    if reviewed_copy.ARTICLE_MARKER in post["summary"]:
        return None
    row = {field: story[field] for field in EXPORT_FIELDS}
    row.update(headline=post["headline"], summary=post["summary"], url=link,
               version=3, approved=True, stale=False, expires_at=story["published"] + SELECTION_MAX_AGE,
               importance=post["score"], verification="single-source",
               publication_eligible=True, independently_verified=False,
               correction=story["update"] in ("correction", "corrected"),
               company=None, amount=None, currency=None, stage=None, investors=None, related=[])
    if row["update"] == "funding change":
        row["update"] = None
    return row


def build_snapshot(state, sources, *, generated_at, published_only=False):
    """Return complete canonical bytes or raise. Never return a partial page."""
    integer(generated_at)
    policy = registry_policy(sources)
    require(isinstance(state, dict) and state.get("version") == 2 and type(state.get("stories")) is dict)
    stories = state["stories"]
    require(len(stories) <= MAX_STORIES)
    enabled_feeds = {(source["name"], source["url"]) for source in sources if source.get("enabled", True)}
    records = []
    excluded_articles = excluded_links = 0
    ids = list(stories)
    for offset in range(0, len(ids), 200):
        chunk = {key: stories[key] for key in ids[offset:offset + 200]}
        links = {}
        posts = {}
        for key, story in list(chunk.items()):
            validate_story(key, story, generated_at)
            if published_only:
                post = confirmed_copy(story, generated_at)
                if post is None or post["headline_link"]:
                    del chunk[key]
                    if post is None or (story["source"], story["feed"]) not in enabled_feeds:
                        continue
                    link = project_link(story["url"], policy, story["source"], headline=True)
                    row = headline_row(story, post, link, generated_at)
                    if row is not None:
                        require(len(records) < MAX_RECORDS)
                        validate_row(row, generated_at, policy)
                        records.append(row)
                    elif link is None:
                        excluded_articles += 1
                    continue
                posts[key] = post
            # The v2 discovery export strips queries before returning its rows.
            # Decide representability from Radar's original normalized links.
            links[key] = (project_link(story["url"], policy, story["source"]),
                          [project_link(url, policy) for url in story["related"]])
        chunk = {k: v for k, v in chunk.items() if approved(v, sources, now=generated_at)}
        remaining = set(chunk)
        for row in qualified_since({"stories": chunk}, 0, sources=sources, now=generated_at, limit=200):
            require(row["id"] in remaining)
            remaining.remove(row["id"])
            if row["publication_eligible"]:
                primary, related = links[row["id"]]
                if published_only and any(row[k] != posts[row["id"]][k]
                                          for k in ("headline", "summary", "source")):
                    continue
                if primary is None:
                    validate_content(row, generated_at, policy)
                    excluded_articles += 1
                    continue
                require(len(records) < MAX_RECORDS)
                require(row["url"] == primary)
                excluded_links += related.count(None)
                row["related"] = sorted({url for url in related if url is not None and url in row["related"]})
                if published_only:
                    row.update(related=[], company=None, amount=None, currency=None, stage=None, investors=None)
                validate_row(row, generated_at, policy)
                records.append(row)
        require(not remaining)
    records.sort(key=lambda r: r["id"])
    body = dict(protocol=PROTOCOL, generated_at=generated_at, complete=True,
                count=len(records), records=records)
    wire = canonical(dict(body, sha256=digest(body)))
    require(len(wire) <= MAX_BYTES)
    if excluded_articles or excluded_links:
        logging.getLogger(__name__).warning(
            "Public URL exclusions: articles=%d related_links=%d", excluded_articles, excluded_links)
    return wire


def decode_snapshot(wire, sources, *, now):
    """Validate before any mutation. Integrity does not establish sender identity."""
    integer(now)
    policy = registry_policy(sources)
    require(type(wire) is bytes and 0 < len(wire) <= MAX_BYTES)
    try:
        body = json.loads(wire.decode("utf-8"), object_pairs_hook=unique)
        require(isinstance(body, dict) and set(body) == {
            "protocol", "generated_at", "complete", "count", "records", "sha256"})
        require(body["complete"] is True)
        integer(body["protocol"], PROTOCOL, PROTOCOL)
        integer(body["generated_at"], max(1, now - MAX_SYNC_AGE + 1), now)
        integer(body["count"], 0, MAX_RECORDS)
        require(type(body["records"]) is list and len(body["records"]) == body["count"])
        last = ""
        for row in body["records"]:
            validate_row(row, body["generated_at"], policy)
            require(row["id"] > last)
            last = row["id"]
        require(canonical(body) == wire)
        checksum = body.pop("sha256")
        require(checksum == digest(body))
        body["sha256"] = checksum
        return body
    except (TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Malformed snapshot") from exc
