import sqlite3
conn = sqlite3.connect('file:test_data/whatsapp_msgstore.db?mode=ro', uri=True)
cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
for row in cursor.fetchall():
    print(row)