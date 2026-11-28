import os
from pathlib import Path

CREATOR_REPOSITORY = os.getenv("CREATOR_REPOSITORY", "lettermanagementorthosgpgi-coder/jyotirling-youtube-shorts")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
DASHBOARD_PASSWORD_HASH = os.getenv("DASHBOARD_PASSWORD_HASH", "")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
DATA_DIR = Path(os.getenv("DATA_DIR", "./data")).resolve()
MAX_IMPORT_MB = int(os.getenv("MAX_IMPORT_MB", "1200"))

# Read-only source for Friday Release Shorts packages
SOURCE_REPOSITORY = os.getenv("SOURCE_REPOSITORY", "lettermanagementorthosgpgi-coder/jyotirlingshivmathlive")
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "https://jyotirlingshivmath.in")
