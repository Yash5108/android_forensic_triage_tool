import sqlite3
import os

TEST_DB = "evidence/sqlite_test_fixtures/pytest_journal_test.db"
DELETED_MARKER = "SECRET_DELETED_ROLLBACK_JOURNAL_MSG_XYZ789"

for ext in ["", "-journal"]:
    if os.path.exists(TEST_DB + ext):
        os.remove(TEST_DB + ext)

conn = sqlite3.connect(TEST_DB)
# NOT setting WAL mode — leave default (delete/rollback-journal mode)

conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, sender TEXT, body TEXT, timestamp INTEGER)")
conn.executemany("INSERT INTO messages VALUES (?, ?, ?, ?)", [
    (1, "Alice", "Hey, are we still on for tomorrow?", 1720000000),
    (2, "Bob", "Yes, 5pm works for me", 1720000100),
    (3, "Alice", DELETED_MARKER, 1720000200),
    (4, "Bob", "Got it, see you then", 1720000300),
])
conn.commit()

# Begin a transaction that deletes a row, but DO NOT commit —
# this guarantees the journal file exists mid-transaction with the pre-delete page.
conn.execute("BEGIN;")
conn.execute("DELETE FROM messages WHERE id = 3")
# Deliberately no commit — simulates abrupt interruption mid-transaction

os._exit(0)  # hard exit, journal file is left on disk uncommitted
