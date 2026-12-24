# A36 Radar dispatcher

This Worker uses Cloudflare Workers Free and a Cron Trigger to dispatch `radar.yml` on `main` every five minutes (UTC). It requests `dry_run: false` through the existing `workflow_dispatch` entry point. The workflow can publish when `RADAR_LIVE` is `true`. `RADAR_SCHEDULE_ENABLED` applies only to GitHub's native schedule. If the native schedule resumes while enabled, both schedules can trigger runs.

## Offline tests

From the repository root, run `node dispatcher/worker.test.mjs` with Node.js 22 or later. The tests replace `fetch` and use an in-memory mock value for `GITHUB_TOKEN`.

## Deployment requires owner approval

After approval, use Wrangler authenticated to the intended Cloudflare Workers Free account. Use a GitHub fine-grained personal access token scoped to `A36-Labs/a36-radar` with repository **Actions: Read and write** permission. Enter it only at Wrangler's secret prompt.

From the repository root, run these commands in order. Both the secret upload and deployment require owner approval. If Wrangler prompts to create the Worker during secret setup, confirm creation of `a36-radar-dispatcher`. Deployment activates the five-minute trigger.

```sh
cd dispatcher
wrangler secret put GITHUB_TOKEN
wrangler deploy
```
