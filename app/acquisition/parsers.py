import re, uuid
from datetime import datetime, timezone
from app.core.models import Event
import hashlib

def recovered_strings_to_events(strings: list[str], source_app: str, source_path: str) -> list[Event]:
    events = []
    for s in strings:
        artifact_hash = hashlib.sha256(s.encode()).hexdigest()
        events.append(Event(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(tz=timezone.utc),
            source_app=source_app,
            event_type="chat",
            is_deleted=True,
            recovery_method="wal_recovery" if "wal" in source_app else "carved",
            carve_status="carved",
            sha256_hash=artifact_hash,
            source_artifact_path=source_path,
            content_payload={"recovered_string": s},
        ))
    return events

def parse_call_log(raw: str, artifact_hash: str, source_path: str) -> list[Event]:
    events = []
    for row in raw.strip().split("Row: "):
        if not row.strip():
            continue
        fields = dict(re.findall(r"(\w+)=([^,]*)", row))
        if "date" not in fields:
            continue
        events.append(Event(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.fromtimestamp(int(fields["date"]) / 1000, tz=timezone.utc),
            source_app="call_log",
            event_type="call",
            sha256_hash=artifact_hash,
            source_artifact_path=source_path,
            content_payload=fields,
        ))
    return events

def parse_sms(raw: str, artifact_hash: str, source_path: str) -> list[Event]:
    events = []
    for row in raw.strip().split("Row: "):
        if not row.strip():
            continue
        fields = dict(re.findall(r"(\w+)=([^,]*)", row))
        if "date" not in fields:
            continue
        events.append(Event(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.fromtimestamp(int(fields["date"]) / 1000, tz=timezone.utc),
            source_app="sms",
            event_type="sms",
            sha256_hash=artifact_hash,
            source_artifact_path=source_path,
            content_payload=fields,
        ))
    return events


def parse_contacts(raw: str, artifact_hash: str, source_path: str) -> list[Event]:
    events = []
    for row in raw.strip().split("Row: "):
        if not row.strip():
            continue
        fields = dict(re.findall(r"(\w+)=([^,]*)", row))
        if "display_name" not in fields and "data1" not in fields:
            continue
        events.append(Event(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(tz=timezone.utc),  # contacts have no event timestamp; using pull time
            source_app="contacts",
            event_type="contact",
            sha256_hash=artifact_hash,
            source_artifact_path=source_path,
            content_payload=fields,
        ))
    return events

def parse_media(raw: str, artifact_hash: str, source_path: str) -> list[Event]:
    events = []
    for row in raw.strip().split("Row: "):
        if not row.strip():
            continue
        fields = dict(re.findall(r"(\w+)=([^,]*)", row))
        if "date_added" not in fields:
            continue
        events.append(Event(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.fromtimestamp(int(fields["date_added"]), tz=timezone.utc),
            source_app="media",
            event_type="media",
            sha256_hash=artifact_hash,
            source_artifact_path=source_path,
            content_payload=fields,
        ))
    return events

def grouped_entries_to_events(entries: list[dict], source_app: str, source_path: str) -> list[Event]:
    events = []
    for entry in entries:
        combined_text = " | ".join(entry["content_candidates"]) or " | ".join(entry["fts_fragments"])
        artifact_hash = hashlib.sha256(combined_text.encode()).hexdigest()
        carve_status = "carved_grouped" if entry["content_candidates"] else "fts_index_only"
        events.append(Event(
            event_id=str(uuid.uuid4()),
            timestamp=datetime.now(tz=timezone.utc),
            source_app=source_app,
            event_type="chat",
            is_deleted=True,
            recovery_method="wal_recovery" if "wal" in source_app else "carved",
            carve_status=carve_status,
            sha256_hash=artifact_hash,
            source_artifact_path=source_path,
            content_payload={
                "content_candidates": entry["content_candidates"],
                "fts_fragments": entry["fts_fragments"],
                "related_key_ids": entry["key_ids"],
                "page_indices": entry["page_indices"],
            },
        ))
    return events