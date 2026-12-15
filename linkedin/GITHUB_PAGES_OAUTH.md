# Temporary GitHub Pages OAuth callback (no Worker)

This is a one-time/manual OAuth bootstrap for the LinkedIn app's approved `w_member_social` scope. It does not deploy a backend and does not publish posts.

## Callback page

After enabling GitHub Pages for this branch with the `docs` folder as the publishing source, the project site callback URL should be:

`https://lettermanagementorthosgpgi-coder.github.io/jyotirling-shorts-review-dashboard/linkedin-oauth/`

Confirm the actual URL shown by **Repository → Settings → Pages** before registering it in LinkedIn. Do not assume the URL if GitHub Pages reports a different site address.

Add that exact HTTPS URL under **LinkedIn Developer Portal → Auth → Authorized redirect URLs**. The redirect URI used during authorization and token exchange must match exactly, including trailing slash.

## One-time authorization

From the repository root on a trusted local computer:

```bash
python linkedin/oauth_once.py start
```

Enter the LinkedIn Client ID and the exact Pages callback URL. Open the authorization link, sign in to LinkedIn, and approve `w_member_social`. The Pages callback displays a short-lived `code=...&state=...` value. Copy it, return to the terminal, and run:

```bash
python linkedin/oauth_once.py finish
```

Paste the callback value and enter the Client Secret when prompted (input is hidden). The script validates the one-time state locally and exchanges the authorization code directly with LinkedIn over HTTPS. The access token is saved locally to `linkedin/linkedin_token.json`; it is not printed.

## GitHub Actions secret

Copy only the `access_token` value from the local JSON file into the repository's **Settings → Secrets and variables → Actions** as:

`LINKEDIN_ACCESS_TOKEN`

Do not upload the JSON file or paste the token into chat, issues, commits, or workflow logs. Delete the local token file after securely storing it, if you do not need a local backup.

## Important limitations

- GitHub Pages is static. It never receives the Client Secret and cannot exchange the code itself.
- The callback page briefly receives the short-lived authorization code in its URL, then removes query parameters from the visible address bar. Treat the displayed callback value as sensitive.
- The access token is not automatically refreshed by this helper. LinkedIn token lifetime is finite; repeat authorization when it expires unless the app is approved for a supported refresh-token flow.
- This obtains member authorization only. It does not grant organization/Page publishing permission.
- No LinkedIn scheduler or publishing workflow is enabled by these files.
- Do not merge this feature branch into `main` or enable production posting until identity lookup and the LinkedIn Posts API flow are separately verified.
