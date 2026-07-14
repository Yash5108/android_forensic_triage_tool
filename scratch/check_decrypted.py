import sqlite3
conn = sqlite3.connect('file:test_data/whatsapp_decrypted.db?mode=ro', uri=True)
cursor = conn.execute("SELECT _id, text_data, message_type FROM message ORDER BY _id DESC LIMIT 10")
for row in cursor.fetchall():
    print(row)