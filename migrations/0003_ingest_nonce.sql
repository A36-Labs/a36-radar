-- Shared by all ingest keys. Only authenticated requests may claim a nonce.
CREATE TABLE news_ingest_nonce (
    nonce TEXT PRIMARY KEY NOT NULL CHECK (length(nonce) = 32 AND nonce NOT GLOB '*[^0-9a-f]*'),
    expires_at INTEGER NOT NULL CHECK (expires_at > 0)
) WITHOUT ROWID;
CREATE INDEX news_nonce_expiry ON news_ingest_nonce(expires_at);
