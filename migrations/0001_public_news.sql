-- Apply once, in migration order. Only the authenticated writer may modify these tables.
CREATE TABLE news_sync (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    protocol INTEGER NOT NULL CHECK (protocol = 1),
    generated_at INTEGER NOT NULL CHECK (generated_at > 0),
    digest TEXT NOT NULL CHECK (length(digest) = 64 AND digest NOT GLOB '*[^0-9a-f]*'),
    record_count INTEGER NOT NULL CHECK (record_count BETWEEN 0 AND 256)
);

-- The final metadata upsert must abort the whole batch on a racing writer.
CREATE TRIGGER reject_old_sync BEFORE UPDATE ON news_sync
WHEN NEW.generated_at <= OLD.generated_at
BEGIN
    SELECT RAISE(ABORT, 'Non-monotonic news synchronization');
END;

CREATE TABLE news_story (
    id TEXT PRIMARY KEY NOT NULL CHECK (length(id) = 64 AND id NOT GLOB '*[^0-9a-f]*'),
    version INTEGER NOT NULL CHECK (version = 2),
    headline TEXT NOT NULL CHECK (length(headline) BETWEEN 1 AND 220),
    summary TEXT NOT NULL CHECK (length(summary) <= 320),
    category TEXT NOT NULL CHECK (length(category) BETWEEN 1 AND 100),
    source TEXT NOT NULL CHECK (length(source) BETWEEN 1 AND 100),
    url TEXT NOT NULL CHECK (url GLOB 'https://*.*/*' AND length(url) <= 1500
        AND url NOT GLOB '*[?#@ ]*'),
    published INTEGER NOT NULL CHECK (published > 0),
    discovered INTEGER NOT NULL CHECK (discovered > 0),
    expires_at INTEGER NOT NULL CHECK (expires_at = published + 50400),
    company TEXT,
    amount TEXT,
    currency TEXT CHECK (currency IS NULL OR (amount IS NOT NULL AND currency IN ('USD','EUR','GBP'))),
    stage TEXT,
    investors TEXT CHECK (investors IS NULL OR (json_valid(investors)
        AND json_type(investors) = 'array' AND json_array_length(investors) BETWEEN 1 AND 8)),
    related TEXT NOT NULL CHECK (json_valid(related) AND json_type(related) = 'array'
        AND json_array_length(related) <= 6),
    importance INTEGER NOT NULL CHECK (importance BETWEEN 0 AND 100),
    verification TEXT NOT NULL CHECK (verification IN ('single-source','multiple reports, independence unknown')),
    independently_verified INTEGER NOT NULL CHECK (independently_verified = 0),
    update_kind TEXT CHECK (update_kind IN ('correction','corrected','update','updated','developing','extends','extension')),
    correction INTEGER NOT NULL CHECK (correction = coalesce(update_kind IN ('correction','corrected'), 0)),
    approved INTEGER NOT NULL CHECK (approved = 1),
    publication_eligible INTEGER NOT NULL CHECK (publication_eligible = 1),
    changed_at INTEGER NOT NULL CHECK (changed_at >= discovered),
    row_digest TEXT NOT NULL CHECK (length(row_digest) = 64 AND row_digest NOT GLOB '*[^0-9a-f]*')
);

CREATE INDEX news_recent ON news_story(published DESC, id);
CREATE INDEX news_category ON news_story(category, published DESC, id);
CREATE INDEX news_expiry ON news_story(expires_at);

-- Runs on the final INSERT ... ON CONFLICT, including the update path.
CREATE TRIGGER validate_sync BEFORE INSERT ON news_sync
WHEN NEW.generated_at NOT BETWEEN unixepoch() - 2699 AND unixepoch()
  OR NEW.record_count <> (SELECT count(*) FROM news_story)
BEGIN
    SELECT RAISE(ABORT, 'Stale or incomplete news synchronization');
END;

-- Fail closed even if cleanup is delayed. Keep time constants aligned with
-- snapshot.MAX_SYNC_AGE and editorial.freshness (50400 / 20 = 2520 seconds).
CREATE VIEW current_news AS
SELECT n.id, n.version, n.headline, n.summary, n.category, n.source, n.url,
       n.published, n.discovered, n.expires_at, n.company, n.amount, n.currency,
       n.stage, n.investors, n.related, n.importance, n.verification,
       n.independently_verified, n.update_kind, n.correction, n.approved,
       n.publication_eligible, 0 AS stale, n.changed_at
FROM news_story AS n JOIN news_sync AS s ON s.singleton = 1
WHERE s.protocol = 1 AND s.generated_at BETWEEN unixepoch() - 2699 AND unixepoch()
  AND n.changed_at <= s.generated_at AND n.approved = 1 AND n.publication_eligible = 1
  AND n.published <= unixepoch() + 300 AND n.expires_at >= unixepoch()
  AND n.importance + 20 - CAST(max(0, unixepoch() - n.published) / 2520 AS INTEGER) >= 34;
