from __future__ import annotations

import time

from utils.db import db, kv_get, kv_set


def test_notes_roundtrip(tmp_db):
    conn = db()
    conn.execute(
        "INSERT INTO notes(content, tags, created_at) VALUES (?, ?, ?)",
        ("remember milk #todo", "todo", int(time.time())),
    )
    conn.commit()
    row = conn.execute("SELECT content, tags FROM notes").fetchone()
    assert row["content"] == "remember milk #todo"
    assert row["tags"] == "todo"


def test_reminders_and_scheduled(tmp_db):
    conn = db()
    now = int(time.time())
    conn.execute(
        "INSERT INTO reminders(text, due_at, chat_id, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        ("stretch", now + 60, None, now),
    )
    conn.execute(
        "INSERT INTO scheduled_messages(chat_id, text, due_at, created_at, fired) VALUES (?, ?, ?, ?, 0)",
        (123, "hello", now + 90, now),
    )
    conn.commit()
    rem = conn.execute("SELECT text FROM reminders WHERE fired=0").fetchone()
    sch = conn.execute("SELECT text FROM scheduled_messages WHERE fired=0").fetchone()
    assert rem["text"] == "stretch"
    assert sch["text"] == "hello"


def test_kv_and_mentions(tmp_db):
    kv_set("afk_enabled", "1")
    assert kv_get("afk_enabled") == "1"
    conn = db()
    conn.execute(
        "INSERT INTO mentions(chat_id, message_id, sender_id, sender_name, chat_name, content, created_at, dismissed) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
        (1, 2, 3, "bob", "general", "hey @me", int(time.time())),
    )
    conn.commit()
    row = conn.execute("SELECT sender_name, content FROM mentions").fetchone()
    assert row["sender_name"] == "bob"
    assert "@me" in row["content"]


def test_bookmarks(tmp_db):
    conn = db()
    conn.execute(
        "INSERT INTO bookmarks(jump_url, content, author, chat_name, chat_id, message_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("https://t.me/example/1", "hi", "ann", "example", 1, 1, int(time.time())),
    )
    conn.commit()
    row = conn.execute("SELECT jump_url FROM bookmarks").fetchone()
    assert row["jump_url"].startswith("https://t.me/")
