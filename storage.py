"""Single-writer JSON store. All timestamps are UTC epoch seconds."""
import json
import math
import os
import re
import tempfile
import time
from collections import Counter
from copy import deepcopy
from pathlib import Path

from editorial import (CATEGORY_RULES, MAX_AGE, STAGE, approved_copy, editorial_score, freshness,
                       funding, relation, source_approved, stable_article_id, titles_are_similar)
from transport import checked_url

STATE = Path("seen_articles.json")
HOLD_STATUSES = {"reserved", "failed", "ambiguous"}
ARCHIVE_LIMIT = 500
ALIAS_LIMIT = 64
PUBLIC_LINK_LIMIT = 6
HOLD_RETENTION = 30 * 86400
STATUSES = {"pending", "reserved", "sent", "ambiguous", "failed"}
TELEGRAM_ROUTES = ("community", "channel")
DESTINATIONS = {*TELEGRAM_ROUTES, "discord"}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def discord_id(value):
    return type(value) is int and 10**16 <= value < 2**64


def validate_delivery(record):
    for dest, status in record["delivery"].items():
        if dest not in DESTINATIONS or status not in STATUSES:
            raise ValueError
    for dest, receipt in record.get("receipts", {}).items():
        if (record["delivery"].get(dest) != "sent" or type(receipt["message_id"]) is not int
                or receipt["message_id"] <= 0 or type(receipt["sent_at"]) is not int
                or receipt["sent_at"] <= 0):
            raise ValueError
        if dest == "discord" and (set(receipt) != {"message_id", "channel_id", "sent_at"}
                                  or not discord_id(receipt["channel_id"])
                                  or not discord_id(receipt["message_id"])
                                  or receipt["channel_id"] == receipt["message_id"]):
            raise ValueError


def load_state(path=STATE):
    state = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(state, dict):
        raise ValueError
    if "version" not in state:
        if isinstance(state["seen"], list):
            state["seen"] = dict.fromkeys(state["seen"], 0)
        if any(key in state for key in ("stories", "health", "hosts", "blocked", "archive")):
            raise ValueError
        state.update(version=2, legacy=list(state["seen"]), stories={}, health={}, hosts={}, blocked={})
        state.setdefault("recent_titles", [])
    if state["version"] != 2 or not all(isinstance(state[key], dict)
                                        for key in ("seen", "stories", "health", "hosts", "blocked")):
        raise ValueError
    if "headline_since" in state and (type(state["headline_since"]) is not int
                                      or state["headline_since"] <= 0):
        raise ValueError
    if not all(isinstance(t, (float, int)) and math.isfinite(t) for t in state["seen"].values()):
        raise ValueError
    if not isinstance(state["recent_titles"], list) or not all(
            isinstance(t, str) for t in state["recent_titles"]):
        raise ValueError
    if not isinstance(state["legacy"], list) or not set(state["legacy"]).issubset(state["seen"]):
        raise ValueError
    archive = state.setdefault("archive", {})
    if not isinstance(archive, dict) or len(archive) > ARCHIVE_LIMIT:
        raise ValueError
    for key, record in archive.items():
        if key in state["stories"] or key not in state["seen"]:
            raise ValueError
        checked_url(record["url"])
        validate_delivery(record)
    for key, record in state["stories"].items():
        checked_url(record["url"])
        checked_url(record["feed"])
        if (record["category"] not in CATEGORY_RULES or not record["headline"]
                or not isinstance(record["summary"], str) or not isinstance(record["related"], list)
                or not 0 <= record["importance"] <= 100 or not isinstance(record["delivery"], dict)
                or not all(math.isfinite(record[field]) for field in ("published", "discovered"))):
            raise ValueError
        if record["id"] != key or record["version"] != 1 or key not in state["seen"]:
            raise ValueError
        validate_delivery(record)
    for records in (state["stories"], archive):
        for record in records.values():
            ids = record.get("alias_ids", [])
            if (not isinstance(ids, list) or len(ids) > ALIAS_LIMIT
                    or any(key not in state["seen"] for key in ids)):
                raise ValueError
            # Preserve the old URL-only evidence even after the first alias
            # receives an exact ID. New reports cannot extend this fallback.
            if "alias_ids" not in record and record.get("aliases"):
                record.setdefault("legacy_aliases", list(record["aliases"]))
    return state


def save_state(state, path=STATE):
    data = (json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode()
    if path.exists() and path.read_bytes() == data:
        return
    file = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(file.name)
    try:
        with file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


EXPORT_FIELDS = ("id", "headline", "summary", "category", "source", "url", "published",
                 "discovered", "company", "amount", "currency", "stage", "investors",
                 "related", "importance", "verification", "update")


def qualified_since(state, since, *, sources=(), now=None, limit=100):
    """Newest discoveries first. Approval defaults closed without a current registry."""
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError
    now = int(time.time()) if now is None else now
    sources = tuple(sources)
    rows = (s for s in state["stories"].values() if since <= s["discovered"] <= now)
    for story in sorted(rows, key=lambda s: (-s["discovered"], s["id"]))[:limit]:
        safe = approved_copy(story, sources, now)
        if safe is None:
            continue
        stale = freshness(story["published"], now) is None
        result = {key: deepcopy(story[key]) for key in EXPORT_FIELDS}
        result.update({field: safe[field] for field in EXPORT_FIELDS if field in safe})
        result["url"] = checked_url(story["url"])._replace(query="", fragment="").geturl()
        result["related"] = [checked_url(url)._replace(query="", fragment="").geturl()
                             for url in safe["related"][:PUBLIC_LINK_LIMIT]]
        for field in ("headline", "summary"):
            result[field] = re.sub(r"\S+@\S+|\+?\d[\d ()-]{8,}\d", "[redacted]", result[field])
        if result["update"] == "funding change":
            result["update"] = None
        result.update(version=2, approved=True, stale=stale,
                      expires_at=safe.get("expires_at", story["published"] + MAX_AGE),
                      publication_eligible=not stale and editorial_score(story, now) >= 34,
                      independently_verified=False,
                      correction=story["update"] in ("correction", "corrected"))
        yield result


def report_holds(state):
    for name in ("stories", "archive"):
        counts = Counter((dest, status) for row in state[name].values()
                         for dest, status in row["delivery"].items() if status in HOLD_STATUSES)
        for (dest, status), count in sorted(counts.items()):
            print(f"Reconciliation needed in {name} for {dest}, {status} count {count}")
    if len(state["archive"]) >= ARCHIVE_LIMIT:
        print("Reconciliation archive full. Resolve held deliveries before removing records.")


def retain(state, now):
    archive = state["archive"]
    for key, story in list(state["stories"].items()):
        age = now - story["discovered"]
        if age <= 7 * 86400:
            continue
        if HOLD_STATUSES.intersection(story["delivery"].values()):
            if age <= HOLD_RETENTION or len(archive) >= ARCHIVE_LIMIT:
                continue
            archive[key] = {k: story[k] for k in ("headline", "url", "discovered", "delivery",
                                                   "receipts", "aliases", "alias_ids",
                                                   "previous_sources") if k in story}
            archive[key]["archived_at"] = now
        del state["stories"][key]


def legacy_match(candidate, old):
    if candidate["headline"].casefold() == old.casefold():
        return True
    if not titles_are_similar(candidate["headline"], old):
        return False
    # Historical title tokens omit one-letter round identifiers.
    if candidate["stage"]:
        previous = funding(old, "")
        if previous["stage"] and previous["stage"].lower() != candidate["stage"].lower():
            return False
    return True


def distinct_legacy_round(candidate, state):
    """Require one historical title consistent with the exact old URL/hash pair."""
    fingerprint = candidate["legacy_id"]
    if fingerprint not in state["legacy"]:
        return False
    titles = {title for title in state["recent_titles"]
              if stable_article_id(title, candidate["url"]) == fingerprint}
    if len(titles) != 1:
        return False
    old = titles.pop()
    new = candidate["headline"]
    previous, current = funding(old, ""), funding(new, "")
    if not current["company"] or previous["company"] != current["company"]:
        return False
    # Only the single Series letter may differ. Never infer a stage from a
    # summary, an unrelated recent title or the lossy legacy token set alone.
    for title, facts in ((old, previous), (new, current)):
        if (not re.fullmatch(r"series [a-z]", facts["stage"] or "", re.I)
                or len(re.findall(rf"\b{STAGE}\b", title, re.I)) != 1):
            return False
    return (previous["stage"].lower() != current["stage"].lower()
            and re.sub(r"\bseries [a-z]\b", "series", old.lower())
            == re.sub(r"\bseries [a-z]\b", "series", new.lower()))


def merge_duplicate(story, report, sources):
    """Keep the event and its delivery history stable when the publisher changes."""
    # Never evict a known owner to make room. Overflow remains seen only.
    if report["id"] != story["id"] and report["id"] not in story.get("alias_ids", []):
        if len(story.get("alias_ids", [])) >= ALIAS_LIMIT:
            return
        story.setdefault("alias_ids", []).append(report["id"])
    aliases = story.setdefault("aliases", [])
    if report["url"] != story["url"] and report["url"] not in aliases:
        if len(aliases) >= ALIAS_LIMIT:
            return
        aliases.append(report["url"])
    if (story["feed"] != report["feed"] and story["url"] != report["url"]
            and story["verification"] == "single-source"):
        story["verification"] = "multiple reports, independence unknown"

    # Even pending may represent an earlier rate-limited send. Never change the
    # material underlying a reservation, attempt or receipt.
    promote = (not story["delivery"] and not story.get("receipts")
               and source_approved(report, sources) and not source_approved(story, sources))
    if promote:
        previous = {k: story[k] for k in ("source", "feed", "trust", "url", "headline", "published")}
        history = story.setdefault("previous_sources", [])
        if previous not in history:
            if len(history) >= ALIAS_LIMIT:
                return
            history.append(previous)
        for field in ("headline", "summary", "url", "source", "feed", "trust", "published",
                      "category", "importance", "company", "amount", "currency", "stage",
                      "investors", "update"):
            story[field] = report[field]
        for field in ("related", "aliases"):
            links = story.setdefault(field, [])
            if report["url"] in links:
                links.remove(report["url"])
            if (previous["url"] != report["url"] and previous["url"] not in links
                    and (field == "aliases" or len(links) < PUBLIC_LINK_LIMIT)):
                links.append(previous["url"])
    elif (report["url"] != story["url"] and report["url"] not in story["related"]
          and len(story["related"]) < PUBLIC_LINK_LIMIT):
        story["related"].append(report["url"])


def owner_of_seen_report(state, report):
    """An orphan or conflicting claim cannot become a new publication."""
    key = report["id"]
    owners = []
    for rows in (state["stories"], state["archive"]):
        for canonical, row in rows.items():
            if key == canonical or key in row.get("alias_ids", []):
                owners.append(canonical)
    if not owners:
        # Phase 19.6 stored URLs only. Require an explicit alias, never a
        # related link or a fuzzy headline match as evidence of ownership.
        owners = [canonical for canonical, row in state["stories"].items()
                  if report["url"] in row.get("legacy_aliases", [])]
    if len(owners) == 1:
        return state["stories"].get(owners[0])


def ingest(state, candidates, now, *, sources=()):
    sources = tuple(sources)
    stories = state["stories"]
    retain(state, now)
    held_titles = {row["headline"].casefold() for row in state["archive"].values()}
    held_urls = {url for row in state["archive"].values()
                 for url in [row["url"], *row.get("aliases", [])]}
    for candidate in sorted(candidates, key=lambda s: (source_approved(s, sources), s["importance"]),
                            reverse=True):
        if candidate["url"] in held_urls or candidate["headline"].casefold() in held_titles:
            continue
        key = candidate["id"]
        if candidate["legacy_id"] in state["seen"] and not distinct_legacy_round(candidate, state):
            continue
        if key in state["seen"]:
            # A previously seen alias can become approved. Only reconsider it
            # within its existing cluster, never as a new publication.
            if source_approved(candidate, sources):
                old = owner_of_seen_report(state, candidate)
                if old is not None and relation(candidate, old) == "duplicate":
                    merge_duplicate(old, candidate, sources)
            continue
        if not candidate["update"] and any(
                legacy_match(candidate, old) for old in state["recent_titles"]):
            continue
        duplicates = []
        for old in stories.values():
            match = relation(candidate, old)
            if match == "duplicate":
                duplicates.append(old)
            if match == "related":
                candidate["related"] = [old["url"]]
        if duplicates:
            if len(duplicates) == 1:
                merge_duplicate(duplicates[0], candidate, sources)
            state["seen"][key] = now
        else:
            if len(stories) >= 1200:
                break
            stories[key] = candidate
            state["seen"][key] = now
    # Never retire legacy fingerprints. Bound new fingerprints separately.
    if len(state["seen"]) > 9000 + len(state["legacy"]):
        keep = set(state["legacy"]) | stories.keys() | state["archive"].keys()
        for rows in (stories, state["archive"]):
            for row in rows.values():
                keep.update(row.get("alias_ids", []))
        newest = sorted(state["seen"], key=state["seen"].get, reverse=True)[:8500]
        state["seen"] = {k: state["seen"][k] for k in keep.union(newest)}
