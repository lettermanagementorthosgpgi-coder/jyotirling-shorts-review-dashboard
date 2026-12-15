# LinkedIn Member Social adapter (isolated)

This directory is an isolated integration area for the LinkedIn app that has the `w_member_social` permission.

## Safety boundary

- This work is being developed on branch `feature/linkedin-member-social`.
- Do not merge into `main` or deploy until OAuth and posting tests pass.
- Existing Facebook and Instagram queue files, schedulers, credentials, secrets, routes, and frontend files are intentionally untouched.
- The first supported identity is the authenticated LinkedIn member (Member Social). This does not imply Organization Page publishing access.

## Intended flow

1. Backend starts LinkedIn Authorization Code (3-legged OAuth) with only `w_member_social`.
2. LinkedIn returns to a fixed HTTPS callback URL.
3. Backend validates OAuth `state`, exchanges the code server-side, and encrypts the token at rest.
4. A separate LinkedIn queue and scheduler publish only explicitly approved items.
5. The first publishing target is the authenticated member. Organization posting remains disabled until `w_organization_social` is approved.

## Required deployment configuration

- `LINKEDIN_CLIENT_ID`
- `LINKEDIN_CLIENT_SECRET`
- `LINKEDIN_REDIRECT_URI` (must exactly match the HTTPS callback registered in LinkedIn Developer Portal)
- `LINKEDIN_TOKEN_ENCRYPTION_KEY` (separate Fernet key; never reuse the Facebook key)

Never commit real credentials or access tokens.

## Current status

Scaffold only. No routes are mounted, no scheduler is enabled, and no existing production workflow is changed. The callback URL must be finalized against the actual public backend origin before it is added to LinkedIn Auth settings.
