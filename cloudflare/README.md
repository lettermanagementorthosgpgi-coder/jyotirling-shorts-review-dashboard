# Instagram Backup Trigger (Cloudflare Cron)

This is a separate watchdog. It only calls GitHub's existing `workflow_dispatch` endpoint every five minutes. It does not upload videos, publish Reels, edit `instagram_queue/queue.json`, or change the existing Instagram processor.

## 1. Create a GitHub token

Create a fine-grained personal access token restricted to this repository:

- Repository: `jyotirling-shorts-review-dashboard`
- Repository permissions: **Actions: Read and write**
- No Contents permission is required for dispatch.
- Do not paste the token into chat, source files, or GitHub commits.

## 2. Create the Cloudflare Worker

In Cloudflare Dashboard:

1. Open **Workers & Pages** and create a Worker named `jyotirling-instagram-backup-trigger`.
2. Open its code editor and replace the starter code with `instagram-cron-worker.js` from this folder.
3. Deploy the Worker.
4. Open the Worker's **Settings → Variables and Secrets**.
5. Add these plain-text variables:
   - `GITHUB_OWNER` = `lettermanagementorthosgpgi-coder`
   - `GITHUB_REPO` = `jyotirling-shorts-review-dashboard`
   - `GITHUB_WORKFLOW_FILE` = `instagram-reels-scheduler.yml`
   - `GITHUB_REF` = `main`
6. Add a **Secret** named `GITHUB_TOKEN` and paste the fine-grained token into Cloudflare's secret field. Never add it to this repository.
7. Under **Settings → Triggers → Cron Triggers**, add `*/5 * * * *` and save.

If using Wrangler instead of the dashboard, this folder's `wrangler.toml` already defines the five-minute Cron Trigger. Add the secret with `wrangler secret put GITHUB_TOKEN` before deployment.

## 3. Verify

- Open the Worker's `/health` URL. It should return `ok: true`.
- In Cloudflare Worker **Logs**, each Cron execution should show `result: accepted`.
- In GitHub Actions, the Instagram workflow should show a new run with event `workflow_dispatch` approximately every five minutes.
- The Instagram job still decides whether any approved item is due. A dispatch does not mean a Reel was published.

## Safety

The existing GitHub Actions concurrency group remains in place. The current Instagram processor and queue schema are unchanged. If a job is already running, GitHub concurrency prevents a second publisher job from running simultaneously.
