# Jyotirling LinkedIn OAuth Worker

This is a separate Cloudflare Worker for LinkedIn Member Social OAuth. It does not modify the Blog Studio Worker or the existing Facebook/Instagram workflows.

## Routes

- `GET /health` — non-sensitive health check.
- `GET /auth/linkedin/start` — begins LinkedIn OAuth using only `w_member_social`.
- `GET /auth/linkedin/callback` — validates one-time state, exchanges the code server-side, and stores the token encrypted in a dedicated KV namespace.
- `GET /internal/linkedin/token` — returns the token only to a caller with the internal Bearer secret. Intended for a later GitHub Actions integration; never call from browser code.

OAuth connection does not publish a post.

## 1. Create a separate Cloudflare Worker and KV namespace

Use a new Worker named `jyotirling-linkedin-oauth` and a new KV namespace dedicated to this integration. Do not edit or reuse the Blog Studio Worker or its KV namespace.

Update `wrangler.toml` with the new KV namespace ID. Deploy this directory as its own Worker.

## 2. Add Worker secrets

Set these as Cloudflare Worker secrets (never commit them):

- `LINKEDIN_CLIENT_ID`
- `LINKEDIN_CLIENT_SECRET`
- `LINKEDIN_REDIRECT_URI` — exact deployed URL ending in `/auth/linkedin/callback`
- `LINKEDIN_TOKEN_ENCRYPTION_KEY` — base64 encoding of 32 cryptographically random bytes
- `LINKEDIN_INTERNAL_TOKEN` — a separate long random secret for server-to-server token retrieval

Generate encryption and internal secrets locally. Do not paste them into chat or commit them.

## 3. LinkedIn Developer Portal

After deployment, copy the exact callback URL from the Worker and add it under Authorized redirect URLs. Keep the OAuth scope to `w_member_social` for the first phase. Do not request or assume Organization Page publishing permission.

## 4. Verify

- Open `/health`; expect `{"ok":true,"service":"linkedin-oauth-worker"}`.
- Open `/auth/linkedin/start` and complete LinkedIn consent.
- The callback should confirm authorization without showing the access token.
- The encrypted token remains in the dedicated KV namespace. The internal route requires the separate Bearer secret.

## 5. GitHub Actions connection (not enabled yet)

A later isolated GitHub Actions job can call `/internal/linkedin/token` using a GitHub Actions secret containing `LINKEDIN_INTERNAL_TOKEN`, then use the returned token in memory to publish. The response must be masked immediately and never printed. The LinkedIn scheduler, author identity lookup, media upload, and publishing API calls are deliberately not enabled in this scaffold.

Important: `w_member_social` alone may not provide the member identifier needed to construct the author URN. Confirm the app's available identity permission/API response before enabling publishing. Organization posting remains disabled until LinkedIn approves `w_organization_social`.

## Security notes

- OAuth state is random, one-time, and expires after 10 minutes.
- Client Secret stays in Worker secrets.
- Access token is encrypted with AES-256-GCM before KV storage.
- No token, authorization code, or secret is logged or returned in the browser callback.
- The internal token endpoint is server-to-server only; never expose its bearer secret in frontend JavaScript.
- This Worker is not yet wired into any production workflow.
