# Radar publisher acceptance proposal

Local review dated 2026-12-16 against e047a80 and the existing discovery changes. No release flags are set. This is a shortlist for individually reviewed original reporting, never a feed-wide allowlist.

## Coverage

Eleven feeds across seven of the eleven registry hints pass both the historical discovery check and the scoped rights review. Coverage measures eligibility, not volume. The [publisher register](FEEDS.md) controls exclusions. SEC releases have a conditional reuse path but failed discovery access checks. Keep them paused.

| Registry category | Candidates |
| --- | --- |
| AI & Agents | No eligible feed |
| Builder Ecosystem | Open Knowledge Foundation, Wikimedia Diff |
| Cybersecurity & Cloud | NCSC UK |
| Fintech & Payments | No eligible feed |
| Frontier Tech | NASA News |
| Markets, IPOs & M&A | ECB, Federal Reserve |
| Open Source & DevTools | Stack Overflow Blog, Rust Blog, Go Blog |
| Policy & Regulation | European Digital Rights |
| Startups & Funding | No eligible feed |
| VC & Accelerators | No eligible feed |
| Web3 & Digital Assets | Bitcoin Optech |

## Release order

1. Begin with one Board-authored Federal Reserve announcement. Check rights, factual accuracy, time and final article URL. Next consider unsigned ECB releases, factual NASA news and original Bitcoin Optech newsletters under their respective exclusions.
2. Add UK NCSC Crown text with [OGL v3](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Add Go, Open Knowledge Foundation and European Digital Rights with [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Include authors, publisher, direct article and license links and an explicit change notice.
3. Add only marked Stack Overflow and covered Wikimedia Diff articles under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Preserve attribution, credit modifications and apply the same license to adaptations. Add Rust posts only after supporting required MIT notices for covered material.
4. Exclude unsigned provenance, third-party material, syndicated copies, opinion presented as fact, logos, media, paywalled links and ambiguous rights. No article scraping. If the publisher link cannot be verified as canonical, hold the item. Reject an entire item when a destination cannot carry the required notices.

## Original copy examples for offline evaluation

These are historical examples. Neither is fresh or eligible to send. Both Telegram routes must use the same accepted text. The Milo bullet must retain the facts, attribution and URL.

- On 18 September 2024, the FOMC reduced its target range by 50 basis points, bringing it to 4.75% to 5%. [Board of Governors of the Federal Reserve System](https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm). Original Radar summary.
- Go 1.22 lets HTTP handlers match requests by method and capture wildcard segments in a route. [Eli Bendersky for the Go team](https://go.dev/blog/go1.22), 6 February 2024. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Radar condensed the release announcement.

## Activation holds

- Radar currently constructs messages from the feed headline and excerpt. Gemini is off and cannot supply original writing. The shared snapshot also carries the source headline and summary. Changing publisher flags alone could expose existing articles. Do not flip them.
- Next implement a local review record keyed by stable story ID and content digest. Require original headline and factual summary, source and author, item rights, necessary notice, verified canonical URL and expiry. Recheck against the current registry and final copy before reservation and snapshot export. Block missing records, changed content, revoked rights, duplicate aliases and expired items. Keep original IDs, receipt maps, editorial score and the 14-hour shared limit. This proposed control is not implemented here.
- Validate one new Board item offline across both delivery routes and Milo before any live authorization. Keep all publication flags off outside disposable tests. Keep any receiver policy synchronized with the producer. No publisher API or paid service is required.

## Compatibility and operational checks

- Offline routing uses the owner-specified community and channel IDs with synthetic credentials. Topic 2973 applies only to the community. Eligibility is identical and destination receipts and holds are independent. Production secret bindings and channel permissions were not probed. Community canary success is owner-reported.
- The full registry must pass both snapshot and worker checks even with zero approved items. The Google Open Source feed selector is recognized only for its exact registry URL. Article queries remain disallowed. No routes, schema or shared reader fields changed.
- Milo checks three-hour slots from its hourly trigger, with read and briefing flags, reader binding, KV reservation and Telegram confirmation required. Local integration uses disposable bindings. Live synchronization, reader bindings and receipt are unverified. The shared v2 record remains transport-neutral for future Discord work. No Discord sender is configured here.
- The public-repository five-minute cron remains commented. The only trigger is manual dispatch. Schedule and live gates remain separate. Gemini has zero workflow budget. Never infer production readiness from an offline pass.

## Implemented clearance boundary
The initial implementation supports reviewed Federal Reserve rate decisions only. Each record in article_clearances is bound to the original ID, content digest, canonical Board URL, review timestamp and expiry. Numeric facts are basis points, including lower_percent and upper_percent. Only explicit Board-original public-domain rights are supported. Original text is generated from a fixed rate-decision template, with mandatory attribution. Descriptions, original headlines, investor fields and related material are suppressed. Missing or changed clearances cannot select or export.
The September 2024 example passes at its historical clock only. No current item has been cleared. Broader old tests need adaptation to the new mandatory clearance contract. Remaining categories without cleared sources include AI, startups, VC and fintech.
