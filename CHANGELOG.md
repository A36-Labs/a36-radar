# Changelog

## Unreleased

- Enforced per-article clearance at every publication boundary, including send-time revalidation immediately before each destination send.
- Added one explicit evaluation clock across approval, reservation, export and snapshot paths.
- Hardened shared-news snapshot validation so malformed input cannot produce a complete empty snapshot that would delete stored Milo news.
- Restored duplicate ranking/promotion inside existing ownership rules while keeping public boundaries clearance-gated.
- Verified offline: 121 Python tests, 29 news-worker ingest tests and 14 news-reader tests.
- Added open-source contributor and security documentation. Publication remains fail-closed with zero approved feeds; scheduling remains disabled.
