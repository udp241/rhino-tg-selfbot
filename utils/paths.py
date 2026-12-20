from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "selfbot.db"
ARCHIVES_DIR = ROOT / "archives"
EXPORTS_DIR = ROOT / "exports"
BACKUPS_DIR = ROOT / "backups"
LOGS_DIR = ROOT / "logs"
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE_PATH = ROOT / "config.example.json"


def ensure_runtime_dirs() -> None:
    for path in (DATA_DIR, ARCHIVES_DIR, EXPORTS_DIR, BACKUPS_DIR, LOGS_DIR):
        path.mkdir(parents=True, exist_ok=True)
