# Shared public news · Phase 20.2.1

The existing offline discovery export uses protocol 1, row version 2. The
default-off Actions producer uses the same envelope with confirmed posts
only. A headline-link row uses version 3 and carries the public headline,
short summary, category, source and article URL alongside eligibility
metadata. Its importance field holds the score at publication, capped at
100. Version 3 allows enabled headline-link publishers and has a 24-hour
cutoff. Version 2 retains the reviewed-copy rules. See the
[owner runbook](NEWS_RUNBOOK.md) for configuration and rollback.

Radar owns editorial decisions, stable IDs, source approval, deduplication and Telegram delivery. Its JSON file remains authoritative. The SQL store is a rebuildable view of currently eligible public news. Milo would have read access through a dedicated query interface only. No workflow, Worker, cloud database or Milo integration is enabled here.

## Offline example

Run from the repository root with the existing requirements installed. This example opens only an in-memory SQLite connection. It never executes Radar's network entry point.

```python
from time import time
from news_sqlite import initialize, synchronize
from snapshot import build_snapshot, load_registry
from storage import load_state

sources = load_registry()
wire = build_snapshot(load_state(), sources, generated_at=int(time()))
db = initialize()
try:
    synchronize(db, wire, sources)
    rows = db.execute("SELECT id, headline FROM current_news ORDER BY published DESC, id LIMIT 10").fetchall()
finally:
    db.close()
```

Run `python -m unittest -v` for the complete offline suite. The checked-in registry currently approves no publishers, so a successful build with it produces an explicit empty snapshot. Do not substitute an empty state or registry on any error.

## What constitutes a complete snapshot

`storage.qualified_since()` version 2 selects by original discovery time with an inclusive lower bound and a default limit of 100, capped at 200. A later approval or source promotion can occur long after discovery. Polling only the last interval misses those changes, and a full page gives no proof of completeness.

The producer must use the full committed state from a single consistent read and the complete, current registry. Build only after a successful state load and an authoritative editorial pass. Never construct a snapshot from a filtered state, one publisher, a partial job or a previous export page. The builder scans every active story in disjoint groups of 200, using the same generation time and the existing v2 projection for each. It ignores archive and delivery bookkeeping. Do not advance the generation time on old bytes to make them appear current.

- Load the entire registry, including disabled entries. Empty, missing, duplicate or invalid registry inputs fail the build. A valid registry with all permissions disabled is authoritative. Missing publishers in a valid current registry are treated as revoked.
- Every included story needs the current enabled, verified and publication-approved publisher, matching name, feed and permitted domain, a valid freshness window and a current editorial score of at least 34. Radar's existing five-minute future tolerance and inclusive 14-hour ceiling apply. Reviewed copy also requires a completed review by generation time and can expire sooner. Telegram destination thresholds, receipts and send attempts have no effect.
- Preserve the canonical ID and original discovery time through attribution changes. Never derive a replacement ID from the current headline or URL. Reevaluate the full set on every generation. Removal, revocation and loss of eligibility remove rows in the next successful commit. During an outage a consumer cannot know about an unseen revocation. The 45-minute freshness limit bounds that exposure.
- Maximum input is 1,200 active records and 128 registry entries. Maximum output is 256 eligible records, 8,192 UTF-8 bytes per canonical record and 524,288 bytes for the entire envelope. Exceeding a limit fails the build. Never publish a prefix, split the snapshot into independently visible pages or turn an exception into an empty result.

### Shared public eligibility

A complete snapshot contains every story eligible for **shared public news**. A Telegram-eligible story can still be excluded when its article link cannot safely identify the destination. Radar's operational publication rules and local `qualified_since()` output are unchanged.

- The builder checks the original normalized article and related URLs in Radar state before the v2 export removes queries. Only HTTPS links on approved publisher domains can be shared. A primary link must match its attributed publisher. Configured feed endpoints, root paths, nonempty fragments and links with unknown or mixed query keys are excluded. No query or fragment reaches the receiver. The producer cannot recover information already removed by upstream RSS normalization.
- After structural validation, the builder excludes paths containing a literal or decoded `@` or a decoded space, including `/@acme/report`, `/report%40acme` and `/report%20release`. These paths on unapproved stories do not affect exclusion counts. The receiver rejects them in either primary or related links. Invalid escapes, raw whitespace, userinfo, control characters, traversal segments and credential markers still fail the build, even on otherwise excluded paths.
- For tracking parameters still present in state, only `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`, `utm_id`, `gclid`, `fbclid`, `mc_cid`, `mc_eid`, `msclkid`, `igshid`, `dclid` and `ref_src` are removable. Each pair must use a literal key, an equals sign and a value containing only ASCII letters, digits or `._~-`. Keys are case-insensitive. Any other query excludes that link. For example, neither `/news?article=123` nor `/news?article=456` may become `/news`.
- An excluded primary link removes the article from the snapshot. An excluded related link removes just that link. After a successful build with exclusions, the local `snapshot` logger emits one warning with two aggregate counts. `articles` counts otherwise eligible stories excluded by URL policy. `related_links` counts excluded links on retained stories before deduplication. No titles, IDs, URLs, parameters or diagnostics enter the wire format. Counts are bounded by the input and link limits.
- A complete set with zero shareable stories may clear prior rows. Malformed state, unsafe URL syntax or credentials, invalid editorial fields, a missing or duplicated discovery row, interrupted processing and size violations fail the build. An excluded primary URL does not excuse invalid content. Never substitute an empty snapshot after a failure.
- Only headlines and summaries permit standalone scoped package identifiers such as `@acme/sdk`. The scope and package must start with a lowercase ASCII letter and contain only lowercase ASCII letters, digits or hyphens (up to 32 and 64 characters respectively). The token must start at a whitespace boundary or the beginning of the field and end at whitespace or the end, optionally followed by one of `.,!?`. The existing contact redaction runs first. Other at-signs remain forbidden, and credential checks inspect the full projected text, including package tokens. Syntax alone cannot prove a package is public. Continue to require public editorial inputs.

## Wire format

Protocol 1 uses one canonical UTF-8 JSON object. These are its only keys.

| Key | Required value |
| --- | --- |
| `protocol` | Integer 1 |
| `generated_at` | Positive UTC epoch second, also the monotonic generation number |
| `complete` | JSON boolean true |
| `count` | Exact length of `records` |
| `records` | Array ordered strictly by lowercase 64-character hexadecimal story ID |
| `sha256` | Lowercase SHA-256 hex of the canonical object excluding this one key |

Canonical bytes use recursively sorted keys, compact separators, unescaped Unicode, standard JSON string escapes, no whitespace outside values and no trailing newline. Use `snapshot.canonical` as the reference. Integers must be exact within the safe JSON integer range. Duplicate object keys, noncanonical bytes, unknown fields, duplicate IDs, inconsistent flags, future or stale generations and bad digests fail validation. A complete empty set is a valid object with `count=0`, `records=[]`, a current generation and a matching digest. A missing body, false completeness marker, truncated array or validation failure never authorizes deletion. Integrity alone cannot detect an authenticated producer that omits stories and recomputes the count and digest.

Each record uses the [v2 public fields](README.md#shared-news-and-the-milo-read-contract) and the strict checks in `snapshot.validate_row`. Preserve unknown company, funding amount, currency, stage and investor facts as JSON null. In particular, a bare dollar sign does not imply USD. The eligibility flags are true, stale and independently_verified are false. Verification can only indicate a single source or multiple reports of unknown independence. Publisher approval grants distribution permission and establishes no independent factual confirmation.

The builder uses a field allowlist. Only the canonical public ID crosses the boundary. No internal fingerprints, feed configuration, aliases, credentials, destination identifiers, receipts, reservations or community conversations belong in this dataset. Public URLs are HTTPS, have no queries or fragments and must match approved publisher domains. Configured feed paths are excluded. Related URLs are limited to six, filtered to currently approved domains, deduplicated after projection and sorted. Domain approval cannot prove a link's content or subsequent redirect. Contact redaction and text checks are defense in depth. Only public editorial inputs are permitted upstream. Treat all displayed text as untrusted and escape for the output context.

## SQLite reference and future D1 adapter

Apply [0001_public_news.sql](migrations/0001_public_news.sql), [0002_immutable_discovery.sql](migrations/0002_immutable_discovery.sql), and [0004_review_expiry.sql](migrations/0004_review_expiry.sql) once in order for the SQLite reference. The Worker also requires [0003_ingest_nonce.sql](migrations/0003_ingest_nonce.sql) before 0004. Migration 0004 retains the existing publication horizon and projects the earlier review expiry in `current_news` when present. These migrations are separate from wire protocol 1 and story version 2. The reference initializes a fresh in-memory database per call. The migration uses SQLite tables, checks, JSON functions, indexes, triggers and a view. D1 execution, SQL feature support and provider limits have not been tested.

- `news_sync` holds one committed generation, protocol, digest and record count. Retain this high-water mark even after clearing the news set. After a database restore, disable reads and writes until the trusted producer supplies a fresh full generation newer than the last acknowledged one.
- `news_story` holds one row per canonical ID. Its nullable funding columns and JSON arrays preserve the public data. Decode `related` and non-null `investors` as JSON. SQL booleans are 0/1. `update_kind` represents the wire field `update`. The private row digest detects actual public changes. `changed_at` records when an ID was added, reintroduced or materially updated. It survives unchanged refreshes. Recent publication, category plus publication, and expiry have dedicated indexes.
- While a canonical ID exists in `news_story`, its original `discovered` second is immutable. Migration 0002 rejects changes in the database during the upsert. A conflict must roll back all earlier writes in the same synchronization, including revisions to other IDs. Publisher promotion and editorial changes may advance `changed_at` with the same `discovered`. Expiry or temporary invisibility alone does not release the identity. After physical deletion, a later valid generation can reintroduce the ID as a new row. Radar remains responsible for discovery history because the receiver keeps no tombstones or historical ID table.
- Validate the full envelope before writing. Reject any generation older than the stored generation. At equal time, accept only an exact fresh digest replay with zero writes. Conflicting same-second builds must be regenerated later. Newer identical content refreshes only the synchronization metadata. A replay never extends availability.
- The reference acquires a SQLite write transaction, checks the high-water mark, binds each upsert, deletes IDs missing from the complete set using one bound JSON array, then advances metadata last. A final count and freshness guard and a monotonic update trigger protect the commit. Any error must roll back the **entire** transaction. A newer full snapshot deletes obsolete records immediately. Expired records are hidden by the view even before the next refresh. No history tables or separate periodic deletes are required. Do not delete sync metadata during cleanup.
- A future Worker must use one atomic, rollback-capable database batch with an in-database ordering guard. A preliminary replay lookup alone cannot protect concurrent writes. Require migrations 0002 through 0004 and submit the same conditional `ON CONFLICT(id) DO UPDATE` upserts (including the incoming `discovered`), membership deletion and final guarded metadata upsert as one unit. Never use `REPLACE`, delete and reinsert surviving IDs, silently ignore discovery changes or catch the trigger error and commit the remaining statements. On a racing generation, roll back and compare the committed generation and digest again. Acknowledge only after commit. Test rollback, binding syntax, JSON, time functions, trigger behavior, database limits and reader consistency against D1 before activation. If one atomic operation is unsupported or too large, reject the batch until a separately reviewed staging protocol exists. Do not send SQLite transaction-control commands to an unverified remote API.

### Authentication boundary for a future Worker

Use one authorized Radar producer and a separate read-only Milo identity over TLS. Enforce an independent receiver-side publisher/domain policy provisioned from the reviewed registry. Never accept policy or feed URLs in the request body. Validate receiver policy before processing. The producer alone can check the original internal feed identity.

Require request authentication, for example a rotating key ID and HMAC-SHA-256 over a versioned, length-delimited message containing the method, fixed path, audience, key ID, request timestamp, nonce and SHA-256 of the exact wire bytes. Bound body bytes before parsing, reject unsupported encodings, verify in constant time and enforce a short clock window and replay protection for nonces. A transport retry uses a fresh nonce with identical snapshot bytes. The embedded digest is public and cannot authenticate the sender. Keep keys in managed secrets, avoid request-body logs, rate-limit both operations and expose no arbitrary SQL. Fail closed on missing policy, unavailable authentication or uncertain commit outcome. Retry the same fresh generation safely or build a new full one.

## Future Milo reads

Expose only fixed, parameterized queries against `current_news`. Never fall back to the base table, cached older results or an arbitrary SQL endpoint. The view rechecks expiry, the time-dependent score and approval at query time. It returns nothing without metadata or when the generation is in the future or at least 2,700 seconds old. The worker should report stale or missing synchronization as unavailable, separately from a successful fresh empty result. Check freshness and read the view in one consistent database read context, using a current authoritative replica. Avoid caching past expiry, revocation or the freshness deadline.

```sql
-- Availability. Require exactly one row before interpreting empty results.
SELECT generated_at, record_count FROM news_sync
WHERE singleton = 1 AND protocol = 1
  AND generated_at BETWEEN unixepoch() - 2699 AND unixepoch();

-- Recent news
SELECT id, headline, summary, source, url, verification, changed_at
FROM current_news ORDER BY published DESC, id LIMIT ?;

-- Three-hour briefing, including late approvals, promotions and corrections
SELECT id, headline, category, source, url, verification, update_kind, correction, changed_at
FROM current_news
WHERE changed_at > unixepoch() - 10800 AND changed_at <= unixepoch()
ORDER BY changed_at DESC, id LIMIT ?;

-- Category
SELECT id, headline, source, url, verification, changed_at
FROM current_news WHERE category = ? ORDER BY published DESC, id LIMIT ?;

-- Updates and corrections since a prior briefing
SELECT id, update_kind, correction, headline, related, verification, changed_at
FROM current_news WHERE update_kind IS NOT NULL AND changed_at >= ?
ORDER BY changed_at DESC, id LIMIT ?;
```

Bind bounded limits. Page using the ordering timestamp plus ID or read all 256 rows before marking a briefing window complete. Deduplicate overlapping windows by canonical ID and remember the latest processed `changed_at` per ID. A newer revision can replace a previous item. An explicit correction may also have its own ID and related links. Do not infer factual confirmation from publisher status or report count. If a briefing requires independent verification, none of these stories qualify.

## Resource envelope

These estimates model a hypothetical 15-minute synchronization interval with up to 96 opportunities per day or 2,880 per 30 days. Radar's five-minute bot schedule does not invoke synchronization. The estimates assume one successful snapshot per opportunity and exclude retries, authentication, consumer traffic and provider-specific accounting.

| Synthetic eligible rows | Wire bytes | Local SQLite allocated KiB | Initial changed rows |
| ---: | ---: | ---: | ---: |
| 0 | 155 | 36 | 1 |
| 30 | 19,645 | 48 | 31 |
| 100 | 65,146 | 104 | 101 |
| 256 | 166,702 | 212 | 257 |

Measurements use the short funding fixture in `test_snapshot.py`, Python 3.12.16 and SQLite 3.55.0. At 100 rows this is about 6.25 MB of request bodies daily. The wire ceiling is 48 MiB daily. SQLite page counts depend on row length, indexes and past allocations. They are not D1 billing measurements.

Per refresh expect one metadata lookup, up to N primary-key probes, a membership scan across the current set plus N input IDs and a count check. For a stable 100-row set, budget roughly 9,600 key probes and 9,600 stored membership candidates daily, plus JSON membership work and the count checks. An unchanged newer generation changed one metadata row locally, or 96 logical row changes daily. Five changed stories per refresh would yield about 576 daily row changes including metadata, plus any removals. Exact replays change zero rows. Index work and billable reads/writes may differ. Eight three-hour briefings can scan up to 2,048 eligible rows daily at the 256-record cap before other queries. Measure actual plan limits, quota usage and costs before deployment. No paid capacity or unlimited free quota is assumed.
