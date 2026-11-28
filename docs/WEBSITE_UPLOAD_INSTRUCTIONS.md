# Website page hand-off

The dashboard frontend is prepared as three files in this repository:

- `website/facebook-upload.html`
- `website/facebook-upload.css`
- `website/facebook-upload.js`

## Upload to the GitHub Pages website

Upload all three files into the same directory at the root of `jyotirlingshivmath/jyotirlingshivmath.github.io`. Keep the filenames unchanged. The intended page URL is:

`https://jyotirlingshivmath.in/facebook-upload.html`

The existing YouTube upload page and its files should not be changed.

## Important: backend is not deployed yet

Before the page can log in or load Friday Releases, a separate HTTPS backend must be deployed and configured. In `facebook-upload.js`, replace:

`https://YOUR-BACKEND-DOMAIN`

with the real backend origin once it exists. Do not use a GitHub token, Meta token, password, or other secret in this file.

The backend host must set `FRONTEND_ORIGIN=https://jyotirlingshivmath.in`, secure session settings, and server-side secrets. The GitHub token belongs only in the backend secret manager and should have read-only access to the source repository.

## Current feature status

The page currently supports secure login UI and Friday Release/package discovery through the backend API. ZIP import, video preview, caption editing, Facebook authorization, Reels upload, scheduling, and publishing are not yet implemented. No content is published by this page at this stage.
