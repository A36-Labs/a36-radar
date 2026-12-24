# Private A36 Shared News reader

This separate Worker is disabled. Keep it reachable exclusively through an HTTP
Service Binding granted to Milo. The binding is the access boundary. There is
no caller token check, so never add an Internet route, preview or workers.dev
URL. Keep logs free of bodies and publisher settings.

The owner configuration gives the reader the same primary `NEWS_DB` binding
used by ingestion. Both Workers bundle the trusted `sources.json` array from
the release checkout. Enable reads with `NEWS_READ_ENABLED="true"` only after
approval. The reader needs no signing key. The application issues
one fixed prepared SELECT per request. **A D1 binding can still write.** SELECT-only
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
descending, then canonical ID ascending. Headline links can remain eligible
for 24 hours after publication. Reviewed rows retain their original expiry
and score checks. Only the selected stories are
projected. The full registry is validated on each invocation. If any selected
source or URL fails current policy, reject the whole response. Never reuse
a response across requests. Keep the reader registry current on revocation.

Each admitted request costs one service call and one database statement.
At 100 such commands per day, expect 100 reader invocations and statements.
The view may examine all 256 stories plus metadata and indexes per request.
LIMIT 3 bounds the output. Registry validation handles up to 128 entries.
No reader writes or history. Actual D1 row accounting and metered Worker CPU
remain unmeasured.

## Private keyword search

Search requires `NEWS_READ_ENABLED="true"` and `ASK_RADAR_ENABLED="true"`
independently on both Workers. Both capabilities remain disabled by default.
Milo uses the same private binding for `POST /v1/news/search`. No parameters,
redirects, compressed requests or public routes are supported.

Send exactly `Content-Type: application/json` and compact UTF-8 JSON such as
`{"terms":["ai","funding"]}`. The body must match JavaScript JSON.stringify
output without extra whitespace, duplicate keys, BOM or alternate escapes.
The streaming limit is 512 bytes. Require one to three distinct NFC terms of
1–32 Unicode code points each. Each starts with a Unicode letter, followed
only by letters, combining marks or decimal digits. Fold ASCII A–Z to a–z
before sending. Invalid bodies return 400 and unsupported media returns 415.
Do not log bodies or bound values.

One fixed prepared SELECT binds three slots, using SQL NULL for missing
terms. The search joins the current eligible collection before limiting it.
Each term must occur as a literal substring of a headline, summary, category
or publisher name. Terms can match different fields. URLs are excluded.
SQLite instr has no wildcard syntax. ASCII case is ignored. Other characters
match exactly, including case and accents. Stored text is not normalized,
so decomposed publisher text may miss a composed query. Short substrings
can match inside longer words. There is no tokenization, stemming, synonym
expansion, historical archive or external search.

Rank by the number of distinct query terms in the headline, then publication
time descending, then canonical ID ascending. At most three results use the
existing public response schema and freshness checks. An empty array means
no eligible matches in a fresh generation. A selected publisher or domain
failure rejects the entire result. Do not cache queries or results.

One search can scan the current snapshot of up to 256 stories and sort
matching rows. No search index, schema change or database writes are needed.
A hundred searches add a hundred statements and up to 25,600 candidate
story evaluations, excluding metadata, internal scans and provider accounting.

## Offline tests

Run from the Radar root with the existing tools. The integration test uses
synthetic Python snapshots, three local Workers, disposable D1 and KV, and
intercepts all outbound requests. No production configuration is loaded.
The test reads Milo's checked-in compatibility date and flags while using
only synthetic resource bindings. It verifies the General briefing receipt,
duplicate suppression, an older match outside the three newest stories,
a fresh search miss and populated and empty /news replies. Milo explicitly enables
`fetch_redirect_error` to preserve authenticated transport redirect rejection.

```sh
node --test --experimental-test-isolation=none news-reader/reader.test.mjs
PYTHON=/var/tmp/a36-radar-py312.v8J07n/venv/bin/python node news-reader/integration.mjs /var/tmp/a36-news-runtime.UhAVQb/tools ../a36-milo
```
