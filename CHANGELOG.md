# Changelog

## Unreleased

- Added optional Discord channel webhook delivery with send-time clearance checks, mention suppression, cleared-image embeds and independent confirmation and hold tracking. Discord and live delivery default to off.

- Added optional Telegram photos for individually cleared reviewed-copy images, with required credit and remote publisher URLs. Shared news stays text-only.
- Added individually reviewed original Radar copy for ten scoped candidate publishers, with fixed licence and attribution notices. The Federal Reserve rate template remains available. Rust Blog remains held for required MIT notices.
- Added shared-store migration 0004 so reviewed copy stops being readable at its review expiry. No source or article was approved.
- Enforced per-article clearance at every publication boundary, including send-time revalidation immediately before each destination send.
- Added one explicit evaluation clock across approval, reservation, export and snapshot paths.
- Hardened shared-news snapshot validation so malformed input cannot produce a complete empty snapshot that would delete stored Milo news.
- Restored duplicate ranking/promotion inside existing ownership rules while keeping public boundaries clearance-gated.
- Verified offline: 130 Python tests, 30 news-worker ingest tests and 15 news-reader tests.
- Added open-source contributor and security documentation. Publication remains fail-closed with zero approved feeds; scheduling remains disabled.
