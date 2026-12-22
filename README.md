# Jyotirling Shivmath — Multi-Platform Publishing Dashboard

Approval-first publishing dashboard. Facebook, Instagram, and LinkedIn member-profile video publishing use separate queues and schedulers; YouTube remains integrated through its existing uploader.

## GitHub-based architecture
- Website frontend: one self-contained HTML file at `https://jyotirlingshivmath.in/facebook-upload.html`, hosted in the website repository.
- The browser connects directly to this Dashboard repository using a Fine-grained Personal Access Token. By default, the token is kept in session storage; the optional remember setting stores it in local storage.
- The frontend reads individual `short_<number>_package.zip` assets from the Friday Release in `lettermanagementorthosgpgi-coder/jyotirlingshivmathlive`.
- The user previews each Short, edits the Facebook title/caption, chooses publish-now or a future time, and explicitly approves adding it to `facebook_queue/queue.json`.
- After approval, the frontend requests an immediate workflow run. The worker also polls automatically every 5 minutes.
- The worker downloads the selected ZIP on the GitHub Actions runner, uploads the MP4 through Meta's Page Reels API, and writes status/history back to the queue.
- LinkedIn has an isolated `linkedin_queue/queue.json` and `linkedin_queue_scheduler.py`; its five-minute GitHub Actions workflow processes only approved, due items using the existing `LINKEDIN_ACCESS_TOKEN` secret and publishes as the authorized member profile.
- Consecutive videos in one worker run are separated by a 5-minute wait.
- Facebook Page credentials are stored as GitHub Actions repository Secrets; they are never placed in the HTML or queue.

## Required repository setup
Create these GitHub Actions Secrets in this Dashboard repository:
- `FACEBOOK_PAGE_ACCESS_TOKEN`: Page Access Token with the required Page publishing permissions.
- `FACEBOOK_PAGE_ID`: `220330131330351`.
- `SOURCE_REPOSITORY_TOKEN`: only needed if the Live source repository is private; the current source repository is public.

The browser Fine-grained Personal Access Token needs:
- Dashboard repository: Contents read/write (to read Releases/queue and update the queue) and Actions write (to dispatch the scheduler).
- Live source repository: no extra access while it remains public. If it becomes private, grant Contents read-only and configure `SOURCE_REPOSITORY_TOKEN` for the worker.

## Safety and workflow
- Import/preview is local to the browser and does not publish.
- Only an explicit `Approve & Add to Facebook Queue` action writes an approved item to the queue.
- The scheduler processes only items with `approved: true` and `status: pending`.
- Existing YouTube uploader, Shorts Creator, Live Scheduler, and Live repository are separate and remain untouched.
- The website frontend and this Dashboard backend are separate repositories by design; this is the same website-frontend + GitHub-queue/Actions pattern used by the YouTube uploader.

See `docs/GITHUB_ACTIONS_FACEBOOK_SETUP.md` for one-time setup.

## Telegram Channel Shorts publisher
- The Universal Shorts Scheduler writes only selected individual `short_NN_package.zip` assets to `telegram_queue/queue.json`; the original `source.mp4` and combined ZIPs are never used.
- `.github/workflows/telegram-shorts-publisher.yml` checks the queue every 5 minutes and also runs when the queue is updated. Only entries with `approved: true` and `status: pending` are eligible; scheduled entries are sent when due.
- `telegram_shorts_publisher.py` downloads the exact selected Release package, validates its ZIP paths, extracts the MP4 and reads the matching metadata JSON. It builds the Telegram caption from title, description, and hashtags.
- Telegram video captions are limited to 1,024 characters. When the full caption is longer, the video is sent with the first part and the remaining text is sent as reply messages, preserving the full caption text.
- Telegram Bot API currently accepts uploaded videos up to 50 MB. If an extracted MP4 is larger, that queue item is marked `error` and is not posted; the worker does not silently reduce video quality.
- Create these Actions Secrets in this repository (they are separate from secrets in the Telegram bridge repository):
  - `TELEGRAM_BOT_TOKEN`: the existing Jyotirling Shivmath Publisher bot token.
  - `TELEGRAM_CHANNEL_ID`: `@jyotirlingshivmath`.
  - `SOURCE_REPOSITORY_TOKEN`: optional; only required if the Friday Release source repository becomes private.
- The bot must remain an administrator of the Telegram Channel with the Post Messages permission. The existing Channel-to-private-chat bridge remains separate and unchanged.

