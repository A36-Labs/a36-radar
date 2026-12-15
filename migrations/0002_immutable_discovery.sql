-- The shared receiver uses ON CONFLICT(id) DO UPDATE, never REPLACE.
-- Keep this check inside the same transaction as the upsert and metadata advance.
CREATE TRIGGER immutable_discovery BEFORE UPDATE OF discovered ON news_story
WHEN NEW.discovered IS NOT OLD.discovered
BEGIN
    SELECT RAISE(ABORT, 'Canonical discovery timestamp changed');
END;
