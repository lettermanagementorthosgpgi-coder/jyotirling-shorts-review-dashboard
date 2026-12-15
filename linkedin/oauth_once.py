#!/usr/bin/env python3
"""One-time LinkedIn Member Social OAuth helper. Uses only Python standard library."""
from __future__ import annotations

import getpass
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PENDING = ROOT / ".oauth_pending.json"
TOKEN_FILE = ROOT / "linkedin_token.json"
AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
SCOPE = "w_member_social"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def start():
    client_id = input("LinkedIn Client ID: ").strip()
    if not client_id:
        raise SystemExit("Client ID is required.")
    redirect_uri = input("Exact GitHub Pages Redirect URL (including trailing slash if configured): ").strip()
    parsed = urllib.parse.urlsplit(redirect_uri)
    if parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment:
        raise SystemExit("Redirect URL must be an HTTPS URL without query or fragment.")
    state = secrets.token_urlsafe(32)
    PENDING.write_text(json.dumps({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "created_at": int(time.time())
    }), encoding="utf-8")
    try:
        os.chmod(PENDING, 0o600)
    except OSError:
        pass
    query = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": SCOPE,
    })
    url = AUTH_URL + "?" + query
    print("\nOpen this LinkedIn authorization URL in your browser:\n")
    print(url)
    try:
        webbrowser.open(url)
    except Exception:
        pass
    print("\nAfter consent, copy the callback text shown on your GitHub Pages page.")
    print("Then run: python linkedin/oauth_once.py finish")


def parse_callback(raw: str):
    raw = raw.strip()
    if raw.startswith("http://") or raw.startswith("https://"):
        query = urllib.parse.urlsplit(raw).query
    else:
        query = raw.lstrip("?")
    values = urllib.parse.parse_qs(query, keep_blank_values=True)
    code = (values.get("code") or [""])[0]
    state = (values.get("state") or [""])[0]
    error = (values.get("error") or [""])[0]
    if error:
        detail = (values.get("error_description") or [""])[0]
        raise SystemExit("LinkedIn returned an authorization error: " + error + (" — " + detail if detail else ""))
    if not code or not state:
        raise SystemExit("Could not find both code and state. Paste the callback URL or code=...&state=... text.")
    return code, state


def finish():
    if not PENDING.exists():
        raise SystemExit("No pending login found. Run the start command first.")
    pending = read_json(PENDING)
    age = int(time.time()) - int(pending.get("created_at", 0))
    if age > 600 or age < 0:
        PENDING.unlink(missing_ok=True)
        raise SystemExit("The pending login expired. Run the start command again.")
    raw = input("Paste the callback URL or code=...&state=... text: ").strip()
    code, returned_state = parse_callback(raw)
    if not secrets.compare_digest(returned_state, pending["state"]):
        raise SystemExit("State validation failed. Do not continue; start a fresh login.")
    client_secret = getpass.getpass("LinkedIn Client Secret (input hidden): ").strip()
    if not client_secret:
        raise SystemExit("Client Secret is required.")
    form = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": pending["redirect_uri"],
        "client_id": pending["client_id"],
        "client_secret": client_secret,
    }).encode("ascii")
    request = urllib.request.Request(
        TOKEN_URL,
        data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            token_data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        # Never echo request data, authorization code, or client secret.
        try:
            safe = json.loads(body)
            message = safe.get("error_description") or safe.get("error") or "Token exchange rejected"
        except Exception:
            message = "Token exchange rejected (HTTP " + str(exc.code) + ")"
        raise SystemExit("LinkedIn token exchange failed: " + str(message))
    except Exception as exc:
        raise SystemExit("Token exchange failed: " + type(exc).__name__)
    if not token_data.get("access_token"):
        raise SystemExit("LinkedIn response did not contain an access token.")
    output = {
        "access_token": token_data["access_token"],
        "expires_in": token_data.get("expires_in"),
        "scope": token_data.get("scope", SCOPE),
        "created_at": int(time.time()),
        "token_type": token_data.get("token_type", "Bearer"),
    }
    TOKEN_FILE.write_text(json.dumps(output, indent=2), encoding="utf-8")
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass
    PENDING.unlink(missing_ok=True)
    print("\nAuthorization succeeded. Token saved locally to linkedin/linkedin_token.json.")
    print("The token was not printed. Keep this file private and never commit it.")
    print("Next: add its access_token value to GitHub Actions secret LINKEDIN_ACCESS_TOKEN.")
    if output["expires_in"]:
        print("Reported token lifetime: " + str(output["expires_in"]) + " seconds.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"start", "finish"}:
        raise SystemExit("Usage: python linkedin/oauth_once.py start|finish")
    start() if sys.argv[1] == "start" else finish()
