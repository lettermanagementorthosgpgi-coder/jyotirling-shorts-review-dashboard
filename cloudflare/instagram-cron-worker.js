/**
 * Jyotirling Instagram Backup Trigger
 * Cloudflare Cron -> GitHub Actions workflow_dispatch.
 * This worker does NOT publish media or modify the Instagram queue.
 */
const API_VERSION = "2022-11-28";

async function dispatchInstagramWorkflow(env) {
  const owner = env.GITHUB_OWNER || "lettermanagementorthosgpgi-coder";
  const repo = env.GITHUB_REPO || "jyotirling-shorts-review-dashboard";
  const workflow = env.GITHUB_WORKFLOW_FILE || "instagram-reels-scheduler.yml";
  const ref = env.GITHUB_REF || "main";

  if (!env.GITHUB_TOKEN) {
    throw new Error("Missing Cloudflare Worker secret: GITHUB_TOKEN");
  }

  const url = `https://api.github.com/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}/actions/workflows/${encodeURIComponent(workflow)}/dispatches`;
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
      "Accept": "application/vnd.github+json",
      "X-GitHub-Api-Version": API_VERSION,
      "Content-Type": "application/json",
      "User-Agent": "Jyotirling-Instagram-Backup-Trigger"
    },
    body: JSON.stringify({ ref })
  });

  if (response.status !== 204) {
    const detail = (await response.text()).slice(0, 1200);
    throw new Error(`GitHub dispatch failed: HTTP ${response.status} ${detail}`);
  }

  console.log(JSON.stringify({
    event: "workflow_dispatch",
    workflow,
    ref,
    dispatched_at: new Date().toISOString(),
    result: "accepted"
  }));
}

export default {
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(dispatchInstagramWorkflow(env));
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return new Response(JSON.stringify({
        ok: true,
        service: "Jyotirling Instagram Backup Trigger",
        purpose: "Cron dispatch only; does not publish or edit queue"
      }), {
        headers: { "content-type": "application/json; charset=utf-8" }
      });
    }
    return new Response("Not found", { status: 404 });
  }
};
