import struct
import uuid
from datetime import datetime, timezone
from app.core.models import Event

WAL_HEADER_SIZE = 32
FRAME_HEADER_SIZE = 24

def wal_strings_to_events(pages: list[bytes], source_path: str, artifact_hash: str) -> list[Event]:
    events = []
    for page in pages:
        strings_found = extract_text_strings(page)
        for s in strings_found:
            events.append(Event(
                event_id=str(uuid.uuid4()),
                timestamp=datetime.now(tz=timezone.utc),  # WAL recovery has no reliable original timestamp without row parsing
                source_app="sqlite_wal_recovery",
                event_type="chat",
                is_deleted=True,
                recovery_method="wal_recovery",
                carve_status="carved",
                sha256_hash=artifact_hash,
                source_artifact_path=source_path,
                content_payload={"recovered_string": s},
            ))
    return events


def get_page_size(db_path: str) -> int:
    with open(db_path, "rb") as f:
        f.seek(16)
        page_size = struct.unpack(">H", f.read(2))[0]
        return 65536 if page_size == 1 else page_size

def extract_wal_pages(wal_path: str, page_size: int) -> list[bytes]:
    pages = []
    with open(wal_path, "rb") as f:
        header = f.read(WAL_HEADER_SIZE)
        if len(header) < WAL_HEADER_SIZE:
            return pages

        while True:
            frame_header = f.read(FRAME_HEADER_SIZE)
            if len(frame_header) < FRAME_HEADER_SIZE:
                break
            page_data = f.read(page_size)
            if len(page_data) < page_size:
                break
            pages.append(page_data)

    return pages

def extract_text_strings(data: bytes, min_len: int = 8) -> list[str]:
    """Extract printable ASCII/UTF-8-ish strings from raw page bytes."""
    results = []
    current = bytearray()
    for byte in data:
        if 32 <= byte <= 126:  # printable ASCII range
            current.append(byte)
        else:
            if len(current) >= min_len:
                results.append(current.decode("ascii", errors="ignore"))
            current = bytearray()
    if len(current) >= min_len:
        results.append(current.decode("ascii", errors="ignore"))
    return results


if __name__ == "__main__":
    db_path = "../evidence/real_whatsapp_recovery/whatsapp_msgstore.db"
    wal_path = "../evidence/real_whatsapp_recovery/whatsapp_msgstore.db-wal"

    page_size = get_page_size(db_path)
    print(f"Detected page size: {page_size}")

    pages = extract_wal_pages(wal_path, page_size)
    print(f"Extracted {len(pages)} page images from WAL file.")

    for i, page in enumerate(pages):
        strings_found = extract_text_strings(page)
        if strings_found:
            print(f"\n--- Page {i} recoverable strings ---")
            for s in strings_found:
                print(f"  {s}")
