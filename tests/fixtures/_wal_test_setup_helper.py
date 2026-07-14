import sqlite3
import os

TEST_DB = "evidence/sqlite_test_fixtures/pytest_chat_test.db"
DELETED_MARKER = "SECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123"

for ext in ["", "-wal", "-shm"]:
    if os.path.exists(TEST_DB + ext):
        os.remove(TEST_DB + ext)

conn = sqlite3.connect(TEST_DB)
conn.execute("PRAGMA journal_mode=WAL;")
conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, sender TEXT, body TEXT, timestamp INTEGER)")
conn.executemany("INSERT INTO messages VALUES (?, ?, ?, ?)", [
    (1, "Alice", "Hey, are we still on for tomorrow?", 1720000000),
    (2, "Bob", "Yes, 5pm works for me", 1720000100),
    (3, "Alice", DELETED_MARKER, 1720000200),
    (4, "Bob", "Got it, see you then", 1720000300),
])
conn.commit()
conn.execute("DELETE FROM messages WHERE id = 3")
conn.commit()

# Hard exit — bypasses SQLite's clean-close checkpoint, leaving WAL uncheckpointed
os._exit(0)