-- Preserve the legacy 14-hour bound and allow a reviewed article to expire sooner.
ALTER TABLE news_story ADD COLUMN review_expires_at INTEGER
    CHECK (review_expires_at IS NULL OR
        (typeof(review_expires_at) = 'integer' AND review_expires_at BETWEEN published AND expires_at));

DROP VIEW current_news;
CREATE VIEW current_news AS
SELECT n.id, n.version, n.headline, n.summary, n.category, n.source, n.url,
       n.published, n.discovered, coalesce(n.review_expires_at, n.expires_at) AS expires_at,
       n.company, n.amount, n.currency, n.stage, n.investors, n.related, n.importance,
       n.verification, n.independently_verified, n.update_kind, n.correction,
       n.approved, n.publication_eligible, 0 AS stale, n.changed_at
FROM news_story AS n JOIN news_sync AS s ON s.singleton = 1
WHERE s.protocol = 1 AND s.generated_at BETWEEN unixepoch() - 2699 AND unixepoch()
  AND n.changed_at <= s.generated_at AND n.approved = 1 AND n.publication_eligible = 1
  AND n.published <= unixepoch() + 300 AND n.expires_at >= unixepoch()
  AND (n.review_expires_at IS NULL OR n.review_expires_at >= unixepoch())
  AND n.importance + 20 - CAST(max(0, unixepoch() - n.published) / 2520 AS INTEGER) >= 34;
