from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from .paths import DB_PATH as DEFAULT_DB_PATH

DB_PATH = DEFAULT_DB_PATH
_CONN: Optional[sqlite3.Connection] = None


def set_db_path(path: Path | str) -> None:
    global DB_PATH, _CONN
    if _CONN is not None:
        _CONN.close()
        _CONN = None
    DB_PATH = Path(path)


def close_db() -> None:
    global _CONN
    if _CONN is not None:
        _CONN.close()
        _CONN = None


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def db() -> sqlite3.Connection:
    global _CONN
    if _CONN is None:
        _CONN = _connect()
        _init_schema(_CONN)
    return _CONN


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS reminders (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            text        TEXT NOT NULL,
            due_at      INTEGER NOT NULL,
            chat_id     INTEGER,
            created_at  INTEGER NOT NULL,
            fired       INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(due_at, fired);

        CREATE TABLE IF NOT EXISTS notes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            content     TEXT NOT NULL,
            tags        TEXT,
            created_at  INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS bookmarks (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            jump_url     TEXT NOT NULL,
            content      TEXT,
            author       TEXT,
            chat_name    TEXT,
            chat_id      INTEGER,
            message_id   INTEGER,
            created_at   INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS kv (
            key   TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS scheduled_messages (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     INTEGER NOT NULL,
            text        TEXT NOT NULL,
            due_at      INTEGER NOT NULL,
            created_at  INTEGER NOT NULL,
            fired       INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_sched_due ON scheduled_messages(due_at, fired);

        CREATE TABLE IF NOT EXISTS mentions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id     INTEGER,
            message_id  INTEGER,
            sender_id   INTEGER,
            sender_name TEXT,
            chat_name   TEXT,
            content     TEXT,
            created_at  INTEGER NOT NULL,
            dismissed   INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_mentions_created ON mentions(created_at, dismissed);

        CREATE TABLE IF NOT EXISTS afk_cooldowns (
            user_id     INTEGER PRIMARY KEY,
            last_reply  INTEGER NOT NULL
        );
        """
    )
    conn.commit()


def kv_get(key: str, default: Optional[str] = None) -> Optional[str]:
    row = db().execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def kv_set(key: str, value: str) -> None:
    conn = db()
    conn.execute(
        "INSERT INTO kv(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()
