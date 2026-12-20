import base64
import io
import hashlib
import http.client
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

def upload_local_video_file(upload_uri, upload_path, token, file_size):
    """Stream a local MP4 to Meta's returned Instagram resumable-upload URI."""
    parsed = urllib.parse.urlsplit(upload_uri)
    if parsed.scheme != "https" or parsed.hostname != "rupload.facebook.com":
        raise RuntimeError("Meta returned an unexpected Instagram upload host or scheme.")
    if not parsed.path.startswith("/ig-api-upload/") or not parsed.path.rsplit("/", 1)[-1]:
        raise RuntimeError("Meta returned an invalid Instagram resumable-upload path.")

    target = urllib.parse.urlunsplit(("", "", parsed.path, parsed.query, ""))
    connection = http.client.HTTPSConnection(parsed.hostname, timeout=900)
    headers = {
        "Authorization": "OAuth " + token,
        "offset": "0",
        "file_size": str(file_size),
        "Content-Type": "application/octet-stream",
        "Content-Length": str(file_size),
        "User-Agent": "Jyotirling-Instagram-Reels-Scheduler/1.0",
    }
    try:
        connection.putrequest("POST", target, skip_accept_encoding=True)
        for name, value in headers.items():
            connection.putheader(name, value)
        connection.endheaders()
        sent = 0
        with open(upload_path, "rb") as video_file:
            while True:
                chunk = video_file.read(1024 * 1024)
                if not chunk:
                    break
                connection.send(chunk)
                sent += len(chunk)
        if sent != file_size:
            raise RuntimeError(
                f"Local MP4 size changed during upload (expected {file_size}, sent {sent})."
            )
        response = connection.getresponse()
        raw = response.read()
        response_headers = {key.lower(): value for key, value in response.getheaders()}
        return response.status, response_headers, raw, sent
    finally:
        connection.close()


class InstagramUploadError(RuntimeError):
    def __init__(self, message, diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


def container_upload_progress(status):
    """Return bytes transferred from Meta's container status, if reported."""
    video_status = status.get("video_status") or {}
    phase = video_status.get("uploading_phase") or {}
    value = phase.get("bytes_transferred")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def wait_for_reel_processing(container_id, timeout_seconds=600, poll_seconds=30):
    """Poll Meta until the container is ready; never publish an unfinished Reel."""
    deadline = time.time() + timeout_seconds
    last_status = {}
    while time.time() < deadline:
        last_status = graph_get(container_id, {
            "fields": "id,status,status_code,video_status",
            "access_token": IG_TOKEN,
        })
        code = str(last_status.get("status_code") or last_status.get("status") or "").upper()
        if code == "FINISHED":
            return last_status
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError("Instagram Reel processing failed: " + json.dumps(last_status)[:1500])
        time.sleep(poll_seconds)
    raise RuntimeError("Instagram Reel processing timed out: " + json.dumps(last_status)[:1500])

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
    upload_uri = str(container.get("uri") or "")
    print("INSTAGRAM CONTAINER RESPONSE", json.dumps({
        "response_keys": sorted(container.keys()),
        "container_id_present": bool(container_id),
        "uri_returned_by_meta": bool(container.get("uri")),
        "upload_host": urllib.parse.urlparse(upload_uri).hostname or None,
        "upload_path": urllib.parse.urlparse(upload_uri).path or None,
    }, ensure_ascii=False))
    if not container_id or not upload_uri:
        raise RuntimeError("Instagram did not return a valid resumable upload container.")

    # Instagram's documented rupload example sends the complete MP4
    # in one POST with offset=0. Re-encode to a conservative, broadly
    # compatible MP4 before upload; do not split the request into chunks.
    import subprocess
    import tempfile
    import atexit
    import shutil
    # Keep the converted MP4 alive until the binary upload and processing
    # checks finish. TemporaryDirectory's with-block previously deleted it
    # before upload_local_video_file() could open the path.
    temp_dir = tempfile.mkdtemp(prefix="instagram_reel_")
    atexit.register(shutil.rmtree, temp_dir, ignore_errors=True)
    source_path = os.path.join(temp_dir, "source.mp4")
    upload_path = os.path.join(temp_dir, "instagram_ready.mp4")
    with open(source_path, "wb") as source_file:
        source_file.write(video)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate",
         "-of", "json", source_path],
        capture_output=True, text=True, timeout=60
    )
    if probe.returncode != 0:
        raise RuntimeError("Source MP4 failed ffprobe validation: " + probe.stderr[-1000:])
    source_probe = json.loads(probe.stdout or "{}")
    video_stream = next((x for x in source_probe.get("streams", []) if x.get("codec_type") == "video"), None)
    if not video_stream:
        raise RuntimeError("Source package contains no valid video stream.")
    encode = subprocess.run(
        ["ffmpeg", "-y", "-i", source_path, "-map", "0:v:0", "-map", "0:a:0?",
         "-vf", "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,fps=30",
         "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "baseline", "-level:v", "3.1",
         "-pix_fmt", "yuv420p", "-crf", "24", "-maxrate", "2500k", "-bufsize", "5000k",
         "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
         "-movflags", "+faststart", upload_path],
        capture_output=True, text=True, timeout=900
    )
    if encode.returncode != 0 or not os.path.exists(upload_path):
        raise RuntimeError("Instagram-compatible MP4 conversion failed: " + encode.stderr[-1500:])
    ready_video_size = os.path.getsize(upload_path)
    upload_probe_result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate",
         "-of", "json", upload_path],
        capture_output=True, text=True, timeout=60
    )
    if upload_probe_result.returncode != 0:
        raise RuntimeError("Prepared Instagram MP4 failed ffprobe validation: " + upload_probe_result.stderr[-1000:])
    upload_probe = json.loads(upload_probe_result.stdout or "{}")
    ready_video_hash = hashlib.sha256()
    with open(upload_path, "rb") as ready_file:
        for chunk in iter(lambda: ready_file.read(1024 * 1024), b""):
            ready_video_hash.update(chunk)
    upload_diag = {
        "stage": "resumable_video_transfer",
        "container_id": container_id,
        "source_video_bytes": len(video),
        "source_video_sha256": hashlib.sha256(video).hexdigest(),
        "upload_video_bytes": ready_video_size,
        "upload_video_sha256": ready_video_hash.hexdigest(),
        "source_probe": source_probe,
        "upload_probe": upload_probe,
        "upload_host": urllib.parse.urlparse(upload_uri).hostname or "unknown",
        "upload_path": urllib.parse.urlparse(upload_uri).path,
        "upload_method": "streamed_local_file_binary_post",
        "offset": 0,
    }
    upload_started = time.time()
    try:
        http_status, response_headers, raw_upload, bytes_sent = upload_local_video_file(
            upload_uri, upload_path, IG_TOKEN, ready_video_size
        )
        upload_diag["bytes_sent_from_runner"] = bytes_sent
        if http_status >= 400:
            raise urllib.error.HTTPError(
                upload_uri, http_status, "Instagram resumable upload failed",
                response_headers, io.BytesIO(raw_upload)
            )
        upload_diag["http_status"] = http_status
        upload_diag["response_headers"] = {
            key: response_headers.get(key) for key in
            ("x-fb-request-id", "x-fb-trace-id", "x-fb-rev", "x-fb-debug")
            if response_headers.get(key)
        }
        upload_result = json.loads(raw_upload.decode("utf-8")) if raw_upload else {}
        upload_diag["response"] = upload_result
    except urllib.error.HTTPError as exc:
        raw_error = exc.read().decode("utf-8", errors="replace")[:4000]
        upload_diag.update({
            "http_status": exc.code,
            "elapsed_seconds": round(time.time() - upload_started, 2),
            "response_body": raw_error,
            "response_headers": {
                key: exc.headers.get(key) for key in
                ("x-fb-request-id", "x-fb-trace-id", "x-fb-rev", "x-fb-debug")
                if exc.headers.get(key)
            },
        })
        # A transfer timeout can be ambiguous: Meta may have received the complete
        # file and still be processing it. Reconcile container state before failing.
        try:
            status_after_failure = graph_get(container_id, {
                "fields": "id,status,status_code,video_status",
                "access_token": IG_TOKEN,
            })
            upload_diag["container_status_after_failure"] = status_after_failure
            transferred = container_upload_progress(status_after_failure)
            upload_diag["bytes_transferred_reported"] = transferred
            code = str(status_after_failure.get("status_code") or status_after_failure.get("status") or "").upper()
            if code == "FINISHED":
                upload_diag["upload_reconciled"] = "container_already_finished"
            elif transferred is not None and transferred >= ready_video_size and code not in ("ERROR", "EXPIRED"):
                upload_diag["upload_reconciled"] = "full_file_received_processing_continues"
                print("Instagram received the full Reel despite the upload HTTP error; checking processing state.")
                wait_for_reel_processing(container_id)
            else:
                raise InstagramUploadError(
                    "Instagram full-file upload failed, HTTP " + str(exc.code) + ": " + raw_error,
                    upload_diag
                ) from exc
        except InstagramUploadError:
            raise
        except Exception as status_exc:
            upload_diag["container_status_lookup_error"] = str(status_exc)[:1000]
            raise InstagramUploadError(
                "Instagram full-file upload failed, HTTP " + str(exc.code) + ": " + raw_error,
                upload_diag
            ) from exc
        # Mark the transfer as reconciled so the common processing gate below runs.
        upload_result = {"success": True, "reconciled": True}
    upload_diag["elapsed_seconds"] = round(time.time() - upload_started, 2)
    if upload_result.get("success") is not True:
        # Do not blindly repeat the binary upload. A non-success response may
        # still follow a completed transfer; reconcile only if Meta reports all bytes.
        try:
            status_after_response = graph_get(container_id, {
                "fields": "id,status,status_code,video_status",
                "access_token": IG_TOKEN,
            })
            upload_diag["container_status_after_non_success"] = status_after_response
            transferred = container_upload_progress(status_after_response)
            code = str(status_after_response.get("status_code") or status_after_response.get("status") or "").upper()
            if code != "FINISHED" and not (
                transferred is not None and transferred >= ready_video_size and code not in ("ERROR", "EXPIRED")
            ):
                raise InstagramUploadError(
                    "Instagram did not confirm full-file upload: " + json.dumps(upload_result)[:1500],
                    upload_diag
                )
            if code != "FINISHED":
                wait_for_reel_processing(container_id)
        except InstagramUploadError:
            raise
        except Exception as status_exc:
            upload_diag["container_status_lookup_error"] = str(status_exc)[:1000]
            raise InstagramUploadError(
                "Instagram did not confirm full-file upload: " + json.dumps(upload_result)[:1500],
                upload_diag
            )

    # Only publish after Meta explicitly reports FINISHED. A complete byte transfer
    # is not itself proof that the Reel has finished processing.
    final_status = wait_for_reel_processing(container_id)
    upload_diag["final_container_status"] = final_status

    published = graph_post(f"{IG_ID}/media_publish", {
        "creation_id": container_id,
        "access_token": IG_TOKEN,
    })
    media_id = str(published.get("id", ""))
    if not media_id:
        raise RuntimeError("Instagram did not confirm publishing: " + json.dumps(published)[:1000])
    upload_diag["published_media_id"] = media_id
    return {
        "instagram_container_id": container_id,
        "instagram_media_id": media_id,
        "upload_diagnostics": upload_diag,
    }

def parse_time(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include a timezone.")
    return dt.astimezone(timezone.utc)

def instagram_preflight():
    """Read-only checks for the Instagram token and publishing account."""
    report = {"required_permissions": {}, "account_check": "not_checked"}
    try:
        permission_data = graph_get("me/permissions", {"access_token": IG_TOKEN})
        granted = {
            str(entry.get("permission")): str(entry.get("status", "")).lower()
            for entry in permission_data.get("data", [])
        }
        required = ("instagram_basic", "instagram_content_publish", "pages_read_engagement")
        report["required_permissions"] = {
            name: granted.get(name, "not_returned") for name in required
        }
        report["all_required_permissions_granted"] = all(
            granted.get(name) == "granted" for name in required
        )
    except Exception as exc:
        report["permissions_lookup_error"] = str(exc)[:800]

    try:
        account = graph_get(IG_ID, {
            "fields": "id,username",
            "access_token": IG_TOKEN,
        })
        report["account_check"] = {
            "accessible": True,
            "username": account.get("username"),
            "id_matches_configured_account": str(account.get("id", "")) == str(IG_ID),
        }
    except Exception as exc:
        report["account_check"] = {"accessible": False, "error": str(exc)[:800]}

    print("INSTAGRAM READ-ONLY PREFLIGHT", json.dumps(report, ensure_ascii=False))
    return report


def container_failure_code(item):
    """Return Meta's explicit terminal container code, if one was recorded."""
    diagnostics = item.get("upload_diagnostics") or {}
    for key in ("container_status_after_failure", "container_status_after_non_success"):
        status = diagnostics.get(key) or {}
        code = str(status.get("status_code") or status.get("status") or "").upper()
        if code in ("ERROR", "EXPIRED"):
            return code
    return ""


def is_safe_retry_candidate(item):
    """Retry only a failed binary-upload stage whose Meta container is terminal.

    Never retry a publishing-stage failure: media_publish can succeed even when
    its response is lost, so an automatic retry there could create a duplicate.
    """
    return (
        item.get("status") == "error"
        and not item.get("instagram_media_id")
        and int(item.get("retry_count") or 0) < 2
        and str((item.get("upload_diagnostics") or {}).get("stage") or "") == "resumable_video_transfer"
        and bool(container_failure_code(item))
    )


def main():
    if not IG_TOKEN or not IG_ID:
        raise RuntimeError("Missing INSTAGRAM_ACCESS_TOKEN or INSTAGRAM_BUSINESS_ACCOUNT_ID GitHub Secret.")

    instagram_preflight()
    obj = load_queue()
    entries = obj["queue"]
    now = datetime.now(timezone.utc)
    ready = []

    for item in entries:
        # A retry is safe only when Meta explicitly marked the previous upload
        # container ERROR/EXPIRED. Ambiguous states and publish-stage failures
        # remain untouched to prevent duplicate Reels.
        if item.get("approved") is True and is_safe_retry_candidate(item):
            try:
                retry_at = parse_time(item.get("retry_after") or now.isoformat())
            except Exception:
                retry_at = now
            if retry_at <= now:
                item["status"] = "pending"
                item["retry_count"] = int(item.get("retry_count") or 0) + 1
                item["retryable"] = False
                item["retry_started_at"] = now.isoformat()
                item.pop("retry_after", None)
                item["message"] = "Safe Instagram upload retry started after Meta reported a terminal container failure."
                save_queue(obj)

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
            print("INSTAGRAM SUCCESS DIAGNOSTICS", json.dumps(item.get("upload_diagnostics", {}), ensure_ascii=False)[:5000])
        except Exception as exc:
            item["status"] = "error"
            item["error"] = str(exc)[:1800]
            if isinstance(exc, InstagramUploadError):
                item["upload_diagnostics"] = exc.diagnostics
                print("INSTAGRAM UPLOAD DIAGNOSTICS", json.dumps(exc.diagnostics, ensure_ascii=False)[:5000])
            if is_safe_retry_candidate(item):
                item["retryable"] = True
                item["retry_after"] = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
                item["message"] = "Meta confirmed a terminal upload-container failure; a bounded safe retry is scheduled."
            else:
                item["retryable"] = False
            item["processed_at"] = datetime.now(timezone.utc).isoformat()
            print("INSTAGRAM REEL ERROR", item.get("asset_name"), item["error"])
        save_queue(obj)
        if index < len(ready) - 1:
            print("Waiting 2 minutes before processing the next Instagram Reel.")
            time.sleep(120)

if __name__ == "__main__":
    main()
