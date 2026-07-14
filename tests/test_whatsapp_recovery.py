from app.recovery.wal_recovery import get_page_size, extract_wal_pages, extract_text_strings

DB_PATH = "evidence/real_whatsapp_recovery/whatsapp_msgstore.db"
WAL_PATH = "evidence/real_whatsapp_recovery/whatsapp_msgstore.db-wal"
DELETED_MARKER = "SECRET_WHATSAPP_MESSAGE_XYZ987"


def test_wal_file_exists_and_has_pages():
    page_size = get_page_size(DB_PATH)
    pages = extract_wal_pages(WAL_PATH, page_size)
    assert len(pages) > 0, "No pages extracted from WhatsApp WAL file."


def test_deleted_whatsapp_message_recovered():
    page_size = get_page_size(DB_PATH)
    pages = extract_wal_pages(WAL_PATH, page_size)

    all_recovered_strings = []
    for page in pages:
        all_recovered_strings.extend(extract_text_strings(page))

    combined = " ".join(all_recovered_strings)
    assert DELETED_MARKER in combined, (
        f"Deleted WhatsApp message marker not found in recovered WAL content."
    )


def test_recovered_message_linked_to_key_id():
    """Confirms the recovered content appears alongside the message's key_id,
    allowing cross-reference back to the message table record."""
    page_size = get_page_size(DB_PATH)
    pages = extract_wal_pages(WAL_PATH, page_size)

    all_recovered_strings = []
    for page in pages:
        all_recovered_strings.extend(extract_text_strings(page))

    combined = " ".join(all_recovered_strings)
    assert "3A414376CBDB47E4AAD6" in combined