import base64
import io
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import PurePosixPath

API = "https://api.github.com"
REPO = os.environ["GITHUB_REPOSITORY"]
SOURCE_REPO = os.getenv("SOURCE_REPOSITORY", "lettermanagementorthosgpgi-coder/jyotirlingshivmathlive")
GH_TOKEN = os.environ["GH_TOKEN"]
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.getenv("TELEGRAM_CHANNEL_ID", "@jyotirlingshivmath")
QUEUE_PATH = "telegram_queue/queue.json"
MAX_ZIP_BYTES = 180 * 1024 * 1024
MAX_VIDEO_BYTES = 49_000_000
CAPTION_LIMIT = 1024
TEXT_LIMIT = 4000

def http_request(url, method="GET", data=None, headers=None, timeout=300):
    h = {"User-Agent": "Jyotirling-Telegram-Shorts-Publisher"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1600]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc

def gh(path, method="GET", payload=None):
    headers = {
        "Authorization": "Bearer " + GH_TOKEN,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    try:
        raw = http_request(API + path, method, body, headers, timeout=180)
    except RuntimeError as exc:
        if "HTTP 404:" in str(exc) and method == "GET":
            return None
        raise
    return json.loads(raw.decode("utf-8")) if raw else {}

def load_queue():
    current = gh(f"/repos/{REPO}/contents/{QUEUE_PATH}")
    if not current:
        return {"queue": []}
    obj = json.loads(base64.b64decode(current["content"]).decode("utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("queue"), list):
        raise RuntimeError("telegram_queue/queue.json must have the format {\"queue\": [...]} .")
    return obj

def save_queue(obj):
    path = f"/repos/{REPO}/contents/{QUEUE_PATH}"
    for attempt in range(4):
        latest = gh(path)
        payload = {
            "message": "Update Telegram Channel publishing queue",
            "content": base64.b64encode(json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")).decode("ascii"),
            "branch": "main",
        }
        if latest and latest.get("sha"):
            payload["sha"] = latest["sha"]
        try:
            gh(path, "PUT", payload)
            return
        except RuntimeError as exc:
            if "HTTP 409:" not in str(exc) or attempt == 3:
                raise
            time.sleep(1 + attempt)
    raise RuntimeError("Could not save Telegram queue after concurrent updates.")

def source_headers(accept="application/vnd.github+json"):
    headers = {"Accept": accept, "User-Agent": "Jyotirling-Telegram-Shorts-Publisher"}
    source_token = os.getenv("SOURCE_REPOSITORY_TOKEN", "").strip()
    if source_token:
        headers["Authorization"] = "Bearer " + source_token
    return headers


def compress_video_if_needed(video):
    if len(video) <= MAX_VIDEO_BYTES:
        return video, False

    target_bytes = 46_000_000
    with tempfile.TemporaryDirectory(prefix="jyotirling-telegram-") as temp_dir:
        input_path = os.path.join(temp_dir, "source.mp4")
        output_path = os.path.join(temp_dir, "compressed.mp4")
        with open(input_path, "wb") as handle:
            handle.write(video)

        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", input_path],
            check=True, capture_output=True, text=True, timeout=60
        )
        try:
            duration = float(probe.stdout.strip())
        except (TypeError, ValueError):
            raise RuntimeError("Could not determine MP4 duration for safe compression.")
        if not duration or duration <= 0:
            raise RuntimeError("MP4 duration is invalid; compression was not attempted.")

        total_bitrate = int(target_bytes * 8 / duration)
        video_bitrate = total_bitrate - 96000
        if video_bitrate < 250000:
            raise RuntimeError("Video is too long or complex to fit safely under Telegram's 50 MB limit.")

        for attempt in range(4):
            rate = max(250000, int(video_bitrate * (0.82 ** attempt)))
            if os.path.exists(output_path):
                os.remove(output_path)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", input_path,
                 "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264",
                 "-preset", "medium", "-pix_fmt", "yuv420p",
                 "-b:v", str(rate), "-maxrate", str(rate), "-bufsize", str(rate * 2),
                 "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
                 "-f", "mp4", output_path],
                check=True, capture_output=True, timeout=1200
            )
            size = os.path.getsize(output_path)
            if 0 < size <= MAX_VIDEO_BYTES:
                with open(output_path, "rb") as handle:
                    return handle.read(), True

    raise RuntimeError("Automatic compression could not bring the MP4 below Telegram's 50 MB limit. No Telegram post was made.")

def download_package(item):
    tag = urllib.parse.quote(str(item["release_tag"]), safe="")
    release = json.loads(http_request(
        f"{API}/repos/{SOURCE_REPO}/releases/tags/{tag}",
        headers=source_headers(),
        timeout=180
    ).decode("utf-8"))
    asset_id = int(item.get("asset_id", -1))
    asset_name = str(item.get("asset_name") or "")
    if not re.fullmatch(r"short_\d+_package\.zip", asset_name, re.I):
        raise RuntimeError("Only individual short_NN_package.zip assets can be published.")
    asset = next((a for a in release.get("assets", []) if int(a.get("id", -1)) == asset_id and a.get("name") == asset_name), None)
    if not asset:
        raise RuntimeError("The exact selected Short package was not found in the source Release.")
    if int(asset.get("size") or 0) > MAX_ZIP_BYTES:
        raise RuntimeError("Selected Short ZIP exceeds the safe download limit.")
    archive_bytes = http_request(asset["url"], headers=source_headers("application/octet-stream"), timeout=600)
    if not archive_bytes or len(archive_bytes) > MAX_ZIP_BYTES:
        raise RuntimeError("Downloaded Short ZIP is empty or exceeds the safe download limit.")

    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        files = {}
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            path = PurePosixPath(name)
            mode = (info.external_attr >> 16) & 0o170000
            if path.is_absolute() or ".." in path.parts or mode == 0o120000:
                raise RuntimeError("Unsafe path or symbolic link found in Short ZIP.")
            if not info.is_dir():
                files[name] = info
        metadata_names = [name for name in files if PurePosixPath(name).name.lower().endswith("_metadata.json")]
        if len(metadata_names) != 1:
            raise RuntimeError("Short package must contain exactly one *_metadata.json file.")
        meta_info = files[metadata_names[0]]
        if meta_info.file_size > 2 * 1024 * 1024:
            raise RuntimeError("Short metadata file is unexpectedly large.")
        metadata = json.loads(archive.read(meta_info).decode("utf-8-sig"))
        if not isinstance(metadata, dict):
            raise RuntimeError("Short metadata JSON must contain an object.")
        video_name = str(metadata.get("video_file") or "").replace("\\", "/")
        if not video_name or video_name not in files or PurePosixPath(video_name).suffix.lower() != ".mp4":
            raise RuntimeError("Metadata video_file does not identify an MP4 inside the selected package.")
        video_info = files[video_name]
        if video_info.file_size <= 0:
            raise RuntimeError("Short MP4 is empty.")
        original_bytes = video_info.file_size
        video = archive.read(video_info)
        compressed = False
        if len(video) > MAX_VIDEO_BYTES:
            video, compressed = compress_video_if_needed(video)
        final_bytes = len(video)
        metadata["_telegram_compressed"] = compressed
        metadata["_telegram_original_bytes"] = original_bytes
        metadata["_telegram_final_bytes"] = final_bytes
        metadata["_telegram_saved_bytes"] = max(0, original_bytes - final_bytes)
        print(
            "Video size report: "
            f"original={original_bytes} bytes ({original_bytes / 1_000_000:.2f} MB); "
            f"final_for_Telegram={final_bytes} bytes ({final_bytes / 1_000_000:.2f} MB); "
            f"saved={max(0, original_bytes - final_bytes)} bytes "
            f"({max(0, original_bytes - final_bytes) / 1_000_000:.2f} MB); "
            f"compressed={'yes' if compressed else 'no'}"
        )
        return video, metadata

def build_caption(item, metadata):
    title = str(item.get("title") or metadata.get("title") or "").strip()
    description = str(item.get("description") or metadata.get("description") or "").strip()
    raw_tags = metadata.get("hashtags") or metadata.get("hash_tags") or metadata.get("hashtag") or item.get("hashtags") or []
    if isinstance(raw_tags, str):
        tags = re.findall(r"#[^\s,;]+|[^,;\n]+", raw_tags)
    elif isinstance(raw_tags, (list, tuple)):
        tags = raw_tags
    else:
        tags = []
    existing = {x.casefold() for x in re.findall(r"#[^\s#]+", description)}
    additions = []
    for tag in tags:
        value = str(tag).strip().strip(",;")
        if not value:
            continue
        value = "#" + re.sub(r"\s+", "", value.lstrip("#"))
        value = value.rstrip(".,!?;:")
        if len(value) > 1 and value.casefold() not in existing:
            additions.append(value)
            existing.add(value.casefold())
    parts = [x for x in (title, description, " ".join(additions)) if x]
    caption = "\n\n".join(parts).strip()
    return caption or "Jyotirling Shivmath"

def telegram_call(method, fields=None, file_field=None, file_name=None, file_bytes=None, timeout=600):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    if file_field:
        boundary = "----JyotirlingTelegramBoundary7MA4YWxkTrZu0gW"
        chunks = []
        for key, value in (fields or {}).items():
            chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8"))
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{file_name}\"\r\n"
            "Content-Type: video/mp4\r\n\r\n".encode("utf-8")
        )
        chunks.extend([file_bytes, f"\r\n--{boundary}--\r\n".encode("ascii")])
        body = b"".join(chunks)
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}", "Content-Length": str(len(body))}
    else:
        body = urllib.parse.urlencode(fields or {}).encode("utf-8")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
    raw = http_request(url, "POST", body, headers, timeout=timeout)
    result = json.loads(raw.decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Telegram API rejected " + method + ": " + json.dumps(result, ensure_ascii=False)[:1400])
    return result["result"]

def send_video(video, caption, asset_name):
    print(
        "Telegram upload payload: "
        f"{len(video)} bytes ({len(video) / 1_000_000:.2f} MB) "
        f"for {asset_name.replace('.zip', '.mp4')}"
    )
    visible = caption[:CAPTION_LIMIT]
    message = telegram_call(
        "sendVideo",
        fields={"chat_id": CHAT_ID, "caption": visible, "supports_streaming": "true"},
        file_field="video",
        file_name=asset_name.replace(".zip", ".mp4"),
        file_bytes=video,
    )
    return message, caption[len(visible):].lstrip()

def send_caption_continuation(text, reply_to_message_id):
    if not text:
        return 0
    chunks = [text[i:i + TEXT_LIMIT] for i in range(0, len(text), TEXT_LIMIT)]
    for index, chunk in enumerate(chunks, start=1):
        prefix = "पूरा विवरण (जारी):\n\n" if index == 1 else "विवरण जारी:\n\n"
        telegram_call("sendMessage", fields={
            "chat_id": CHAT_ID,
            "text": prefix + chunk,
            "reply_to_message_id": str(reply_to_message_id),
            "allow_sending_without_reply": "true",
        })
    return len(chunks)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN GitHub Secret.")
    if not CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_CHANNEL_ID GitHub Secret.")
    obj = load_queue()
    entries = obj["queue"]
    now = datetime.now(timezone.utc)
    due = []
    changed = False

    for item in entries:
        if item.get("status") != "pending" or item.get("approved") is not True:
            continue
        if item.get("publish_mode", "scheduled") == "now":
            try:
                created = datetime.fromisoformat(str(item["created_at"]).replace("Z", "+00:00"))
                if created.tzinfo is None or now - created.astimezone(timezone.utc) > timedelta(minutes=30):
                    raise ValueError("Immediate item is older than 30 minutes or has no timezone.")
            except Exception as exc:
                item.update({"status": "error", "error": str(exc), "processed_at": now.isoformat()})
                changed = True
                continue
            due.append(item)
            continue
        try:
            scheduled = datetime.fromisoformat(str(item["scheduled_at"]).replace("Z", "+00:00"))
            if scheduled.tzinfo is None:
                raise ValueError("scheduled_at must include a timezone.")
            scheduled = scheduled.astimezone(timezone.utc)
        except Exception as exc:
            item.update({"status": "error", "error": "Invalid scheduled_at: " + str(exc), "processed_at": now.isoformat()})
            changed = True
            continue
        if scheduled <= now:
            due.append(item)

    due.sort(key=lambda x: str(x.get("scheduled_at") or x.get("created_at") or ""))
    if changed:
        save_queue(obj)
    if not due:
        print("No approved Telegram Shorts are due.")
        return

    for index, item in enumerate(due):
        item["status"] = "uploading"
        item["started_at"] = datetime.now(timezone.utc).isoformat()
        save_queue(obj)
        try:
            video, metadata = download_package(item)
            caption = build_caption(item, metadata)
            message, remainder = send_video(video, caption, str(item.get("asset_name") or "short.mp4"))
            item.update({
                "status": "published",
                "telegram_message_id": message.get("message_id"),
                "telegram_chat_id": message.get("chat", {}).get("id"),
                "telegram_caption_length": len(caption),
                "telegram_video_compressed": bool(metadata.get("_telegram_compressed", False)),
                "telegram_video_original_bytes": int(metadata.get("_telegram_original_bytes", len(video))),
                "telegram_video_uploaded_bytes": len(video),
                "telegram_video_saved_bytes": int(metadata.get("_telegram_saved_bytes", 0)),
                "telegram_caption_continuation": bool(remainder),
                "processed_at": datetime.now(timezone.utc).isoformat(),
                "message": "Telegram confirmed the Short video post.",
            })
            save_queue(obj)
            if remainder:
                try:
                    count = send_caption_continuation(remainder, int(message["message_id"]))
                    item["telegram_caption_continuation_messages"] = count
                    item["message"] = "Telegram confirmed the video and the complete caption continuation."
                except Exception as exc:
                    item["status"] = "partial"
                    item["error"] = "Video published, but caption continuation failed: " + str(exc)[:1000]
            print(item.get("message"), item.get("asset_name"), item.get("status"))
        except Exception as exc:
            item["status"] = "error"
            item["error"] = str(exc)[:1800]
            item["processed_at"] = datetime.now(timezone.utc).isoformat()
            print("TELEGRAM PUBLISH ERROR", item.get("asset_name"), item["error"])
        save_queue(obj)
        if index < len(due) - 1:
            print("Waiting 30 seconds before the next Telegram Short.")
            time.sleep(30)

if __name__ == "__main__":
    main()
