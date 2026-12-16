# Security policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's private vulnerability reporting for this repository if available, or contact the A36 Labs maintainers through https://a36labs.com. Do not open a public issue containing exploit details, tokens, API keys, chat IDs or other credentials.

If a secret was exposed, revoke or rotate it immediately; deleting it from a later commit is not enough because Git history retains it.

## Secrets

- Real values for `TELEGRAM_BOT_TOKEN`, `DISCORD_WEBHOOK_URL`, `GEMINI_API_KEY` and any shared-news signing secret must live only in GitHub Actions Secrets, Cloudflare secret bindings or a local untracked secret store.
- `.env.example` contains variable names and safe placeholders only.
- `.env`, `.env.*` (except `.env.example`), `.dev.vars` and `.dev.vars.*` must never be committed.
- Treat the complete Discord webhook URL as a credential. Never share it or store it in Radar state. Rotate it if exposed.
- Pull requests must not print secrets in logs, tests, fixtures or screenshots.

## Safety model

Radar is fail-closed: without verified, publication-approved sources and current per-article clearance, live publication sends nothing. Delivery reservations, receipts and ambiguous-send holds favour a missed message over a duplicate. Changes to these controls need tests and maintainer review.
