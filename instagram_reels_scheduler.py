import base64
import io
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone, timedelta

API = "https://api.github.com"
GRAPH = os.getenv("META_GRAPH_VERSION", "v27.0")
REPO = os.environ["GITHUB_REPOSITORY"]
SOURCE_REPO = os.getenv("SOURCE_REPOSITORY", "lettermanagementorthosgpgi-coder/jyotirlingshivmathlive")
GH_TOKEN = os.environ["GH_TOKEN"]
IG_TOKEN = os.environ["INSTAGRAM_ACCESS_TOKEN"]
IG_ID = os.environ["INSTAGRAM_BUSINESS_ACCOUNT_ID"]
QUEUE_PATH = "instagram_queue/queue.json"
MAX_ZIP_BYTES = 180 * 1024 * 1024
MAX_VIDEO_BYTES = 150 * 1024 * 1024

def request_json(url, method="GET", data=None, headers=None, timeout=180):
    h = {"User-Agent": "Jyotirling-Instagram-Reels-Scheduler", "Accept": "application/json"}
    if headers:
        h.update(headers)
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    if body is not None:
        h.setdefault("Content-Type", "application/json; charset=utf-8")
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1500]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc

def gh(path, method="GET", data=None):
    try:
        return request_json(API + path, method, data, {
            "Authorization": "Bearer " + GH_TOKEN,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
    except RuntimeError as exc:
        if "HTTP 404:" in str(exc) and method == "GET":
            return None
        raise

def load_queue():
    path = f"/repos/{REPO}/contents/{QUEUE_PATH}"
    current = gh(path)
    if not current:
        return {"queue": []}
    raw = base64.b64decode(current["content"])
    obj = json.loads(raw.decode("utf-8"))
    if not isinstance(obj.get("queue"), list):
        raise RuntimeError("Instagram queue format must be { queue: [...] }.")
    return obj

def save_queue(obj):
    path = f"/repos/{REPO}/contents/{QUEUE_PATH}"
    latest = gh(path)
    payload = {
        "message": "Update Instagram Reels publishing queue",
        "content": base64.b64encode(json.dumps(obj, ensure_ascii=False, indent=2).encode()).decode(),
        "branch": "main",
    }
    if latest and latest.get("sha"):
        payload["sha"] = latest["sha"]
    gh(path, "PUT", payload)

def source_headers(accept="application/vnd.github+json"):
    h = {"Accept": accept, "User-Agent": "Jyotirling-Instagram-Reels-Scheduler"}
    source_token = os.getenv("SOURCE_REPOSITORY_TOKEN", "")
    if source_token:
        h["Authorization"] = "Bearer " + source_token
    return h

def download_package(item):
    tag = urllib.parse.quote(str(item["release_tag"]), safe="")
    release_url = f"{API}/repos/{SOURCE_REPO}/releases/tags/{tag}"
    release = request_json(release_url, headers=source_headers())
    asset = next((a for a in release.get("assets", []) if int(a.get("id", -1)) == int(item["asset_id"])), None)
    if not asset:
        raise RuntimeError("Selected Short ZIP was not found in the source Release.")
    req = urllib.request.Request(asset["url"], headers=source_headers("application/octet-stream"))
    with urllib.request.urlopen(req, timeout=300) as response:
        archive_bytes = response.read(MAX_ZIP_BYTES + 1)
    if len(archive_bytes) > MAX_ZIP_BYTES:
        raise RuntimeError("Short ZIP exceeds the configured size limit.")
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        names = []
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or any(p == ".." for p in name.split("/")):
                raise RuntimeError("Unsafe ZIP member path rejected.")
            if info.file_size > MAX_VIDEO_BYTES:
                raise RuntimeError("A ZIP member exceeds the configured size limit.")
            if not info.is_dir():
                names.append(name)
        metadata_names = [n for n in names if n.lower().endswith("_metadata.json")]
        if len(metadata_names) != 1:
            raise RuntimeError("Package must contain exactly one *_metadata.json file.")
        metadata = json.loads(archive.read(metadata_names[0]).decode("utf-8-sig"))
        video_name = str(metadata.get("video_file", "")).replace("\\", "/")
        if video_name not in names or not video_name.lower().endswith(".mp4"):
            raise RuntimeError("Metadata video_file does not identify a safe MP4.")
        video = archive.read(video_name)
        if not video or len(video) > MAX_VIDEO_BYTES:
            raise RuntimeError("MP4 is empty or exceeds the configured size limit.")
        return video, metadata

def build_caption(item, metadata):
    caption = str(item.get("description") or metadata.get("description") or "").strip()
    raw = metadata.get("hashtags") or metadata.get("hash_tags") or metadata.get("hashtag") or item.get("hashtags") or []
    if isinstance(raw, str):
        values = re.findall(r"#[^\s,;]+|[^,;\n]+", raw)
    elif isinstance(raw, (list, tuple)):
        values = raw
    else:
        values = []
    existing = {x.casefold() for x in re.findall(r"#[^\s#]+", caption)}
    additions = []
    for value in values:
        value = str(value).strip().strip(",;")
        if not value:
            continue
        value = "#" + re.sub(r"\s+", "", value.lstrip("#"))
        value = value.rstrip(".,!?;:")
        if len(value) > 1 and value.casefold() not in existing:
            additions.append(value)
            existing.add(value.casefold())
    if additions:
        caption = (caption + "\n\n" if caption else "") + " ".join(additions)
    return caption[:2200]

def graph_url(path, params=None):
    url = f"https://graph.facebook.com/{GRAPH}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return url

def graph_get(path, params):
    return request_json(graph_url(path, params), timeout=180)

def graph_post(path, params):
    return request_json(graph_url(path, params), method="POST", timeout=600)

class InstagramUploadError(RuntimeError):
    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics

def publish_reel(item):
    video, metadata = download_package(item)
    caption = build_caption(item, metadata)

    # Instagram's publishing API publishes immediately; this worker waits
    # until scheduled_at, then performs the publish operation.
    container = graph_post(f"{IG_ID}/media", {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": caption,
        "access_token": IG_TOKEN,
    })
    container_id = str(container.get("id", ""))
    upload_uri = container.get("uri") or (
        f"https://rupload.facebook.com/ig-api-upload/{container_id}"
        if container_id else ""
    )
    if not container_id or not upload_uri:
        raise RuntimeError("Instagram did not return a valid resumable upload container.")

    # Transfer the MP4 in resumable 8 MiB chunks. A single 64 MiB request
    # was rejected by Meta with ProcessingFailedError; offsets let us isolate
    # the exact failing chunk and avoid one oversized request.
    chunk_size = 8 * 1024 * 1024
    upload_started = time.time()
    upload_host = urllib.parse.urlparse(upload_uri).hostname or "unknown"
    upload_path = urllib.parse.urlparse(upload_uri).path
    upload_diag = {
        "stage": "resumable_video_transfer",
        "container_id": container_id,
        "video_bytes": len(video),
        "video_sha256": hashlib.sha256(video).hexdigest(),
        "upload_host": upload_host,
        "upload_path": upload_path,
        "chunk_size": chunk_size,
        "chunks_total": (len(video) + chunk_size - 1) // chunk_size,
        "chunks_uploaded": 0,
    }
    offset = 0
    while offset < len(video):
        chunk = video[offset:offset + chunk_size]
        headers = {
            "Authorization": "OAuth " + IG_TOKEN,
            "offset": str(offset),
            "file_size": str(len(video)),
            "Content-Type": "application/octet-stream",
        }
        req = urllib.request.Request(upload_uri, data=chunk, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=600) as response:
                raw_upload = response.read()
                upload_diag["http_status"] = response.status
                upload_diag["response_headers"] = {
                    key: response.headers.get(key)
                    for key in ("x-fb-trace-id", "x-fb-request-id", "x-fb-rev", "content-type", "date")
                    if response.headers.get(key)
                }
                upload_result = json.loads(raw_upload.decode("utf-8")) if raw_upload else {}
        except urllib.error.HTTPError as exc:
            raw_error = exc.read().decode("utf-8", errors="replace")[:4000]
            upload_diag.update({
                "http_status": exc.code,
                "failed_offset": offset,
                "failed_chunk_bytes": len(chunk),
                "chunks_uploaded": offset // chunk_size,
                "elapsed_seconds": round(time.time() - upload_started, 2),
                "response_headers": {
                    key: exc.headers.get(key)
                    for key in ("x-fb-trace-id", "x-fb-request-id", "x-fb-rev", "content-type", "date")
                    if exc.headers.get(key)
                },
            })
            try:
                upload_diag["meta_error"] = json.loads(raw_error)
            except Exception:
                upload_diag["response_body"] = raw_error
            # Ask Meta how many bytes it actually received before deciding
            # whether a later retry can resume safely.
            try:
                upload_diag["container_status_after_failure"] = graph_get(container_id, {
                    "fields": "id,status,status_code,video_status",
                    "access_token": IG_TOKEN,
                })
            except Exception as status_exc:
                upload_diag["container_status_check_error"] = type(status_exc).__name__ + ": " + str(status_exc)[:500]
            raise InstagramUploadError(
                "Instagram video transfer failed at byte offset " + str(offset) +
                " (chunk " + str(len(chunk)) + " bytes), HTTP " + str(exc.code) + ": " + raw_error,
                upload_diag,
            ) from exc
        except Exception as exc:
            upload_diag.update({
                "failed_offset": offset,
                "failed_chunk_bytes": len(chunk),
                "chunks_uploaded": offset // chunk_size,
                "elapsed_seconds": round(time.time() - upload_started, 2),
                "network_error": type(exc).__name__ + ": " + str(exc)[:500],
            })
            raise InstagramUploadError(
                "Instagram video transfer failed at byte offset " + str(offset) +
                ": " + type(exc).__name__ + ": " + str(exc)[:500],
                upload_diag,
            ) from exc
        if upload_result.get("success") is False:
            upload_diag.update({
                "failed_offset": offset,
                "failed_chunk_bytes": len(chunk),
                "chunks_uploaded": offset // chunk_size,
                "response": upload_result,
                "elapsed_seconds": round(time.time() - upload_started, 2),
            })
            raise InstagramUploadError("Instagram rejected a resumable video chunk.", upload_diag)
        upload_diag["chunks_uploaded"] = upload_diag["chunks_uploaded"] + 1
        # Meta exposes the authoritative received-byte count in the
        # container status. Use it for the next offset rather than assuming
        # the previous request advanced by exactly the submitted chunk size.
        try:
            current_status = graph_get(container_id, {
                "fields": "id,status,status_code,video_status",
                "access_token": IG_TOKEN,
            })
            upload_diag["last_container_status"] = current_status
            transferred = int(
                ((current_status.get("video_status") or {}).get("uploading_phase") or {}).get("bytes_transferred", -1)
            )
        except Exception as status_exc:
            upload_diag["failed_offset"] = offset
            upload_diag["elapsed_seconds"] = round(time.time() - upload_started, 2)
            upload_diag["status_check_error"] = type(status_exc).__name__ + ": " + str(status_exc)[:500]
            raise InstagramUploadError("Could not verify Instagram's received-byte offset: " + str(status_exc)[:500], upload_diag) from status_exc
        if transferred < 0 or transferred <= offset or transferred > offset + len(chunk):
            upload_diag["failed_offset"] = offset
            upload_diag["server_bytes_transferred"] = transferred
            upload_diag["elapsed_seconds"] = round(time.time() - upload_started, 2)
            raise InstagramUploadError("Instagram returned an unexpected received-byte offset: " + str(transferred), upload_diag)
        offset = transferred
    upload_diag["elapsed_seconds"] = round(time.time() - upload_started, 2)
    upload_diag["response"] = {"success": True, "chunks_uploaded": upload_diag["chunks_uploaded"]}

    # Wait for Meta to finish processing the Reel container.
    deadline = time.time() + 15 * 60
    last_status = {}
    while time.time() < deadline:
        last_status = graph_get(container_id, {
            "fields": "status_code,status",
            "access_token": IG_TOKEN,
        })
        code = str(last_status.get("status_code", "")).upper()
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram Reel processing failed: " + json.dumps(last_status)[:1000])
        time.sleep(15)
    else:
        raise RuntimeError("Instagram Reel processing timed out: " + json.dumps(last_status)[:1000])

    published = graph_post(f"{IG_ID}/media_publish", {
        "creation_id": container_id,
        "access_token": IG_TOKEN,
    })
    media_id = str(published.get("id", ""))
    if not media_id:
        raise RuntimeError("Instagram did not confirm publishing: " + json.dumps(published)[:1000])
    return {"instagram_container_id": container_id, "instagram_media_id": media_id}

def parse_time(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include a timezone.")
    return dt.astimezone(timezone.utc)

def main():
    if not IG_TOKEN or not IG_ID:
        raise RuntimeError("Missing INSTAGRAM_ACCESS_TOKEN or INSTAGRAM_BUSINESS_ACCOUNT_ID GitHub Secret.")

    obj = load_queue()
    entries = obj["queue"]
    now = datetime.now(timezone.utc)
    ready = []

    for item in entries:
        if item.get("status") != "pending" or item.get("approved") is not True:
            continue
        mode = item.get("publish_mode", "scheduled")
        if mode == "now":
            try:
                created = parse_time(item["created_at"])
                if now - created > timedelta(minutes=30):
                    item["status"] = "error"
                    item["error"] = "Immediate item is older than 30 minutes; skipped to prevent an unexpected late publication."
                    item["processed_at"] = now.isoformat()
                    save_queue(obj)
                    continue
            except Exception as exc:
                item["status"] = "error"
                item["error"] = "Invalid created_at: " + str(exc)[:500]
                item["processed_at"] = now.isoformat()
                save_queue(obj)
                continue
            ready.append(item)
            continue

        try:
            scheduled = parse_time(item["scheduled_at"])
        except Exception as exc:
            item["status"] = "error"
            item["error"] = "Invalid scheduled_at: " + str(exc)[:500]
            item["processed_at"] = now.isoformat()
            save_queue(obj)
            continue

        if scheduled <= now:
            ready.append(item)

    ready.sort(key=lambda x: str(x.get("scheduled_at") or x.get("created_at") or ""))

    if not ready:
        print("No approved Instagram items are due.")
        return

    for index, item in enumerate(ready):
        item["status"] = "uploading"
        item["started_at"] = datetime.now(timezone.utc).isoformat()
        save_queue(obj)
        try:
            result = publish_reel(item)
            item.update(result)
            item["status"] = "published"
            item["processed_at"] = datetime.now(timezone.utc).isoformat()
            item["message"] = "Instagram confirmed Reel publishing."
            print(item["message"], item.get("asset_name"), item.get("instagram_media_id"))
        except Exception as exc:
            item["status"] = "error"
            item["error"] = str(exc)[:1800]
            if isinstance(exc, InstagramUploadError):
                item["upload_diagnostics"] = exc.diagnostics
                print("INSTAGRAM UPLOAD DIAGNOSTICS", json.dumps(exc.diagnostics, ensure_ascii=False)[:5000])
            item["processed_at"] = datetime.now(timezone.utc).isoformat()
            print("INSTAGRAM REEL ERROR", item.get("asset_name"), item["error"])
        save_queue(obj)
        if index < len(ready) - 1:
            print("Waiting 2 minutes before processing the next Instagram Reel.")
            time.sleep(120)

if __name__ == "__main__":
    main()
