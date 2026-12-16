import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

API = "https://api.github.com"
REPO = os.environ["GITHUB_REPOSITORY"]
GH_TOKEN = os.environ["GH_TOKEN"]
QUEUE_PATH = "linkedin_queue/queue.json"
PUBLISHER = "linkedin_video_publisher.py"


def request_json(url, method="GET", payload=None):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {
        "User-Agent": "Jyotirling-LinkedIn-Queue-Scheduler",
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + GH_TOKEN,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1200]
        raise RuntimeError(f"GitHub API HTTP {exc.code}: {detail}") from exc


def queue_url():
    return f"{API}/repos/{REPO}/contents/{QUEUE_PATH}"


def load_queue():
    data = request_json(queue_url())
    if not data or "content" not in data:
        raise RuntimeError("LinkedIn queue file is missing or unreadable.")
    raw = base64.b64decode(data["content"])
    obj = json.loads(raw.decode("utf-8"))
    if not isinstance(obj.get("queue"), list):
        raise RuntimeError("LinkedIn queue format must be { queue: [...] }.")
    return obj


def queue_item_key(item):
    return str(item.get("id") or item.get("source_key") or (
        str(item.get("release_tag", "")) + ":" +
        str(item.get("asset_id", "")) + ":" +
        str(item.get("scheduled_at", item.get("created_at", "")))
    ))


def save_queue(obj):
    # Merge against the latest remote queue so a browser addition made during
    # publishing is preserved when the worker writes status for an older item.
    for attempt in range(4):
        current = request_json(queue_url())
        latest_obj = json.loads(base64.b64decode(current["content"]).decode("utf-8"))
        latest_items = latest_obj.get("queue")
        if not isinstance(latest_items, list):
            raise RuntimeError("Remote LinkedIn queue format is invalid; refusing to overwrite it.")
        updates = {queue_item_key(item): item for item in obj["queue"]}
        merged = []
        seen = set()
        for remote_item in latest_items:
            key = queue_item_key(remote_item)
            if key in updates:
                merged.append({**remote_item, **updates[key]})
                seen.add(key)
            else:
                merged.append(remote_item)
        for key, item in updates.items():
            if key not in seen:
                merged.append(item)
        payload = {
            "message": "Update LinkedIn Shorts publishing queue",
            "content": base64.b64encode(
                json.dumps({"queue": merged}, ensure_ascii=False, indent=2).encode("utf-8")
            ).decode("ascii"),
            "branch": "main",
            "sha": current["sha"],
        }
        try:
            request_json(queue_url(), "PUT", payload)
            # Keep existing dict objects alive: due_items() holds references to them
            # while the publisher runs, and their final status must be saved.
            local_by_key = {queue_item_key(item): item for item in obj["queue"]}
            final_queue = []
            for merged_item in merged:
                local_item = local_by_key.get(queue_item_key(merged_item))
                if local_item is not None:
                    local_item.clear()
                    local_item.update(merged_item)
                    final_queue.append(local_item)
                else:
                    final_queue.append(merged_item)
            obj["queue"] = final_queue
            return
        except RuntimeError as exc:
            if "HTTP 409" not in str(exc) or attempt == 3:
                raise
            time.sleep(1 + attempt)
    raise RuntimeError("Could not safely save LinkedIn queue after concurrent updates.")


def parse_time(value):
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include a timezone.")
    return dt.astimezone(timezone.utc)


def due_items(obj):
    now = datetime.now(timezone.utc)
    ready = []
    changed = False
    for item in obj["queue"]:
        if item.get("status") != "pending" or item.get("approved") is not True:
            continue
        mode = item.get("publish_mode", "scheduled")
        if mode == "now":
            try:
                created = parse_time(item["created_at"])
            except Exception as exc:
                item["status"] = "error"
                item["error"] = "Invalid created_at: " + str(exc)[:500]
                item["processed_at"] = now.isoformat()
                changed = True
                continue
            if now - created > timedelta(minutes=30):
                item["status"] = "error"
                item["error"] = "Immediate item is older than 30 minutes; skipped to prevent unexpected late publication."
                item["processed_at"] = now.isoformat()
                changed = True
                continue
            ready.append(item)
            continue
        try:
            scheduled = parse_time(item["scheduled_at"])
        except Exception as exc:
            item["status"] = "error"
            item["error"] = "Invalid scheduled_at: " + str(exc)[:500]
            item["processed_at"] = now.isoformat()
            changed = True
            continue
        if scheduled <= now:
            ready.append(item)
    ready.sort(key=lambda x: str(x.get("scheduled_at") or x.get("created_at") or ""))
    if changed:
        save_queue(obj)
    return ready


def publish_one(item):
    env = os.environ.copy()
    env.update({
        "RELEASE_TAG": str(item["release_tag"]),
        "ASSET_NAME": str(item["asset_name"]),
        "CONFIRM_PUBLIC": "true",
        "LINKEDIN_VERSION": "202611",
        "VIDEO_TITLE": str(item.get("title") or ""),
        "POST_CAPTION": str(item.get("description") or ""),
    })
    result = subprocess.run(
        [sys.executable, PUBLISHER],
        env=env,
        text=True,
        capture_output=True,
        timeout=25 * 60,
    )
    output = (result.stdout or "") + ("\n" + result.stderr if result.stderr else "")
    # Keep logs useful without exposing environment values or credentials.
    lines = [line for line in output.splitlines() if "ACCESS_TOKEN" not in line and "Bearer " not in line]
    safe_output = "\n".join(lines)[-7000:]
    success = (
        result.returncode == 0
        and "LinkedIn public video post: SUCCESS" in output
        and "Visibility: PUBLIC" in output
    )
    url_match = re.search(r"Post URL:\s*(https://www\.linkedin\.com/feed/update/[^\s]+)", output)
    id_match = re.search(r"Post ID:\s*(urn:li:[^\s]+)", output)
    if not success or not url_match:
        raise RuntimeError("LinkedIn publisher did not confirm a public post.\n" + safe_output[-2500:])
    return {
        "linkedin_post_id": id_match.group(1) if id_match else "",
        "linkedin_post_url": url_match.group(1).rstrip("/"),
        "publisher_log": safe_output[-2500:],
    }


def main():
    if not os.getenv("LINKEDIN_ACCESS_TOKEN"):
        raise RuntimeError("LINKEDIN_ACCESS_TOKEN GitHub Secret is missing.")
    obj = load_queue()
    ready = due_items(obj)
    if not ready:
        print("No approved LinkedIn Shorts are due.")
        return

    print("Approved LinkedIn Shorts due:", len(ready))
    for index, item in enumerate(ready):
        item["status"] = "uploading"
        item["started_at"] = datetime.now(timezone.utc).isoformat()
        item.pop("error", None)
        save_queue(obj)
        try:
            result = publish_one(item)
            item.update(result)
            item["status"] = "published"
            item["processed_at"] = datetime.now(timezone.utc).isoformat()
            item["message"] = "LinkedIn confirmed public video post."
            print("LINKEDIN VIDEO POST: SUCCESS", item.get("asset_name"))
            print("Post URL:", item["linkedin_post_url"])
        except Exception as exc:
            item["status"] = "error"
            item["error"] = str(exc)[:3000]
            item["processed_at"] = datetime.now(timezone.utc).isoformat()
            print("LINKEDIN VIDEO ERROR", item.get("asset_name"), item["error"][:1800])
        save_queue(obj)
        if index < len(ready) - 1:
            print("Waiting 5 minutes before the next LinkedIn video.")
            time.sleep(300)


if __name__ == "__main__":
    main()
