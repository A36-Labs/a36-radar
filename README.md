<p align="center">
  <a href="https://a36labs.com">
    <img src="https://github.com/A36Labs.png?size=160" width="110" alt="A36 Labs">
  </a>
</p>

<h1 align="center">⚡ A36 Radar</h1>

<p align="center">
  Global technology and ecosystem intelligence for the A36 Labs community.
</p>

<p align="center">
  <a href="https://github.com/A36-Labs/a36-radar/actions/workflows/radar.yml">
    <img src="https://github.com/A36-Labs/a36-radar/actions/workflows/radar.yml/badge.svg" alt="Workflow Status">
  </a>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/GitHub_Actions-Paused-2088FF?logo=githubactions&logoColor=white" alt="GitHub Actions">
  <a href="https://t.me/A36Labs">
    <img src="https://img.shields.io/badge/Telegram-A36_Labs-26A5E4?logo=telegram&logoColor=white" alt="Telegram">
  </a>
  <img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License">
</p>

---

## About

**A36 Radar** is an open-source news automation system built by [A36 Labs](https://a36labs.com).

Radar ranks recent public RSS and Atom entries and prepares concise updates for Telegram and optionally Discord. It also includes an authenticated shared-news pipeline (`news-worker/` and `news-reader/`) so A36 Milo can read approved stories without duplicating Radar's editorial rules.

Radar prefers valid per-article cleared copy. NCSC UK (Crown material, OGL v3) and NASA News (factual first-party news) have scoped approval for that mode. The separate, default-off headline + link mode can use any enabled source for the Telegram community Radar topic, @A36Labs and Discord #radar through the existing destination switches.

No AI API is required. The core Radar job can run through GitHub Actions; the shared-news Workers are optional and must be deployed separately with their own isolated bindings.

## Quick start for developers

Fork the repository, then run the offline checks. They need no Telegram token, Discord webhook URL or other secret:

```sh
git clone https://github.com/<your-account>/a36-radar.git
cd a36-radar
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python -m py_compile *.py
git diff --check
```

Node checks for the shared-news components:

```sh
node --test news-worker/test/ingest.test.mjs
node --test news-reader/*.test.mjs
```

Never commit a real `.env`, `.dev.vars`, Telegram token, Discord webhook URL, API key, chat ID or other credential. Copy variable names from `.env.example` into your own secret store and keep live switches off while developing. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).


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

**Running radar.py is an online operation.** Local runs default to dry mode. Dry runs query eligible publishers, simulate enabled destinations and print counts only. They never write state or call Telegram, Discord or Gemini.

## Configuration

Export variables explicitly. The application does not load .env. See [.env.example](.env.example). In Actions, use repository Secrets for Telegram credentials and the Discord webhook URL. Leave Gemini disconnected. Use repository variables for other settings.

| Setting | Meaning |
| --- | --- |
| TELEGRAM_BOT_TOKEN | Secret required when any Telegram destination is enabled on a live run |
| TELEGRAM_COMMUNITY_CHAT_ID | Secret numeric supergroup ID for [A36Global](https://t.me/A36Global) |
| TELEGRAM_CHANNEL_CHAT_ID | Secret numeric channel ID for [A36Labs](https://t.me/A36Labs) |
| TELEGRAM_COMMUNITY_ENABLED, TELEGRAM_CHANNEL_ENABLED | Independent boolean switches, both default false. Use distinct valid chat IDs when both Telegram destinations are enabled |
| TELEGRAM_TOPIC_ID | Community Radar topic, default 2973. Channel messages omit the thread field |
| DISCORD_ENABLED | Independent boolean switch, default false. In Actions use the repository variable of the same name |
| DISCORD_WEBHOOK_URL | Secret Discord channel webhook URL, required only for enabled live Discord delivery |
| MAX_POSTS_PER_RUN | 1–10 distinct stories, default 3. Each can go to up to three enabled destinations |
| MAX_FEEDS_PER_RUN | 1–30 due feeds, default 24. An explicit value overrides the default |
| HEADLINE_LINK_ENABLED | Boolean, default false. Enables the headline + link fallback on enabled bot destinations |
| RSS_USER_AGENT | Optional public ASCII identification starting with A36Radar |
| RADAR_LIVE | Actions live-send gate. Manual dispatch defaults to dry |
| RADAR_SCHEDULE_ENABLED | Actions schedule gate. Scheduled jobs require both this and RADAR_LIVE |
| DRY_RUN | Local default true. Actions computes it from the live gate and dispatch input |
| GEMINI_ENABLED, GEMINI_MODEL, GEMINI_API_KEY, GEMINI_BUDGET | Disabled. Actions forces zero budget and supplies no key. Keep local settings disabled |

Review bot permissions and numeric IDs independently before activation. Old TELEGRAM_CHAT_ID, discussion settings, unpinning and FORCE_POST are retired. There is no automatic mapping from the old chat ID. Telegram sends are silent with link previews disabled.

For Discord, create or select the intended server channel and create an incoming webhook under that channel's Integrations settings. Save the canonical `https://discord.com/api/webhooks/<id>/<token>` URL as the `DISCORD_WEBHOOK_URL` repository Secret or provision it through your local secret store. Never share the URL, including in a ticket, screenshot or log. Keep `DISCORD_ENABLED` and the Actions live gate `RADAR_LIVE` off until explicitly authorized. An enabled Discord webhook can run without Telegram configuration. Live runs require at least one enabled destination.

## Discovery and editorial decisions

Edit [sources.json](sources.json) to configure unique HTTPS feed URLs, names, category hints from editorial.py, priority (1–10), trust (primary or journalism), initial minutes (5–60) and optional enabled flag. An optional parent domain limits permitted publisher links to that domain and its subdomains. By default the feed host without www is used. Trust describes provenance only.

The registry has 91 sources, with 70 enabled for discovery and 21 paused. Discovery and both bot modes require an enabled source. Selection checks the current feed URL, name and publisher domain for every story, including previously stored stories. The cleared-copy mode also requires `verified` and `publication_approved` to be explicitly true and the exact article clearance to be valid. Only an authorized reviewer should change those flags after verifying feed identity, publisher terms and syndication rights. See the [historical feed checks and rights review](FEEDS.md).

Google News searches were removed to avoid overlapping indirect links. Ars Technica and The Hacker News via feed hosts are paused pending direct URL checks, and Cointelegraph is paused for editorial review. Added candidate feeds include OpenAI, MIT News, Ethereum Foundation, Stripe, ECB and Cloudflare. The two TechCrunch categories share a host delay.

- Cache robots rules for six hours and defer on denial or unavailable policy except missing files. Combine repeated A36Radar groups, falling back to wildcard groups. The most specific matching path wins, with denial on equal conflicts. Publisher delays use the strictest matching interval. Unsupported policies can overblock. Disable sources with incompatible policies. No article scraping, paywall access or full-text reproduction.
- Pin public DNS answers for TLS, reject redirects and compressed responses, limit feed bodies to 1.5 MB, robots to 128 KB and API replies to 64 KiB. Publisher links are domain checked but never fetched or followed. Downstream redirects in a reader's browser cannot be verified here.
- Poll up to 35 entries per feed. Advance faster on newer qualifying publication times and slow down on idle/304 responses. Persist ETag, Last-Modified, next poll, last success and consecutive failures. Failures back off from 5 to 60 minutes. Retry-After and publisher delays may extend this. Failures are isolated per feed.
- Ordinary news requires timezone-aware publication dates within 14 hours and at most five minutes ahead. An updated timestamp alone is insufficient. Reject malformed XML, DTDs, promotional language and obvious instruction injection. Use the headline and at most one short feed excerpt. Context can be absent.
- For primary sources only, one explicit date in the headline or retained excerpt can extend eligibility. Use a label below followed by an ISO timestamp with timezone, for example `Hackathon starts: 2027-01-12T10:00Z`. The defaults below cap both post age and lead time from publication. Eligibility ends at the target instant or when the age cap is exceeded. Undated items receive no extension. All cleared-copy signal, safety, approval and scoring gates still apply. Shared news for Milo retains its 14-hour ceiling.

| Label | Maximum age | Maximum lead |
| --- | ---: | ---: |
| Event starts | 3 days | 30 days |
| Hackathon starts | 5 days | 60 days |
| Residency starts | 7 days | 90 days |
| Application deadline | 2 days | 30 days |

- Rank by priority, category signals, primary provenance, major events, freshness and recent source/category rotation. The Telegram routes and Discord use the same ranked selection and editorial floor of 34. Route switches, cooldowns, delivery holds and receipts remain independent. A backlog can expire before delivery.
- Compare historical hashes, normalized URLs, similar headlines and explicit company/round details. An approved duplicate can replace unapproved editorial material before any delivery activity. The story keeps its ID, discovery time, aliases and prior attribution in `previous_sources`. Any delivery status or receipt locks the source. Keep distinct stages separate. Link differing amounts as related coverage without asserting a correction. Compare nominal amounts with decimal scaling within a currency, without exchange rates. Only explicit update language produces an update label. Financing context is required for lead investors. Conservative exclusions for charity, debt, revenue and contracts can miss mixed-purpose stories. These are heuristics. Similar events can merge, paraphrases can escape matching and changed publication dates can disguise old material. Only explicit facts are extracted. A bare dollar sign leaves the currency code unknown. Large rounds use nominal amounts without exchange-rate conversion.
- Multiple outlets can syndicate the same report. Automated verification labels are single-source or multiple reports with independence unknown. Only a separate human review can establish independent confirmation. Source trust never certifies a claim.
- Gemini stays disabled.

### Headline + link posts

When this fallback is enabled, eligible bot posts contain only the category, feed headline, source name, UTC publication time and original publisher link after URL canonicalization. Discovery requires a valid publication date. Feed excerpts can inform editorial scoring and deduplication, but the post excludes summaries, body text, images, bylines and related links. Telegram disables link previews and Discord suppresses embeds. The mode grants no rights to reuse publisher copy or media. Publisher access rules and source pauses still apply. Shared-news exports remain clearance-gated.

The fallback accepts posts up to 60 minutes old, with the existing five-minute tolerance for publisher clocks ahead. On the first enabled run, it excludes publication times earlier than five minutes before the run began. Live state records that cutoff. A live run with the gate off clears it, so the next enabled run starts with a fresh cutoff. Dry runs simulate selection without writing state. Copies with valid clearance take precedence for the same story. Both modes use the same deduplication history, destination holds and batch cap.

### Per-article clearance

The current Federal Reserve rate-decision path renders a fixed template from verified numeric facts. The `reviewed-copy` type supports scoped first-party articles listed in the [approval proposal](APPROVAL_PROPOSAL.md). NCSC UK and NASA News articles were cleared and live-tested on Telegram and Discord on 2026-12-17. Discord delivery is implemented in `discord_delivery.py`, uses the same publication checks as Telegram and is off by default through `DISCORD_ENABLED`. Rust Blog remains held pending support for required MIT notices.

A reviewed-copy record binds the canonical story ID, exact feed-content digest and canonical URL to a current review with a bounded expiry. It also requires separately written headline and summary, author, publisher, approved rights, a licence link where required, and a plain-text description of changes. Radar formats the notice and required link itself. Feed prose, investor data, related material and logos stay outside the rendered copy. Each destination rechecks the current registry and exact prepared copy immediately before sending.

Text-only is the default. A reviewed-copy record can include both `image_url` and `image_credit` when the reviewer has separately cleared the exact image and its credit. Use a remote HTTPS image on the publisher's domain without fragments or credential query parameters. The destination fetches the remote image from its URL. Telegram requires a full caption within 1,024 characters. Discord includes the credit in the message and uses a remote image embed, with a 2,000-character text limit. An over-limit message is skipped for that destination. Shared news remains text-only.

Apply migration `0004_review_expiry.sql` after the existing shared-store migrations before using the updated writer and reader. It preserves the existing row format and legacy 14-hour ceiling and allows reviewed copy to expire earlier. A consumer must preserve the canonical link, attribution, licence and change notice and respect the earlier expiry before it can receive approved material.

## State and incident recovery

Use one authoritative checkout and writer. Linux file locking covers concurrent local runs on the same file. Actions serializes the default branch and checks out its latest state. Never run independent live copies against the same destinations.

The first non-dry save upgrades legacy seen lists or maps in memory to schema 2. Legacy keys remain protected. A same-directory temporary file is flushed and atomically replaced. Missing or unreadable state stops the run. Restore a reviewed last good copy and reconcile any subsequent deliveries before resuming. Do not initialize empty history.

Schema 2 remains compatible with version 1 stories and their existing string-valued delivery maps. The optional `receipts` map records each successful destination's `message_id` and local acknowledgement time `sent_at` in UTC epoch seconds. Discord receipts also record the returned `channel_id`. Historical sent statuses without receipts remain final. No historical receipts are inferred. Malformed success responses are held as ambiguous.

Each story has a separate delivery map. Missing or pending entries can be selected while fresh. Actions pushes reserved entries before sending, then checkpoints local results after each attempt and pushes final state even on partial failure. Only changed state is committed. A push conflict stops the job without automatic conflict resolution. A successful destination stays sent. Telegram receipts must match the requested chat and topic. Discord requests a response with `wait=true` and requires valid message and channel IDs tied to the configured webhook ID. A confirmed 429 with a valid retry interval pauses the affected provider's routes and leaves unsent work pending. Matching 400, 401, 403 and 404 rejections become failed. Inconsistent or incomplete evidence stays ambiguous. Timeouts, uncertain responses and interrupted reservations remain held.

**Manual recovery** requires checking the destination history for the story link and time before editing a held status. Mark confirmed posts sent. Only restore pending when non-delivery is established and the underlying problem is fixed. Inspect failed pushes and held rows promptly. Exactly-once delivery cannot be guaranteed across Git and external destinations. Holds favor missed messages over duplicates.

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
- `approved` reflects current publisher permission. An absent registry fails closed. `stale` reflects the publication-time window and `expires_at` marks the 14-hour cutoff or the earlier reviewed-copy expiry. `publication_eligible` requires approval, freshness and current score of at least 34. It describes editorial eligibility only. Telegram route thresholds, send history and holds remain private.
- `correction` marks explicit corrections. `update` and `related` describe other developments and linked reporting. `independently_verified` is always false in this phase because no independent fact-checking process exists. A consumer requiring verified facts must exclude these rows.
- The export uses an explicit field list, omits feed configuration, transport data and receipts, strips URL queries and fragments and redacts common contact patterns in excerpts and titles. Query-dependent links may lose context. No shared database, endpoint or Milo job is provisioned.

## Scheduling and costs

The workflow targets Python 3.12. Checkout and Python setup use fixed commit references pending online validation. Syntax checks and the offline suite run before the Radar step. Workflow permissions default to read. The publishing job requests contents write for the two state checkpoints. Dry runs disable persisted checkout credentials and withhold delivery credentials. The job timeout is 12 minutes with a 10-minute Radar step limit to leave time for the final checkpoint. A runner loss can still leave reservations requiring reconciliation.

The workflow defines the UTC cron `2-57/5 * * * *`, up to 288 scheduled starts per day. Scheduled jobs require `RADAR_SCHEDULE_ENABLED` and `RADAR_LIVE`. Queue delays and concurrency can reduce frequency. The job requires a public repository and runs on its default branch using a standard GitHub-hosted runner. No paid services or model requests are required.

The oldest due feeds go first regardless of clearance status. The 24-feed default gives 70 enabled feeds a nominal cold pass in three scheduled runs. Most feeds start with 30-minute intervals, and their adaptive health, publisher delays and backoff determine when each becomes due. The three-minute discovery budget and Actions queue delays can lengthen the rotation. A full cold batch allows up to 24 robots requests, 24 feed requests, 36 MB of feed bodies and 840 entries before filtering. Live health updates rotate sources between runs. Stateless dry runs may repeat the same batch. The default three-story batch allows at most six Telegram calls and three Discord calls.

Ordinary structured stories expire after seven days, with separate hold retention as documented above. New fingerprints are pruned around 9,000 while protecting active, archived and legacy keys and retained alias fingerprints. Protected records can take the total above 9,000. Host policy and health changes can still produce a state commit on each polling run, plus a reservation commit on sending runs. Git history continues growing. The JSON store and pairwise clustering suit modest volumes only.


## Contributing and security

Contributions are welcome by fork and pull request. Read [CONTRIBUTING.md](CONTRIBUTING.md) before changing editorial, clearance, delivery or state-recovery behaviour. Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md); never post a secret or token in an issue or pull request.

## Licence

MIT. See [LICENSE](LICENSE).
