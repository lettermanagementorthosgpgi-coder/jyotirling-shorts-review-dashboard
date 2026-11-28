# Jyotirling Shivmath — Multi-Platform Publishing Dashboard

Independent, approval-first publishing dashboard. Facebook is the first platform integration; YouTube, Rumble, and other destinations remain planned until separately implemented and tested.

## Repository boundaries
- Work for this dashboard is isolated in this repository.
- The existing YouTube uploader, Shorts Creator, Live Scheduler, and Live repository are reference-only and must not be modified.
- The source for Shorts is the Friday Release in `lettermanagementorthosgpgi-coder/jyotirlingshivmathlive`.
- The dashboard lists individual assets matching `short_<number>_package.zip`; it excludes the source MP4 and aggregate ZIP.
- No video is uploaded, scheduled, or published by the current implementation.

## Current implementation
- A self-contained, single-file frontend at `website/facebook-upload.html` (CSS and JavaScript are embedded).
- Authenticated backend endpoints for listing GitHub Releases and individual Short ZIP assets.
- Authenticated ZIP inspection endpoint for safe inventory and metadata review.
- Authenticated import endpoint for individual Release packages: validates ZIP paths and size limits, reads the metadata JSON, extracts the named video and optional SRT into persistent backend storage, and adds the Short to the review database.
- Import is idempotent for the same Release asset. Imported videos can be previewed in the dashboard; title and description can be edited and saved.
- Facebook Page token connection UI and backend validation against Meta. The token is encrypted server-side and is never returned to the browser.
- Facebook connection status and disconnect endpoints.
- Frontend upload instructions: `docs/WEBSITE_UPLOAD_INSTRUCTIONS.md`.

## Not yet implemented
- Facebook Reels upload/finalization.
- Durable Facebook schedule queue and background publishing worker.
- YouTube, Rumble, and other platform adapters.
- Production backend hosting and end-to-end tests.

## Security and backend configuration
- GitHub and Meta credentials stay server-side; never place them in browser files or Git history.
- Use HTTPS, a strong dashboard password, a random session secret, secure session cookies, and restricted CORS.
- Configure `GITHUB_TOKEN`, `DASHBOARD_PASSWORD_HASH`, `SESSION_SECRET`, `SOURCE_REPOSITORY`, `FRONTEND_ORIGIN`, `FACEBOOK_PAGE_ID`, `FACEBOOK_TOKEN_ENCRYPTION_KEY`, and persistent `DATA_DIR` in the backend host.
- Give the backend GitHub token read-only access to the required source repository.
- Generate the Fernet encryption key once with:
  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
- Save that key only in the backend host's secret manager. Keep the same key permanently: changing or losing it makes the saved Facebook token unreadable.
- Mount a durable persistent volume at `DATA_DIR` (default `./data`) so the encrypted token survives service restarts and redeployments.
- Keep all publishing behind explicit user confirmation; import and inspection must never publish.

## Deployment
The frontend is intended for the existing GitHub Pages website at `https://jyotirlingshivmath.in/facebook-upload.html`. GitHub Pages hosts only the static frontend. A separate HTTPS backend with persistent storage and a worker is required before login, Release discovery, imports, or publishing can work on the public site.
