# Multi-Platform Publishing Dashboard

## Product direction

Build one independent publishing dashboard with a shared media/review workflow and isolated platform adapters. Facebook is the first working integration. YouTube, Rumble, and future platforms appear as planned destinations but remain disconnected until their own integration is implemented and tested.

## Safety and repository boundaries

- Work only in this repository: `lettermanagementorthosgpgi-coder/jyotirling-shorts-review-dashboard`.
- Do not modify the existing YouTube uploader, Shorts Creator, or Live Scheduler repositories, workflows, OAuth settings, or credentials.
- Do not publish automatically. Every publish action must require an explicit user action and a clear final confirmation.
- Never put access tokens, app secrets, passwords, or private keys in browser code, Git history, logs, or uploaded artifacts.
- Keep platform credentials server-side. Browser code must call this dashboard's authenticated backend.
- Keep each platform adapter isolated so a failure or change in one platform cannot affect another.

## Initial platform navigation

- Facebook: first integration; Page publishing and Reels workflow.
- YouTube: planned; connect later as a separate adapter.
- Rumble: planned; confirm supported upload/API workflow before implementation.
- Other platforms: add only after confirming their official publishing method and permissions.

## Facebook-first implementation sequence

1. Build the platform selector and Facebook publishing workspace.
2. Add secure server-side configuration for the Meta app and Page authorization. Do not accept tokens pasted into the UI.
3. Add media selection/import, video preview, caption/title fields, and platform-specific validation.
4. Implement the Facebook Reels upload lifecycle on the server, including resumable/binary transfer where required.
5. Show upload progress and the resulting Facebook media ID/status.
6. Keep the final publish/finish action behind an explicit confirmation.
7. Test with a non-public/draft-safe workflow where Meta supports it; otherwise use a clearly confirmed test publication.

## Shared workflow planned for all platforms

- Select one or more destinations.
- Review the media and platform-specific title/caption/description/tags.
- Validate file type, size, duration, and required fields per destination.
- Show a per-platform readiness state.
- Require explicit approval before publishing.
- Track each destination independently: queued, uploading, published, failed, or needs attention.
- Store platform post IDs and public URLs when returned.

## Architecture

- Shared dashboard UI: media selection, preview, metadata editor, approval, schedule, and history.
- Platform adapter interface: validation, authorization status, upload, publish/finalize, and status lookup.
- Facebook adapter first; future adapters must not share or reuse another platform's credentials.
- Server-side job/queue layer for long-running uploads and retries.
- Persistent database/storage for media metadata, approval records, upload state, and audit history.
- HTTPS and authenticated dashboard access are required before production use.

## Current status

This document records the agreed direction. The current static dashboard is only a UI foundation; it is not yet a working uploader. Facebook API upload and production hosting must not be described as operational until implemented and tested end-to-end.
