# Radar publisher acceptance proposal

The shortlist comes from the 2026-12-16 local review against e047a80 and the existing discovery changes. The current registry has 91 sources, with 70 enabled for discovery and 21 paused. Only NCSC UK (Crown material under OGL v3) and NASA News (factual first-party news) are publication-approved within their scoped rights. Articles from both sources were cleared and live-tested on Telegram and Discord on 2026-12-17. The shortlist below governs cleared copy. A separate default-off bot mode, `HEADLINE_LINK_ENABLED`, uses only category, headline, source, publication time and canonical link for enabled sources. It confers no permission to republish article copy or media and does not apply to shared news.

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

## Original proposed release order

1. Begin with one Board-authored Federal Reserve announcement. Check rights, factual accuracy, time and final article URL. Next consider unsigned ECB releases, factual NASA news and original Bitcoin Optech newsletters under their respective exclusions.
2. Add UK NCSC Crown text with [OGL v3](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). Add Go, Open Knowledge Foundation and European Digital Rights with [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Include authors, publisher, direct article and license links and an explicit change notice.
3. Add only marked Stack Overflow and covered Wikimedia Diff articles under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Preserve attribution, credit modifications and apply the same license to adaptations. Add Rust posts only after supporting required MIT notices for covered material.
4. Exclude unsigned provenance, third-party material, syndicated copies, opinion presented as fact, logos, uncleared media, paywalled links and ambiguous rights. No article scraping. If the publisher link cannot be verified as canonical, hold the item. Reject an entire item when a destination cannot carry the required notices.

## Original copy examples for offline evaluation

These are historical examples. Neither is fresh or eligible to send. Both Telegram routes must use the same accepted text. The Milo bullet must retain the facts, attribution and URL.

- On 18 September 2024, the FOMC reduced its target range by 50 basis points, bringing it to 4.75% to 5%. [Board of Governors of the Federal Reserve System](https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm). Original Radar summary.
- Go 1.22 lets HTTP handlers match requests by method and capture wildcard segments in a route. [Eli Bendersky for the Go team](https://go.dev/blog/go1.22), 6 February 2024. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Radar condensed the release announcement.

## Activation holds

- Every cleared-copy post needs its own reviewed clearance record before sending, including articles from NCSC UK and NASA News. The current record must match the exact canonical story and original feed-content digest. All other candidates still require source approval and item review for cleared copy. Rust Blog remains held pending support for required MIT notices.
- Follow all [publisher exclusions](FEEDS.md). An item review must establish original Radar wording, factual accuracy, first-party provenance and applicable rights. Reject ambiguous provenance, third-party material, syndication, excluded formats, and any destination that cannot preserve the required notices.
- Validate a disposable fixture on each intended destination before activation. Keep receiver policy synchronized with the producer and apply the shared-store migration in order. Verify that clients accept shorter expiries and retain attribution, links and share-alike notices.

## Compatibility and operational checks

- Offline routing uses the owner-specified community and channel IDs with synthetic credentials. Topic 2973 applies only to the community. Eligibility is identical and destination receipts and holds are independent. Production secret bindings and channel permissions were not probed. Community canary success is owner-reported.
- The full registry must pass both snapshot and worker checks even with zero approved items. The Google Open Source feed selector is recognized only for its exact registry URL. Article queries remain disallowed. Wire fields stay the same. Shared storage supports a shorter review expiry through migration 0004.
- Milo checks three-hour slots from its hourly trigger, with read and briefing flags, reader binding, KV reservation and Telegram confirmation required. Local integration uses disposable bindings. Live synchronization, reader bindings and receipt are unverified. The shared v2 record remains transport-neutral.
- Radar implements Discord delivery in `discord_delivery.py` with the same mode checks as Telegram. `DISCORD_ENABLED` defaults to off.
- The public-repository workflow defines a five-minute cron gated by `RADAR_SCHEDULE_ENABLED` and `RADAR_LIVE`. Manual dispatch defaults to dry. Gemini has zero workflow budget.

## Implemented clearance types

The existing Federal Reserve rate-decision record retains the fixed numeric template, Board attribution, and explicit Board-original public-domain scope. For other supported material, `type: reviewed-copy` requires the story ID as both map key and `story_id`, along with `digest`, `canonical_url`, `reviewed`, UTC-second `reviewed_at` and `expires_at`, `rights`, `author`, `publisher`, `original_headline`, `original_summary` and `change_notice`. The licence URL must exactly match the policy where required. Otherwise omit it or use null. Author and publisher are mandatory. For an unsigned ECB release use ECB as the institutional author.

| Candidate | Exact `rights` | Scope for item review |
| --- | --- | --- |
| Open Knowledge Foundation | `cc-by-4.0` | Covered blog text; exclude externally licensed reports. |
| Wikimedia Diff | `cc-by-sa-4.0` | Covered Diff text only; exclude exceptions and media. The generated notice licenses Radar's adaptation under CC BY-SA 4.0. |
| NCSC UK | `crown-ogl-3.0` | Crown text only; exclude third-party work, logos, and personal information. |
| NASA News | `nasa-original-factual-news` | Factual first-party NASA news; exclude third-party work, endorsements, media, logos and marketing. |
| ECB | `ecb-unsigned-institutional-release` | Accurate unsigned institutional press releases; exclude signed work, licensed data and paid distribution. |
| Federal Reserve | `board-original-public-domain` | Board-authored releases; exclude third-party work and seals. Rate decision URLs still use the numeric review. |
| Stack Overflow Blog | `cc-by-sa-4.0` | Explicitly listed or marked posts only; exclude podcasts and unmarked posts. The generated notice licenses Radar's adaptation under CC BY-SA 4.0. |
| Rust Blog | Held | Required MIT copyright and permission notices need separate support and item-specific evidence. A licence link alone cannot carry those notices. |
| Go Blog | `cc-by-4.0` | Covered text with author and Go team credit; exclude excepted material and code. |
| European Digital Rights | `cc-by-4.0` | Covered EDRi text after confirming the item's current notice; exclude exceptions. |
| Bitcoin Optech | `optech-original-newsletter-public-domain` | Original newsletter text only; exclude podcast, transcript and quoted material. |

Code generates credit, change and rights notices from the validated record and fixed publisher policy. Reviewed text is plain text. The public row carries the canonical article URL and uses the review expiry when earlier than the shared 14-hour cutoff. Revoked, missing, changed or expired clearance closes the gate. Malformed clearance records prevent creation of a complete snapshot.

Optional Telegram photos require manual clearance for the exact remote publisher-hosted HTTPS image. Supply both `image_url` and plain-text `image_credit`, or omit both for text-only delivery. Clearance of the article text does not clear any image. Existing publisher exclusions still apply, including the NCSC Getty image. Nothing is downloaded by Radar or added to shared snapshots.
