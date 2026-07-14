import sqlite3

conn = sqlite3.connect('file:test_data/whatsapp_msgstore.db?mode=ro', uri=True)

print("--- message_revoked rows ---")
cursor = conn.execute("SELECT * FROM message_revoked")
for row in cursor.fetchall():
    print(row)

print("\n--- recent message rows ---")
cursor = conn.execute("SELECT _id, text_data, message_type FROM message ORDER BY _id DESC LIMIT 10")
for row in cursor.fetchall():
    print(row)