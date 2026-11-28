"""Read-only discovery of individual Shorts in the live repository's GitHub Releases."""
import httpx, re
from app.settings import GITHUB_TOKEN, SOURCE_REPOSITORY

API = "https://api.github.com"
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
PACKAGE_RE = re.compile(r"^short_(\d+)_package\.zip$", re.I)

async def _get(url):
    if not GITHUB_TOKEN:
        raise RuntimeError("Server GITHUB_TOKEN is not configured.")
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        response = await client.get(url, headers={**HEADERS, "Authorization": f"Bearer {GITHUB_TOKEN}"})
        response.raise_for_status()
        return response.json()

async def list_releases():
    data = await _get(f"{API}/repos/{SOURCE_REPOSITORY}/releases?per_page=100")
    return [{"tag": r.get("tag_name"), "name": r.get("name") or r.get("tag_name"),
             "published_at": r.get("published_at"), "draft": r.get("draft"),
             "prerelease": r.get("prerelease")} for r in data if not r.get("draft")]

async def list_short_packages(tag):
    from urllib.parse import quote
    release = await _get(f"{API}/repos/{SOURCE_REPOSITORY}/releases/tags/{quote(tag, safe='')}")
    packages = []
    for asset in release.get("assets", []):
        match = PACKAGE_RE.match(asset.get("name", ""))
        if not match:
            continue
        packages.append({"number": int(match.group(1)), "name": asset["name"],
                         "asset_id": asset["id"], "size": asset.get("size", 0),
                         "content_type": asset.get("content_type"),
                         "updated_at": asset.get("updated_at")})
    packages.sort(key=lambda item: item["number"])
    return {"tag": tag, "release_id": release.get("id"), "packages": packages,
            "count": len(packages), "source_repository": SOURCE_REPOSITORY}
