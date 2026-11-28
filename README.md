# Jyotirling Shivmath — Multi-Platform Publishing Dashboard

Independent, approval-first publishing dashboard. Facebook is the first platform integration; YouTube, Rumble, and other destinations remain future adapters.

## GitHub-only architecture
- Website frontend: one self-contained HTML file at `website/facebook-upload.html`, intended for `https://jyotirlingshivmath.in/facebook-upload.html`.
- The browser connects directly to GitHub using a Fine-grained Personal Access Token. The token is kept in browser session storage by default; the optional remember setting stores it in local storage.
- The frontend reads individual `short_<number>_package.zip` assets from Friday Release in `lettermanagementorthosgpgi-coder/jyotirlingshivmathlive`.
- The user previews the video, edits the Facebook title/caption, chooses publish-now or a future time, and explicitly approves adding it to `facebook_queue/queue.json`.
- GitHub Actions runs the Facebook Reels worker. It is dispatched immediately after approval and also has a 30-minute fallback schedule.
- The worker downloads the selected ZIP on the runner, uploads the MP4 through Meta's Page Reels API, and writes status/history back to the queue.
- Facebook Page credentials are stored as GitHub Actions repository Secrets; they are never placed in the HTML or queue.

## Required repository setup
Create these GitHub Actions Secrets in this dashboard repository:
- `FACEBOOK_PAGE_ACCESS_TOKEN`: Page Access Token with the required Page publishing permissions.
- `FACEBOOK_PAGE_ID`: `220330131330351`.
- `SOURCE_REPOSITORY_TOKEN`: optional; only required if the Live source repository is private.

The browser Fine-grained Personal Access Token needs access to both repositories:
- Dashboard repository: Contents read/write and Actions read/write.
- Live source repository: Contents read-only.

The source Live repository is read-only and must not be modified by this project. Add the same token as the `SOURCE_REPOSITORY_TOKEN` Actions Secret so the worker can download private Release assets.

## Safety and workflow
- Import/preview is local to the browser and does not publish.
- Only an explicit `Approve & Add to Facebook Queue` action writes an approved item to the queue.
- The scheduler processes only items with `approved: true` and `status: pending`.
- Existing YouTube uploader, Shorts Creator, Live Scheduler, and Live repository are reference-only and remain untouched.
- No workflow is merged or deployed automatically by this work.

See `docs/GITHUB_ACTIONS_FACEBOOK_SETUP.md` for one-time setup.
