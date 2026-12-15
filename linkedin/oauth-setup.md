# LinkedIn Member OAuth setup

The app currently exposes `w_member_social` (Share on LinkedIn). Request that scope only; do not request Organization scopes.

## OAuth endpoints

- Authorization: `https://www.linkedin.com/oauth/v2/authorization`
- Token exchange: `https://www.linkedin.com/oauth/v2/accessToken`
- Callback route planned for this backend: `/auth/linkedin/callback`

The final redirect URL is the full HTTPS backend URL plus that route. Do not register a guessed host or a website frontend URL unless it actually serves the backend callback.

## Required protections

- Generate a cryptographically random, one-time `state` value and validate it on callback.
- Keep Client Secret on the server only.
- Exchange authorization code server-side using the exact same redirect URI.
- Encrypt access tokens at rest using a dedicated LinkedIn encryption key.
- Do not log authorization codes, client secrets, or access tokens.
- Do not trigger any post automatically as a side effect of OAuth connection.

## Posting target

For the initial member integration, use the authenticated member URN as author and LinkedIn Posts API. Video publishing requires the separate video upload/asset-registration step before creating the post. Queue processing must remain opt-in and isolated from the Facebook and Instagram schedulers.
