<p align="center">
  <a href="https://a36labs.com">
    <img src="https://github.com/A36Labs.png?size=160" width="110" alt="A36 Labs">
  </a>
</p>

<h1 align="center">⚡ A36 Radar</h1>

<p align="center">
  Scheduled global technology and ecosystem intelligence for the A36 Labs community.
</p>

<p align="center">
  <a href="https://github.com/A36Labs/a36-radar/actions/workflows/radar.yml">
    <img src="https://github.com/A36Labs/a36-radar/actions/workflows/radar.yml/badge.svg" alt="Workflow Status">
  </a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/GitHub_Actions-Automated-2088FF?logo=githubactions&logoColor=white" alt="GitHub Actions">
  <a href="https://t.me/A36Labs">
    <img src="https://img.shields.io/badge/Telegram-A36_Labs-26A5E4?logo=telegram&logoColor=white" alt="Telegram">
  </a>
  <img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License">
</p>

---

## About

**A36 Radar** is an open-source news automation system built by [A36 Labs](https://a36labs.com).

Radar ranks recent public RSS and Atom entries and prepares concise Telegram updates. Phase 20.1 adds an offline shared-news reference implementation. Feed availability, terms, service access and workflow action versions still need production review.

No AI API, external server, or Cloudflare deployment is required. The system runs entirely through GitHub Actions.

## Coverage

- 🤖 AI, agents, and frontier technology
- 🚀 Startups, funding, acquisitions, and IPOs
- 🛰️ Venture capital and accelerators
- 🧑‍💻 Open source and developer tools
- ⛓️ Web3, blockchain, and digital assets
- 🛡️ Cybersecurity, cloud, and infrastructure
- 🦾 Robotics, semiconductors, quantum, and space
- 💳 Fintech, payments, and financial infrastructure
- 📈 Public markets and major technology deals
- 🏛️ Technology policy and regulation
- 🏗️ Grants, hackathons, and builder ecosystems

## Offline checks

Use Linux and Python 3.12 with the dependency from requirements.txt installed. The transport uses urllib3 directly for address pinning and bounded reads. The standard library handles restricted UTF-8 XML. Neither feedparser nor requests is required.

```sh
python -m unittest -v
python -m py_compile *.py
bash -n .github/save-state.sh
git diff --check
```

**Running radar.py is an online operation.** Local runs default to dry mode. Dry runs query eligible publishers, simulate both routes and print counts only. They never write state or call Telegram or Gemini.

## Configuration

Export variables explicitly. The application does not load .env. See [.env.example](.env.example). In Actions, use repository Secrets for the three Telegram values below and the optional Gemini key. Use repository variables for other settings.

| Setting | Meaning |
| --- | --- |
| TELEGRAM_BOT_TOKEN | Secret required for live operation |
| TELEGRAM_COMMUNITY_CHAT_ID | Secret numeric supergroup ID for [A36Global](https://t.me/A36Global) |
| TELEGRAM_CHANNEL_CHAT_ID | Secret numeric channel ID for [A36Labs](https://t.me/A36Labs) |
| TELEGRAM_COMMUNITY_ENABLED, TELEGRAM_CHANNEL_ENABLED | Independent boolean switches, both default false. Live operation needs at least one enabled, with distinct valid IDs when both enabled |
| TELEGRAM_TOPIC_ID | Community Radar topic, default 2973. Channel messages omit the thread field |
| MAX_POSTS_PER_RUN | 1–10 distinct stories, default 3. Each can go to both destinations |
| CHANNEL_THRESHOLD | Minimum importance for official channel, default 65 out of 100 |
| RSS_USER_AGENT | Optional public ASCII identification starting with A36Radar |
| RADAR_LIVE | Actions only. Scheduled job gated off until explicitly true. Manual dispatch also defaults to dry |
| DRY_RUN | Local default true. Actions computes it from the live gate and dispatch input |
| GEMINI_ENABLED, GEMINI_MODEL, GEMINI_API_KEY, GEMINI_BUDGET | Off by default. Requires a reviewed model name, secret key and eligible source. Limit 0–5 calls per run, default 1 when enabled |

Review bot permissions and numeric IDs independently before activation. Old TELEGRAM_CHAT_ID, discussion settings, unpinning and FORCE_POST are retired. There is no automatic mapping from the old chat ID. Sends are silent with link previews disabled.

## Discovery and editorial decisions

Edit [sources.json](sources.json) to configure unique HTTPS feed URLs, names, category hints from editorial.py, priority (1–10), trust (primary or journalism), initial minutes (5–60) and optional enabled flag. An optional parent domain limits permitted publisher links to that domain and its subdomains. By default the feed host without www is used. Trust describes provenance only.

All endpoints are unverified and unapproved. Discovery and dry evaluation accept enabled sources. Live selection checks every story against the current registry, including previously stored stories. The enabled source must match the feed URL, name and publisher domain and have both `verified` and `publication_approved` explicitly set to JSON true. Only an authorized reviewer should change these flags after verifying feed identity, publisher terms and syndication rights. Revoking either flag blocks subsequent live selections. Neither flag verifies the facts in an article.

Google News searches were removed to avoid overlapping indirect links. Ars Technica and The Hacker News via feed hosts are paused pending direct URL checks, and Cointelegraph is paused for editorial review. Added candidate feeds include OpenAI, MIT News, Ethereum Foundation, Stripe, ECB and Cloudflare. The two TechCrunch categories share a host delay.

- Cache robots rules for six hours and defer on denial or unavailable policy except missing files. Combine repeated A36Radar groups, falling back to wildcard groups. The most specific matching path wins, with denial on equal conflicts. Publisher delays use the strictest matching interval. Unsupported policies can overblock. Disable sources with incompatible policies. No article scraping, paywall access or full-text reproduction.
- Pin public DNS answers for TLS, reject redirects and compressed responses, limit feed bodies to 1.5 MB, robots to 128 KB and API replies to 64 KiB. Publisher links are domain checked but never fetched or followed. Downstream redirects in a reader's browser cannot be verified here.
- Poll up to 35 entries per feed. Advance faster on newer qualifying publication times and slow down on idle/304 responses. Persist ETag, Last-Modified, next poll, last success and consecutive failures. Failures back off from 5 to 60 minutes. Retry-After and publisher delays may extend this. Failures are isolated per feed.
- Require timezone-aware publication dates within 14 hours and at most five minutes ahead. An updated timestamp alone is insufficient. Reject malformed XML, DTDs, promotional language and obvious instruction injection. Use the headline and at most one short feed excerpt. Context can be absent.
- Rank by priority, category signals, primary provenance, major events, freshness and recent source/category rotation. The community receives qualified stories in ranked batches without an hourly cooldown. The channel uses importance before freshness. A backlog can expire before delivery.
- Compare historical hashes, normalized URLs, similar headlines and explicit company/round details. An approved duplicate can replace unapproved editorial material before any delivery activity. The story keeps its ID, discovery time, aliases and prior attribution in `previous_sources`. Any delivery status or receipt locks the source. Keep distinct stages separate. Link differing amounts as related coverage without asserting a correction. Compare nominal amounts with decimal scaling within a currency, without exchange rates. Only explicit update language produces an update label. Financing context is required for lead investors. Conservative exclusions for charity, debt, revenue and contracts can miss mixed-purpose stories. These are heuristics. Similar events can merge, paraphrases can escape matching and changed publication dates can disguise old material. Only explicit facts are extracted. A bare dollar sign leaves the currency code unknown. Large rounds use nominal amounts without exchange-rate conversion.
- Multiple outlets can syndicate the same report. Automated verification labels are single-source or multiple reports with independence unknown. Only a separate human review can establish independent confirmation. Source trust never certifies a claim.
- Gemini receives only a selected public headline and excerpt from a feed approved for publication and explicitly marked public_editorial. None currently qualify. No community input, Telegram data or user profiles enter the pipeline. Contact-like inputs are excluded. The only accepted editorial decision is a boolean to keep or omit the existing excerpt. Generated facts never enter a message. Errors fall back to deterministic formatting.

## State and incident recovery

Use one authoritative checkout and writer. Linux file locking covers concurrent local runs on the same file. Actions serializes the default branch and checks out its latest state. Never run independent live copies against the same destinations.

The first non-dry save upgrades legacy seen lists or maps in memory to schema 2. Legacy keys remain protected. A same-directory temporary file is flushed and atomically replaced. Missing or unreadable state stops the run. Restore a reviewed last good copy and reconcile any subsequent deliveries before resuming. Do not initialize empty history.

Schema 2 remains compatible with version 1 stories and their existing string-valued delivery maps. A new optional `receipts` map records each successful destination's positive Telegram `message_id` and local acknowledgement time `sent_at` in UTC epoch seconds. Historical sent statuses without receipts remain final. No historical receipts are inferred. Malformed success responses are held as ambiguous.

Each story has a separate delivery map. Missing or pending entries can be selected while fresh. Actions pushes reserved entries before sending, then checkpoints local results after each attempt and pushes final state even on partial failure. Only changed state is committed. A push conflict stops the job without automatic conflict resolution. A successful destination stays sent. A successful receipt must match the requested chat and topic. A confirmed 429 with a matching error code and valid retry interval pauses both routes and leaves unsent work pending. Matching 400, 401, 403 and 404 rejections become failed. Inconsistent or incomplete evidence stays ambiguous. Timeouts, uncertain responses and interrupted reservations remain held.

**Manual recovery** requires checking the destination history for the story link and time before editing a held status. Mark confirmed posts sent. Only restore pending when non-delivery is established and the underlying problem is fixed. Inspect failed pushes and held rows promptly. Exactly-once delivery cannot be guaranteed across Git and Telegram. Holds favor missed messages over duplicates.

### Duplicate ownership and legacy financing rounds

Each canonical story can retain up to 64 alternate report fingerprints (`alias_ids`) and 64 alternate URLs (`aliases`). Public `related` links remain capped at six. Reprocessing a seen fingerprint requires a unique active owner, a duplicate match and current publisher approval to promote it. Earlier records can use an explicitly stored, unique URL alias as fallback evidence. A public related link alone cannot establish ownership. Promotion preserves the canonical ID, discovery time and fingerprint timestamps. Prior publisher records stay in `previous_sources` with a limit of 64. A full history blocks further promotions that would discard attribution. Any delivery activity or receipt locks promotion.

Retained alias fingerprints stay protected from pruning with their active story and any subsequent archive hold. Once an ordinary story expires, its fingerprints follow the rolling seen-history policy. At capacity, further duplicates remain seen without displacing existing owners. Orphaned, conflicting and overflow fingerprints stay suppressed while retained. If an older run discarded the association, Radar cannot reconstruct it safely from a similar headline. The rolling history cannot guarantee suppression after an unprotected fingerprint is pruned.

Legacy fingerprints discard single-letter tokens. For a collision, Radar requires exactly one distinct historical title that recreates the legacy hash using the candidate URL. Both titles must identify the same company and one explicit Series letter each. The titles must otherwise match ignoring case. Only a different letter allows the candidate through the legacy check. Exact replays, missing evidence and conflicting titles stay suppressed. The old title list has no per-title URL mapping, so legitimate rounds can be missed. Explicit corrections with their own fingerprints retain the normal correction handling.

### Reconciliation retention

Ordinary records expire after seven days from discovery. A reserved, ambiguous or failed destination keeps the entire story for 30 days from discovery. It then moves into the schema 2 `archive` map keyed by story ID, retaining its headline, URL, aliases if available, discovery and archive times, statuses and any receipts. Archived rows never enter selection or briefing exports. Their fingerprints, URLs and exact headlines remain protected. Current and archived holds are reported by destination and status without message bodies, credentials or chat IDs.

Archive capacity is 500 stories. It never evicts unresolved rows. At capacity an operator warning appears and overflow stays in the active store, whose 1,200-row limit can eventually stop intake. Review state and destination history, resolve outstanding outcomes and retain an authorized recovery copy before manually retiring reconciled archive rows. Keep the seen fingerprints. Never restore archived entries to the send queue.

### Shared news and the Milo read contract

See [the Phase 20.1 synchronization contract](SHARED_NEWS.md) for the standalone snapshot builder, SQLite migration, read-time eligibility rules and future authenticated Worker requirements. The scheduled pipeline does not invoke synchronization. There is no hosted database or endpoint.

The existing local discovery export remains available.

```python
from time import time
from radar import registry
from storage import load_state, qualified_since

now = int(time())
rows = qualified_since(load_state(), now - 10800, now=now, sources=list(registry()), limit=100)
```

Supply UTC epoch seconds for `now`. Export version 2 returns active discoveries in the inclusive interval from `since` through `now`, newest first with ID as a stable tie breaker. Default limit 100, allowed range 1–200. A full result can be truncated. Deduplicate overlapping three-hour windows by ID. This is a discovery window, so later approval of an older story requires rereading its discovery window.

- Public fields include version, id, headline, summary, category, source, url, published, discovered, company, amount, currency, stage, investors, related (up to six URLs), importance, verification and update. Unknown financial facts stay null.
- `approved` reflects current publisher permission. An absent registry fails closed. `stale` reflects the publication-time window and `expires_at` marks the 14-hour cutoff. `publication_eligible` requires approval, freshness and current score of at least 34. It describes editorial eligibility only. Telegram route thresholds, send history and holds remain private.
- `correction` marks explicit corrections. `update` and `related` describe other developments and linked reporting. `independently_verified` is always false in this phase because no independent fact-checking process exists. A consumer requiring verified facts must exclude these rows.
- The export uses an explicit field list, omits feed configuration, transport data and receipts, strips URL queries and fragments and redacts common contact patterns in excerpts and titles. Query-dependent links may lose context. No shared database, endpoint or Milo job is provisioned.

## Scheduling and costs

The workflow targets Python 3.12. Checkout and Python setup use fixed commit references pending online validation. Syntax checks and the offline suite run before the Radar step. Workflow permissions default to read. The publishing job requests contents write for the two state checkpoints. Dry runs disable persisted checkout credentials and withhold Telegram and Gemini secrets. The job timeout is 12 minutes with a 10-minute Radar step limit to leave time for the final checkpoint. A runner loss can still leave reservations requiring reconciliation.

The existing UTC cron remains at minutes 7, 22, 37 and 52. Actions is best effort. A five-minute polling interval cannot overcome a fifteen-minute scheduler or queue delays. No higher-frequency schedule is enabled.

At 96 scheduled opportunities per day, a 30-day month has 2,880 opportunities. At one billed minute each that would be 2,880 minutes. For a constrained free allocation start with hourly runs (720 opportunities per 30 days) or retain the current cadence only if actual runner usage and available allowance permit. Check repository billing, action versions, provider limits and spending controls before activation. No free quota is assumed.

The registry currently has 18 enabled feeds. A cold pass can require up to 36 HTTP requests before delivery, with up to 27 MB of feed bodies. Warm passes skip deferred sources and reuse validators. Discovery stops starting new feeds after seven minutes. The default batch permits six Telegram calls and zero model calls. Spacing adds about 16 seconds for six sends. Gemini budgets are per execution and do not guarantee zero cost. Leave it disabled for free-only use.

Ordinary structured stories expire after seven days, with separate hold retention as documented above. New fingerprints are pruned around 9,000 while protecting active, archived and legacy keys and retained alias fingerprints. Protected records can take the total above 9,000. Host policy and health changes can still produce a state commit on each polling run, plus a reservation commit on sending runs. Git history continues growing. The JSON store and pairwise clustering suit modest volumes only.
