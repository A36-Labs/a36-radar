# Contributing to A36 Radar

Thanks for helping improve A36 Radar. Fork the repository, create a focused branch, and open a pull request with tests.

## Ground rules

- Never commit secrets: no Telegram tokens, Discord webhook URLs, API keys, chat IDs, `.env`, `.dev.vars`, credential files or private keys. Variable names belong in `.env.example`; values belong in your own secret store.
- Keep publication fail-closed. A story may publish only when its source is verified and publication-approved **and** the individual article has current clearance. Do not weaken clearance, expiry, receipt or duplicate-suppression checks to make a test pass.
- Do not enable live Telegram, Discord, Gemini, scheduling or paid services in a pull request.
- Preserve `seen_articles.json` history. Never reset, truncate or regenerate it to resolve a conflict.
- Keep changes small and explain the editorial or safety effect in the pull request.

## Local checks

Use Python 3.12:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python -m py_compile *.py
bash -n .github/save-state.sh
git diff --check
node --test news-worker/test/ingest.test.mjs
node --test news-reader/*.test.mjs
```

All checks must pass offline with no real credentials. Add or update tests for behaviour changes, especially around clearance, send-time revalidation, snapshot validation, duplicate promotion and delivery receipts.

## Feed proposals

Propose feeds in an issue or pull request with the publisher, feed URL, terms/syndication basis and category. A feed being discoverable does not make it approved for publication; approval is a separate authorised review recorded in `FEEDS.md` and `sources.json`.
