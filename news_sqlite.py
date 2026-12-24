"""Offline SQLite reference only. No external storage or Radar state writes."""
import sqlite3
from pathlib import Path

from editorial import MAX_AGE
from snapshot import canonical, decode_snapshot, digest, require

MIGRATIONS = ("0001_public_news.sql", "0002_immutable_discovery.sql",
              "0003_ingest_nonce.sql", "0004_review_expiry.sql")


def initialize():
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.row_factory = sqlite3.Row
    for name in MIGRATIONS:
        db.executescript((Path(__file__).with_name("migrations") / name).read_text(encoding="utf-8"))
    return db


# Only these fixed identifiers enter SQL. Values are always bound.
COLUMNS = (
    "id", "version", "headline", "summary", "category", "source", "url",
    "published", "discovered", "expires_at", "company", "amount", "currency",
    "stage", "investors", "related", "importance", "verification",
    "independently_verified", "update_kind", "correction", "approved",
    "publication_eligible", "changed_at", "row_digest", "review_expires_at", "headline_link",
)
UPSERT = f"""
    INSERT INTO news_story ({','.join(COLUMNS)})
    VALUES ({','.join(':' + name for name in COLUMNS)})
    ON CONFLICT(id) DO UPDATE SET
        {','.join(f'{name}=excluded.{name}' for name in COLUMNS if name != 'id')}
    WHERE news_story.row_digest <> excluded.row_digest
"""
REMOVE_ABSENT = "DELETE FROM news_story WHERE id NOT IN (SELECT value FROM json_each(?))"
ADVANCE = """
    INSERT INTO news_sync(singleton, protocol, generated_at, digest, record_count)
    VALUES (1, :protocol, :generated_at, :sha256, :count)
    ON CONFLICT(singleton) DO UPDATE SET
        protocol=excluded.protocol, generated_at=excluded.generated_at,
        digest=excluded.digest, record_count=excluded.record_count
"""


def parameters(row, generated):
    fields = dict(row, changed_at=generated, row_digest=digest(row))
    fields["update_kind"] = fields.pop("update")
    fields["headline_link"] = row["version"] == 3
    fields["version"] = 2
    fields["review_expires_at"] = None if fields["headline_link"] else row["expires_at"]
    fields["expires_at"] = row["published"] + MAX_AGE
    for name in ("related", "investors"):
        if fields[name] is not None:
            fields[name] = canonical(fields[name]).decode()
    return fields


def synchronize(db, wire, sources):
    """Apply a complete snapshot. Return False only for an exact fresh replay."""
    require(not db.in_transaction)
    now = db.execute("SELECT unixepoch()").fetchone()[0]
    snapshot = decode_snapshot(wire, sources, now=now)
    generated = snapshot["generated_at"]
    records = snapshot["records"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT generated_at, digest FROM news_sync WHERE singleton=1").fetchone()
        if previous:
            if previous[0] == generated and previous[1] == snapshot["sha256"]:
                return False
            require(generated > previous[0])
        db.executemany(UPSERT, (parameters(row, generated) for row in records))
        db.execute(REMOVE_ABSENT, (canonical([row["id"] for row in records]).decode(),))
        db.execute(ADVANCE, snapshot)
    return True
