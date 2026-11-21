# Jyotirling Shivmath — Shorts Review Dashboard

Independent, approval-first dashboard for Shorts created by `lettermanagementorthosgpgi-coder/jyotirling-youtube-shorts`.

## Project boundaries
- This repository is the only repository modified for this dashboard.
- The Shorts Creator and the existing Live Scheduler remain independent and untouched.
- This project does not publish anything until an item is explicitly approved and queued.
- Never commit credentials, OAuth tokens, passwords, or video files.

## Current implementation status
- Dashboard UI foundation: `index.html`
- Secure server-side API and GitHub artifact ingestion: in development
- YouTube OAuth uploader and durable scheduled queue: in development
- Deployment: not configured yet

The private GitHub repository is the source-code home. A static page alone cannot safely access private Actions artifacts or keep YouTube OAuth secrets. The production deployment therefore requires a server-side runtime with persistent storage and HTTPS. Hosting is intentionally not configured in this repository yet.

## Intended workflow
1. Creator workflow produces a review ZIP containing MP4, SRT, and `shorts_metadata.json`.
2. Dashboard backend lists recent successful Creator workflow artifacts and imports selected ZIPs.
3. Dashboard displays each Short with its MP4 preview and metadata.
4. User approves or rejects each Short.
5. Approved Shorts can be published immediately or scheduled.
6. A separate scheduler worker uploads approved items using this project's own YouTube OAuth credentials.
7. Dashboard reports upload state and YouTube video ID.

## Required configuration (server-side only)
Exact variable names and setup instructions will be documented in `docs/CONFIGURATION.md` as the backend is completed. Secrets must be configured in the hosting provider, never in browser JavaScript or committed files.

## Important constraints
- Creator artifacts currently have a 7-day retention window. The dashboard must import and persist selected files before expiry.
- Creator ZIP metadata schema is validated on import; unknown/missing fields must be shown as unavailable rather than guessed.
- YouTube future scheduling requires a private upload with a future publish time; YouTube makes it public at that time.
- A private GitHub repository does not automatically make a separately hosted website private. Production access control must be enforced by the backend.
