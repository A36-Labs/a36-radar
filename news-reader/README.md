# Private A36 Shared News reader

This separate Worker is disabled. Keep it reachable exclusively through an HTTP
Service Binding granted to Milo. The binding is the access boundary. There is
no caller token check, so never add an Internet route, preview or workers.dev
URL. Keep logs free of bodies and publisher settings.

A future reviewed configuration would give the reader the complete trusted
`PUBLISHERS` array, primary `NEWS_DB` binding used by ingestion and the string
`NEWS_READ_ENABLED="true"`. It needs no signing key. The application issues
only a fixed prepared SELECT. **A D1 binding can still write.** SELECT-only
behavior is an application restriction. Review changes to this service as
privileged database code. Milo receives only the service binding.

## Read contract

`GET https://a36-news-reader/v1/news/recent` accepts no parameters. Never
forward the incoming Telegram request. All responses use `Cache-Control: no-store`.

- HTTP 200 returns compact UTF-8 JSON (maximum 32 KiB) with exactly
  `version: 1`, `generated_at` and `stories`. An empty array means fresh
  synchronization with no eligible stories.
- Each story contains `id`, `changed_at`, `published`, `expires_at`, `headline`,
  `summary`, `category`, `source`, `url`, `verification`, `independently_verified`
  (false), `update_kind` and `correction`. Times are UTC epoch seconds. Publisher approval
  does not establish factual verification. Multiple reports
  have unknown independence.
- HTTP 503 with `sync_unavailable` indicates missing, invalid or stale metadata.
  HTTP 503 with `reader_unavailable` covers publisher, database and projection
  failures. No partial results are returned. Other routes and disabled reads
  return 404. Other methods on the enabled endpoint return 405.

One primary read joins `news_sync` to `current_news` using a single database
clock. Generation age must be 0–2,699 seconds. The view enforces score and
inclusive expiry. At most three stories are selected by publication time
descending, then canonical ID ascending. Only the selected stories are
projected. The full registry is validated on each invocation. If any selected
source or URL fails current policy, reject the whole response. Never reuse
a response across requests. Keep the reader registry current on revocation.

Each admitted request costs one service call and one database statement.
At 100 such commands per day, expect 100 reader invocations and statements.
The view may examine all 256 stories plus metadata and indexes per request.
LIMIT 3 bounds the output. Registry validation handles up to 128 entries.
No reader writes or history. Actual D1 row accounting and metered Worker CPU
remain unmeasured.

## Offline tests

Run from the Radar root with the existing tools. The integration test uses
synthetic Python snapshots, three local Workers, disposable D1 and KV, and
intercepts all outbound requests. No production configuration is loaded.
The test reads Milo's checked-in compatibility date and flags while using
only synthetic resource bindings. Milo explicitly enables
`fetch_redirect_error` to preserve authenticated transport redirect rejection.

```sh
node --test --experimental-test-isolation=none news-reader/reader.test.mjs
PYTHON=/var/tmp/a36-radar-py312.v8J07n/venv/bin/python node news-reader/integration.mjs /var/tmp/a36-news-runtime.UhAVQb/tools ../a36-milo
```
