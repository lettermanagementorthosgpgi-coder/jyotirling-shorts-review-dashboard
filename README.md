# Jyotirling Shivmath — Multi-Platform Publishing Dashboard

Independent, approval-first publishing dashboard. Facebook is the first platform integration; YouTube, Rumble, and other destinations remain planned until separately implemented and tested.

## Repository boundaries
- Work for this dashboard is isolated in this repository.
- The existing YouTube uploader, Shorts Creator, Live Scheduler, and Live repository are reference-only and must not be modified.
- The source for Shorts is the Friday Release in `lettermanagementorthosgpgi-coder/jyotirlingshivmathlive`.
- The dashboard lists individual assets matching `short_<number>_package.zip`; it excludes the source MP4 and aggregate ZIP.
- No video is uploaded, scheduled, or published by the current implementation.

## Current implementation
- Facebook-first dashboard UI with platform placeholders.
- Authenticated backend endpoints for listing GitHub Releases and individual Short ZIP assets.
- Authenticated ZIP inspection endpoint: downloads the selected individual ZIP server-side and returns a safe file inventory plus JSON metadata structure. It does not extract or persist files.
- GitHub Pages hand-off bundle is in `website/`:
  - `facebook-upload.html`
  - `facebook-upload.css`
  - `facebook-upload.js`
- Website upload instructions: `docs/WEBSITE_UPLOAD_INSTRUCTIONS.md`.

## Not yet implemented
- ZIP import and persistent media storage.
- Video preview and editable Facebook caption/title.
- Meta Page authorization and Facebook Reels upload/finalization.
- Durable Facebook schedule queue and background publishing worker.
- YouTube, Rumble, and other platform adapters.
- Production backend hosting and end-to-end tests.

## Security
- GitHub and Meta credentials stay server-side; never place them in browser files or Git history.
- Use HTTPS, a strong dashboard password, a random session secret, secure session cookies, and restricted CORS.
- Configure `GITHUB_TOKEN`, `DASHBOARD_PASSWORD_HASH`, `SESSION_SECRET`, `SOURCE_REPOSITORY`, `FRONTEND_ORIGIN`, and persistent `DATA_DIR` in the backend host.
- Give the backend GitHub token read-only access to the required source repository.
- Keep all publishing behind explicit user confirmation; import and inspection must never publish.

## Deployment
The frontend is intended for the existing GitHub Pages website at `https://jyotirlingshivmath.in/facebook-upload.html`. GitHub Pages hosts only the static frontend. A separate HTTPS backend with persistent storage and a worker is required before login, Release discovery, imports, or publishing can work on the public site.
