import sqlite3

conn = sqlite3.connect('file:test_data/whatsapp_msgstore.db?mode=ro', uri=True)

print("--- message_revoked schema ---")
cursor = conn.execute("PRAGMA table_info(message_revoked)")
for row in cursor.fetchall():
    print(row)

print("\n--- message_revoked rows ---")
cursor = conn.execute("SELECT * FROM message_revoked")
for row in cursor.fetchall():
    print(row)