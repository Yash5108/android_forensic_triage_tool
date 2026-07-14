from pydantic import BaseModel
from typing import Optional, Literal
from datetime import datetime

class Event(BaseModel):
    event_id: str
    timestamp: datetime
    source_app: str                 # "sms", "call_log", "contacts", "whatsapp", etc.
    event_type: Literal["call", "sms", "contact", "media", "location", "chat"]
    is_deleted: bool = False
    recovery_method: Literal["live", "wal_recovery", "carved"] = "live"
    carve_status: Literal["intact", "partial", "carved", "carved_grouped", "fts_index_only"] = "intact"
    sha256_hash: str
    source_artifact_path: str
    content_payload: dict
    keyword_hits: list[str] = []