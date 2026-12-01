from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("TALLY_DATA_DIR", ROOT_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = Path(os.environ.get("TALLY_DB_PATH", DATA_DIR / "tally.db"))

MAX_UPLOAD_BYTES = int(os.environ.get("TALLY_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
