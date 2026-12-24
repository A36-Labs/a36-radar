# Shared News ingestion · Phase 20.3.4

This default-off Worker receives complete [protocol 1 snapshots](../SHARED_NEWS.md).
Radar's local JSON remains authoritative. The optional Actions producer sends
confirmed public posts after final state persistence. See the
[owner runbook](../NEWS_RUNBOOK.md).

## Configuration boundary

The checked-in template sets the ingress endpoint to
`https://a36-news-ingest.a36labs.workers.dev/v1/news/snapshot` with preview URLs
disabled and no custom route. The owner configures the database in the private
copy. The Worker bundles the publisher registry from the release checkout.

- Apply `../migrations/0001_public_news.sql`, `0002_immutable_discovery.sql`,
  `0003_ingest_nonce.sql`, then `0004_review_expiry.sql` once each in order. Bind one
  dedicated, durable database as `NEWS_DB`. All instances and key versions must share it. Use
  primary reads and a single authorized writer service. Never restore an older
  nonce set with active keys. Rotate keys or wait out all outstanding signatures
  before resuming after loss of replay state.
- `PUBLISHERS` is the trusted, bundled `sources.json` array, including disabled
  entries. Version 2 needs verification, approval and enabled status.
  Version 3 needs an enabled headline-link publisher. Refresh the release
  on revocation and publish a newer full snapshot immediately. Policy rejection
  leaves the existing generation untouched. Previously stored rows can remain
  readable until replacement or the 45-minute freshness cutoff. Block readers
  during urgent revocations. Approval never establishes independent verification.
- Use `a36-news-ingest` for both `INGEST_AUDIENCE` and the sender's
  `NEWS_INGEST_AUDIENCE`. The signing contract accepts tokens matching
  `[a-z0-9-]{1,64}`. Set the dotted hostname in `NEWS_INGEST_HOST`.
  Never share keys across audiences or operations.
  Store `INGEST_KEYS` as a managed secret containing a JSON string encoding
  an array of one to four pairs `[key_id,hex_key]`. IDs are unique and match
  `[a-z0-9-]{1,32}`. Generate each 32-byte key with a CSPRNG such as
  `secrets.token_bytes(32)` and encode as 64 lowercase hex characters.
  Length checks cannot prove entropy. Add the new pair first, switch the
  sender, then retire the old pair after outstanding requests expire. Revoke
  compromised keys immediately.
- Require TLS, a dedicated host, request limits and edge rate limiting before
  enabling. Reject path rewriting upstream. Fetch sees only the URL delivered
  by the platform. Disable request, header, body and binding logs. Only the
  literal string `"true"` enables `INGEST_ENABLED`.

## Signing and retry

Use HTTPS `POST /v1/news/snapshot` without query or fragment. Supply exactly
`Content-Type: application/json`, no Content-Encoding, and canonical UTF-8
body bytes without BOM or newline. Content-Length, if supplied, must match.
The streaming ceiling is 524,288 bytes.

Compute HMAC-SHA-256 with the **raw** key. Concatenate the following ASCII
fields in order, each preceded by its own unsigned four-byte big-endian byte
length. No separators, final terminator or header names enter the MAC.

1. `A36-NEWS-HMAC-v1`
2. `snapshot-ingest`
3. `POST`
4. `/v1/news/snapshot`
5. `X-News-Audience` value
6. `X-News-Key` value (key ID)
7. `X-News-Timestamp` value (positive Unix seconds, 1–12 decimal digits, no leading zero)
8. `X-News-Nonce` value (16 fresh cryptographically random bytes in 32 lowercase hex digits)
9. Lowercase hex SHA-256 of the exact request body, including its embedded digest

Send the MAC as 64 lowercase hex digits in `X-News-Signature`. Web Crypto
verifies it. The embedded snapshot digest covers canonical JSON with the
sha256 field omitted. It is public. The offline Python helper
`signing.sign_request(body, key=raw_key, audience=audience, key_id=key_id)`
returns method, path, headers and bytes. It reads no credentials and sends
nothing. Timestamp and nonce overrides are for fixtures only.

Public test vector from `test/vectors.py` uses key bytes 00 through 1f in
ascending order, audience `offline-test`, ID `test-a`, timestamp `1800000000`
and nonce `01010101010101010101010101010101`. Never use this key outside tests.

```json
{"complete":true,"count":0,"generated_at":1800000000,"protocol":1,"records":[],"sha256":"b7a6e7acc31b79f7b28c9f4a237881c9d4328211f1074b000acec7a26ba5f0d8"}
```

Expected signature is `8c56d530757ea6aa90a219139ae0b223b0bf9f609d293d098d028acd4f2ddd9d`.

Worker and database clocks enforce an inclusive ±300 seconds. After MAC
verification a separate atomic batch deletes claims strictly past timestamp
+ 300 seconds and attempts a unique nonce insert across all keys. A request
dated 300 seconds ahead can require 600 seconds of retention. Cleanup runs
on the next authenticated attempt. At 4,096 live claims new requests fail
closed. Invalid snapshots and failed news commits consume claimed nonces.
For a transport retry, sign **identical fresh snapshot bytes with a fresh
nonce and current request timestamp**. Never refresh an old generation by
editing its timestamp. Build a new complete snapshot if needed.

## Validation and persistence

The Worker validates exact field sets, types, score, dates, expiry, funding,
correction flags, public text, unique ordered IDs and publisher domains before
any news write. It checks original and decoded paths without browser URL
normalization. Only canonical lowercase https schemes are supported. Sensitive
text patterns are a safeguard, not a guarantee against private content. Keep
the sender restricted to public news. Only approved articles with
`independently_verified=false` are accepted.

Re-encoding must match the input exactly. This rejects duplicate keys,
alternate escapes, rounded integers and whitespace. Allowed keys are ASCII.
Lengths and related URL ordering use Unicode code points. No normalization
is applied. Python and JS Unicode tables can differ for newly assigned
characters. The receiver rejects invalid input as a whole. Limits are 256
stories, 8,192 bytes per record and generation age 0–2,699 seconds. Only an
authenticated, valid, complete empty snapshot can remove every story at once.
An authorized producer can omit stories and recompute the digest. The receiver
cannot establish source completeness independently.

The receiver checks canonical field order before serializing each flat row
once. Those same bytes determine row size and SHA-256. The canonical row
strings also reconstruct the full envelope for exact comparison and supply
bound SQL data. Publisher policy is rebuilt for every request.

For eight or more stories, one isolate-local cache holds only the SHA-256
of the entire canonical records array and up to 256 row digests from a
confirmed commit. Reuse requires an identical array digest. Any edit or
reordering invalidates reuse. Validation, approval checks and the complete
database operation still run for each new generation. A cold isolate or
concurrent cache replacement can cost extra hashing. No decision depends
on cache availability.

One primary metadata read checks generation and required trigger names. An
exact fresh replay changes no news data or freshness. A new generation uses
one atomic D1 batch of up to 32 prepared JSON upserts (eight stories each,
one parameter under 67 KiB), one membership deletion and one metadata advance
last. At most four parameters per statement. Story digests skip unchanged
writes. The accepted triggers reject discovery changes for retained IDs,
stale or incomplete final counts and concurrent non-increasing generations.
Physical removal ends discovery enforcement for that ID. No history is added.
A lost acknowledgement or race requires a primary metadata recheck. Only
a matching fresh committed generation, protocol, count and digest confirms
replay. Never split a failed batch. Fail closed on unsupported SQL or limits.

Responses use JSON `{"result":"committed"}` or `{"result":"replay"}` with
HTTP 200. All failures use `{"result":"rejected"}` and no-store. Codes are
400 for invalid content, 401 for authentication, 404 for disabled or wrong
route, 405 for wrong method, 409 for nonce refusal or generation conflict,
413 for excess bytes, 415 for media or encoding, and 503 for configuration,
database or unconfirmed commit failures including discovery trigger aborts.
Treat timeouts and 503s as uncertain. Use bounded backoff and investigate
persistent rejection.

## Offline verification and sizing

From the repository root with Node 22.23.3 and the Radar Python environment:

```sh
PYTHON=/var/tmp/a36-radar-py312.v8J07n/venv/bin/python node --test --experimental-test-isolation=none news-worker/test/*.test.mjs
```

Tests generate Python builder vectors and use Node's experimental in-memory
SQLite through a local binding double. The separate local integration
harness also passed on Miniflare 5.20261208.1 and workerd 1.20261208.1 with
all four migrations, races, rollback, replay and maximum-size ingestion.
Remote D1 consistency, platform limits and metered CPU remain unverified.

One sync per 15 minutes would mean 96 requests/day or 2,880 per 30 days,
excluding retries. Expect roughly 96 nonce inserts and 96 expired deletions
per day plus 96 metadata writes and only changed or removed story rows.
Indexes add write costs. Each attempt checks nonce capacity and metadata.
Each new generation also checks up to 256 IDs and scans bounded membership
and count sets. Allow up to 38 SQL statements including authentication and
a reconciliation read. Payloads total at most 48 MiB/day. Storage is one
generation plus indexes and up to 4,096 nonce rows (normally one between
runs). Provider accounting may differ.

### Phase 20.3.4 local performance

Node process CPU in milliseconds per signed request, median / p95 by nearest
rank, using six warmups then 30 fresh generations per case. These estimates
include authentication and statement preparation with a stubbed binding.
The changed case edits one summary every generation. The registry includes
the 21 current entries and one approved synthetic publisher. The larger
fixtures take the first N rows from the Python maximum snapshot.

| Stories | Bytes | Original unchanged | Optimized unchanged | Original changed | Optimized changed |
|---:|---:|---:|---:|---:|---:|
| 0 | 155 | 1.37 / 4.20 | 1.06 / 3.64 | — | — |
| 2 | 2326 | 2.15 / 4.75 | 1.82 / 4.08 | 1.67 / 3.17 | 2.23 / 6.55 |
| 30 | 64672 | 13.11 / 17.43 | 4.72 / 10.25 | 11.67 / 18.49 | 8.04 / 12.29 |
| 100 | 204929 | 37.21 / 51.03 | 14.07 / 27.28 | 31.87 / 44.06 | 21.18 / 33.45 |
| 256 | 524288 | 73.75 / 107.34 | 20.12 / 33.86 | 96.27 / 138.87 | 41.40 / 54.59 |

Process CPU includes Node crypto threads and garbage collection. Small
cases varied considerably. Local workerd elapsed time includes loopback
and D1 latency. Neither measurement establishes Cloudflare metered CPU.
A 15-minute schedule cannot assume warm isolates. Keep ingestion disabled
until cold and changed workloads demonstrate adequate free-tier headroom.
