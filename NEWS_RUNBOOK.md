# Enable Radar stories in Milo

The owner must approve and execute these live steps in order. Use the
Cloudflare Free plan throughout and confirm the account's Workers subdomain
is `a36labs.workers.dev`. Ingest uses the approved workers.dev endpoint.
DNS for `a36labs.com` stays at GoDaddy. Stop if Worker, D1, or KV usage
would require a paid plan.

1. Approve the code release in both repositories. From Radar, create the D1
   database and copy the Worker templates to ignored private configs.

   ```sh
   wrangler d1 create a36-shared-news --config news-worker/wrangler.toml
   cp -n news-worker/wrangler.toml news-worker/wrangler.local.toml
   cp -n news-reader/wrangler.toml news-reader/wrangler.local.toml
   ```

   Uncomment the `NEWS_DB` blocks and fill in the same database ID in both
   copies. Check these settings in the private configs, including any existing
   copies. Keep all flags off while preparing them.

   | Worker | `workers_dev` | `preview_urls` | Routes | Audience |
   | --- | --- | --- | --- | --- |
   | Ingest | `true` | `false` | No custom routes or domains | `INGEST_AUDIENCE = "a36-news-ingest"` |
   | Reader | `false` | `false` | `routes = []` | |

   The ingest endpoint is
   `https://a36-news-ingest.a36labs.workers.dev/v1/news/snapshot`.
   The reader is private and Milo reaches it through a service binding.
2. From Radar, apply the migrations.

   ```sh
   wrangler d1 migrations apply a36-shared-news --remote --config news-worker/wrangler.local.toml
   ```

   On this new database, Wrangler must apply `0001_public_news.sql`,
   `0002_immutable_discovery.sql`, `0003_ingest_nonce.sql`, then
   `0004_review_expiry.sql`. Confirm all four succeeded before proceeding.
3. For a first-time rollout, create the ingest Worker from Radar with
   `INGEST_ENABLED = "false"`. The endpoint returns 404 while disabled.

   ```sh
   wrangler deploy --config news-worker/wrangler.local.toml
   ```

   Set both secrets from Radar. Use the same owner-generated 32 random bytes,
   encoded as 64 lowercase hex characters in GitHub and as the corresponding
   key in the Worker’s JSON array of `[key-id, hex-key]` entries. Enter the
   values at the prompts or in the service dashboards. The reader needs no
   secret and Milo uses its existing secrets.

   ```sh
   wrangler secret put INGEST_KEYS --config news-worker/wrangler.local.toml
   gh secret set NEWS_INGEST_SIGNING_KEY
   ```

4. Set `INGEST_ENABLED = "true"` in the private ingest config and
   `NEWS_READ_ENABLED = "true"` and `ASK_RADAR_ENABLED = "true"` in the
   private reader config. Workers bundle the reviewed source registry from
   the release checkout. From Radar, deploy in this order.

   ```sh
   wrangler deploy --config news-worker/wrangler.local.toml
   wrangler deploy --config news-reader/wrangler.local.toml
   ```

5. In Milo, copy the owner's production configuration to the ignored
   `wrangler.news.local.jsonc`. Merge the `NEWS_READER` service binding from
   `wrangler.news.example.jsonc` and set `NEWS_READ_ENABLED`,
   `ASK_RADAR_ENABLED`, and `NEWS_BRIEFINGS_ENABLED` to `"true"` there.
   Preserve Milo’s other bindings, variables, cron and greeting settings.
6. From Milo, deploy with
   `wrangler deploy --config wrangler.news.local.jsonc`.
7. From Radar, set the Actions repository variables. Enter the ID from the
   Worker keyring at the prompt. The audience is the token signed in HMAC
   and must match `INGEST_AUDIENCE` exactly. The signer and verifier accept
   only lowercase letters, digits, and hyphens in the audience.

   ```sh
   read -r -p 'Ingest signing key ID: ' news_ingest_key_id
   gh variable set NEWS_INGEST_HOST --body a36-news-ingest.a36labs.workers.dev
   gh variable set NEWS_INGEST_AUDIENCE --body a36-news-ingest
   gh variable set NEWS_INGEST_KEY_ID --body "$news_ingest_key_id"
   gh variable set NEWS_INGEST_ENABLED --body true
   ```

   Enable the producer last, after the preceding commands succeed. On the
   next existing scheduled live run, check that the sync step succeeds
   after state persistence. It sends once per eligible run and has no
   automatic retry.
8. After a new Radar headline-link post is confirmed, run `/news` in Telegram
   and compare the headline, category, summary, source and publisher URL
   with that public post. Try `/askradar` with a word from the headline in
   an eligible chat. Check the next normal General briefing and Free-plan
   usage in the dashboard. The reader serves up to three stories from a
   snapshot younger than 45 minutes. It can start empty while it waits for
   confirmed, eligible posts.

## Rollback

From Radar, run `gh variable set NEWS_INGEST_ENABLED --body false`.
Set all three Milo news flags
to `"false"` in the private Milo config and redeploy Milo. Set
`INGEST_ENABLED="false"` and both reader flags to `"false"` in the
private Worker configs and redeploy those Workers. Leave D1 and Radar state
in place. Keep the Radar posting variables and Milo greeting settings as
configured.

## Scope and Free-plan usage

The live snapshot reads confirmed posts with a recorded publication copy.
Older receipts lack that copy and age out naturally. Headline-link rows
use the score captured at posting and expire 24 hours after publication.
Reviewed rows still require current article clearance and use the existing
14-hour, score-34 and review expiry checks. The wire contains no images,
article bodies, receipt IDs or additional story links. Reviewed attribution
can include the required license URL. Article URLs must satisfy the existing
safe, query-free export policy. Unsafe or unrepresentable links are omitted.

The existing five-minute schedule can produce up to 288 sync attempts per
day. Each successful new snapshot updates the synchronization marker and
writes changed or removed stories. Each reader call makes one bounded D1
query over at most 256 stories. The Free plan can throttle these Workers
or D1, and cold Worker CPU and metered quota consumption require owner
verification. Keep the integration flags off if the free limits are
insufficient.
