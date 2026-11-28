# GitHub-only Facebook Reels setup

This setup uses GitHub Pages for the one-file dashboard and GitHub Actions as the worker. No Render account or external backend is required.

## 1. Add Facebook Page secrets

In the private repository `lettermanagementorthosgpgi-coder/jyotirling-shorts-review-dashboard`:

1. Open **Settings → Secrets and variables → Actions**.
2. Choose **New repository secret**.
3. Add `FACEBOOK_PAGE_ACCESS_TOKEN` with the Page Access Token for Page ID `220330131330351`.
4. Add `FACEBOOK_PAGE_ID` with value `220330131330351`.
5. Add `SOURCE_REPOSITORY_TOKEN` with Contents: Read access to `lettermanagementorthosgpgi-coder/jyotirlingshivmathlive`. The Live repository is private, so this secret is required. You may use the same fine-grained token that the dashboard browser uses.

Do not paste the Facebook Page Token into ChatGPT, the HTML file, the queue JSON, or a commit.

## 2. Create the browser GitHub token

Create a Fine-grained Personal Access Token with selected access to both repositories:
- Dashboard repository: **Contents: Read and write**, **Actions: Read and write**.
- Live source repository: **Contents: Read-only**.

The dashboard page uses this token to read the source Release, write the approved queue, and dispatch the workflow. Enter it directly in the dashboard page. It is stored in the browser only if the remember option is selected; otherwise it stays in session storage.

## 3. Publishing flow

1. Open `https://jyotirlingshivmath.in/facebook-upload.html`.
2. Connect GitHub using the Fine-grained token.
3. Choose Friday Release and load individual ZIPs.
4. Preview each Short and edit its title and caption.
5. Choose **Publish now** or a future date/time.
6. Press **Approve & Add to Facebook Queue** only when the Short is ready.
7. The page writes an approved queue entry and requests an immediate GitHub Actions run.
8. GitHub Actions downloads the ZIP, uploads its MP4 through Meta's Page Reels API, and updates the queue status/history.

The worker also runs every 30 minutes as a fallback. For scheduled publishing, the worker submits the Reel to Meta with `video_state=SCHEDULED` and `scheduled_publish_time`; Meta handles the actual release time. Immediate publishing uses `video_state=PUBLISHED`.

## 4. Important boundaries

- The current branch is a draft pull request and is not live until reviewed and merged.
- The website HTML must be copied to the website repository by the owner after the dashboard branch is ready.
- The existing YouTube uploader and Live repository must not be changed.
- Never re-run an item marked `uploading` or `error` blindly. Check the Facebook Page first to avoid duplicate publication.
- A successful HTTP upload alone is not enough: the worker requires Meta's final response before marking an item scheduled/published.
- GitHub Actions schedule times are not exact. Meta's own scheduled publishing is used for the actual publication time.
