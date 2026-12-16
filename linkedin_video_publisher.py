import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

API = "https://api.github.com"
SOURCE_REPO = os.getenv("SOURCE_REPOSITORY", "lettermanagementorthosgpgi-coder/jyotirlingshivmathlive")
GH_TOKEN = os.environ["GH_TOKEN"]
LINKEDIN_TOKEN = os.environ["LINKEDIN_ACCESS_TOKEN"]
LINKEDIN_VERSION = os.getenv("LINKEDIN_VERSION", "202611")
RELEASE_TAG = os.environ["RELEASE_TAG"]
ASSET_NAME = os.environ["ASSET_NAME"]
CAPTION_OVERRIDE = os.getenv("POST_CAPTION", "").strip()
TITLE_OVERRIDE = os.getenv("VIDEO_TITLE", "").strip()
CONFIRM_PUBLIC = os.getenv("CONFIRM_PUBLIC", "").lower() == "true"
MAX_ZIP_BYTES = 180 * 1024 * 1024
MAX_VIDEO_BYTES = 150 * 1024 * 1024

def request(url, method="GET", data=None, headers=None, timeout=300):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    h = {"User-Agent": "Jyotirling-LinkedIn-Video-Publisher"}
    if headers:
        h.update(headers)
    if body is not None:
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1200]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc

def github_headers(accept="application/vnd.github+json"):
    return {
        "Authorization": "Bearer " + GH_TOKEN,
        "Accept": accept,
        "X-GitHub-Api-Version": "2022-11-28",
    }

def linkedin_headers():
    return {
        "Authorization": "Bearer " + LINKEDIN_TOKEN,
        "Linkedin-Version": LINKEDIN_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
        "Accept": "application/json",
    }

def download_selected_video():
    encoded_tag = urllib.parse.quote(RELEASE_TAG, safe="")
    _, _, raw = request(
        f"{API}/repos/{SOURCE_REPO}/releases/tags/{encoded_tag}",
        headers=github_headers()
    )
    release = json.loads(raw.decode("utf-8"))
    asset = next((a for a in release.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset:
        available = [a.get("name") for a in release.get("assets", []) if a.get("name", "").endswith("_package.zip")]
        raise RuntimeError(f"Package {ASSET_NAME!r} was not found in release {RELEASE_TAG!r}. Available packages: {', '.join(available[:30])}")
    _, _, archive_bytes = request(asset["url"], headers=github_headers("application/octet-stream"), timeout=300)
    if len(archive_bytes) > MAX_ZIP_BYTES:
        raise RuntimeError("Selected ZIP exceeds the 180 MB safety limit.")

    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        files = []
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or any(part == ".." for part in name.split("/")):
                raise RuntimeError("Unsafe ZIP member path rejected.")
            if info.file_size > MAX_VIDEO_BYTES:
                raise RuntimeError("A ZIP member exceeds the 150 MB video limit.")
            if not info.is_dir():
                files.append(name)
        metadata_files = [n for n in files if n.lower().endswith("_metadata.json")]
        if len(metadata_files) != 1:
            raise RuntimeError("Short package must contain exactly one *_metadata.json file.")
        metadata = json.loads(archive.read(metadata_files[0]).decode("utf-8-sig"))
        video_name = str(metadata.get("video_file", "")).replace("\\", "/")
        if video_name not in files or not video_name.lower().endswith(".mp4"):
            raise RuntimeError("Metadata video_file does not identify an MP4 inside this package.")
        video = archive.read(video_name)

    if not video or len(video) < 75 * 1024 or len(video) > MAX_VIDEO_BYTES:
        raise RuntimeError("MP4 size is outside LinkedIn's supported 75 KB–150 MB test limit.")
    return video, metadata

def linkedin_json(url, method="POST", payload=None, timeout=300):
    status, headers, raw = request(url, method, payload, linkedin_headers(), timeout)
    try:
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        data = {"raw": raw.decode("utf-8", errors="replace")[:500]}
    return status, headers, data

def resolve_author():
    _, _, raw = request(
        "https://api.linkedin.com/v2/userinfo",
        headers={"Authorization": "Bearer " + LINKEDIN_TOKEN, "Accept": "application/json"},
    )
    profile = json.loads(raw.decode("utf-8"))
    sub = str(profile.get("sub", "")).strip()
    if not sub or not re.fullmatch(r"[A-Za-z0-9_-]+", sub):
        raise RuntimeError("LinkedIn did not return a valid authenticated member subject.")
    return "urn:li:person:" + sub

def upload_video(video, author):
    init_payload = {"initializeUploadRequest": {
        "owner": author,
        "fileSizeBytes": len(video),
        "uploadCaptions": False,
        "uploadThumbnail": False,
    }}
    status, _, response = linkedin_json(
        "https://api.linkedin.com/rest/videos?action=initializeUpload",
        payload=init_payload,
    )
    value = response.get("value") or response
    video_urn = value.get("video")
    instructions = value.get("uploadInstructions") or []
    upload_token = value.get("uploadToken", "")
    if status != 200 or not video_urn or not instructions:
        raise RuntimeError("LinkedIn video upload initialization failed: " + json.dumps(response)[:1000])

    uploaded_part_ids = []
    for index, part in enumerate(instructions, start=1):
        first = int(part["firstByte"])
        last = int(part["lastByte"])
        if first < 0 or last < first or last >= len(video):
            raise RuntimeError("LinkedIn returned an invalid video byte range.")
        chunk = video[first:last + 1]
        req = urllib.request.Request(
            part["uploadUrl"], data=chunk, method="PUT",
            headers={"Content-Type": "application/octet-stream", "Content-Length": str(len(chunk))}
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as upload_response:
                code = upload_response.status
                etag = upload_response.headers.get("ETag") or upload_response.headers.get("etag")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:800]
            raise RuntimeError(f"LinkedIn video part {index}/{len(instructions)} failed, HTTP {exc.code}: {detail}") from exc
        if code not in (200, 201, 202) or not etag:
            raise RuntimeError(f"LinkedIn video part {index}/{len(instructions)} did not return a successful ETag.")
        uploaded_part_ids.append(etag.strip().strip('"'))
        print(f"Video upload part {index}/{len(instructions)}: complete")

    finalize_payload = {"finalizeUploadRequest": {
        "video": video_urn,
        "uploadToken": upload_token,
        "uploadedPartIds": uploaded_part_ids,
    }}
    status, _, response = linkedin_json(
        "https://api.linkedin.com/rest/videos?action=finalizeUpload",
        payload=finalize_payload,
    )
    if status != 200:
        raise RuntimeError("LinkedIn video finalization failed: " + json.dumps(response)[:1000])
    return video_urn

def wait_until_video_available(video_urn):
    encoded = urllib.parse.quote(video_urn, safe="")
    deadline = time.time() + 900
    while time.time() < deadline:
        _, _, response = linkedin_json(
            f"https://api.linkedin.com/rest/videos/{encoded}",
            method="GET",
        )
        state = str(response.get("status", "")).upper()
        print("LinkedIn video processing status:", state or "unknown")
        if state == "AVAILABLE":
            return
        if state == "PROCESSING_FAILED":
            raise RuntimeError("LinkedIn video processing failed: " + str(response.get("processingFailureReason", "no reason returned")))
        time.sleep(20)
    raise RuntimeError("Timed out waiting for LinkedIn to finish processing the uploaded video.")

def publish_post(author, video_urn, metadata):
    title = (TITLE_OVERRIDE or str(metadata.get("title") or ASSET_NAME.replace("_package.zip", ""))).strip()[:200]
    commentary = CAPTION_OVERRIDE or str(metadata.get("description") or "").strip()
    if not commentary:
        commentary = title
    payload = {
        "author": author,
        "commentary": commentary,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "content": {"media": {"title": title, "id": video_urn}},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    status, headers, response = linkedin_json("https://api.linkedin.com/rest/posts", payload=payload)
    if status != 201:
        raise RuntimeError("LinkedIn post creation failed: " + json.dumps(response)[:1200])
    post_id = headers.get("x-restli-id") or headers.get("X-RestLi-Id")
    if not post_id:
        raise RuntimeError("LinkedIn returned HTTP 201 but did not provide a post ID.")
    return post_id

def main():
    if not CONFIRM_PUBLIC:
        raise RuntimeError("Safety confirmation is false. Set confirm_public=true only after approving this test Short for public publication.")
    if not LINKEDIN_TOKEN:
        raise RuntimeError("LINKEDIN_ACCESS_TOKEN secret is missing.")
    if not ASSET_NAME.endswith("_package.zip") or "/" in ASSET_NAME or "\\" in ASSET_NAME:
        raise RuntimeError("asset_name must be a package ZIP filename such as short_01_package.zip.")

    print("Selected source release:", RELEASE_TAG)
    print("Selected package:", ASSET_NAME)
    video, metadata = download_selected_video()
    print("Selected MP4 bytes:", len(video))
    author = resolve_author()
    video_urn = upload_video(video, author)
    print("LinkedIn video upload finalized.")
    wait_until_video_available(video_urn)
    post_id = publish_post(author, video_urn, metadata)
    print("LinkedIn public video post: SUCCESS")
    print("Post ID:", post_id)
    print("Visibility: PUBLIC")
    print("Post URL: https://www.linkedin.com/feed/update/" + post_id + "/")

if __name__ == "__main__":
    main()
