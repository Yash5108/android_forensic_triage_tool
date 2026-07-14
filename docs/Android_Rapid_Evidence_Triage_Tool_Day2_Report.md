# Android Rapid Evidence Triage Tool — Day 2 Report

**Domain:** Digital Forensics
**Author's Scope:** Rapid Acquisition, Forensic Preview Dashboard (API layer)
**Date:** July 2026
**Status:** Day 2 — Media metadata acquisition added; FastAPI backend serving case data implemented and tested.

---

## 1. Objective for Day 2

Extend the Day 1 acquisition pipeline to include media metadata, and stand up a minimal, read-only API layer to serve case-folder data — the foundation the dashboard (later stage) will consume instead of reading JSON files directly.

---

## 2. Media Metadata Acquisition

**Content Provider used:**
```
content://media/external/images/media
```
(A parallel provider, `content://media/external/video/media`, exists for videos and follows the same pattern; not yet wired in.)

**Process:**
1. Query the media provider via ADB shell, same pattern as calls/SMS/contacts.
2. Hash the raw output (SHA-256) before parsing.
3. Parse each row into an `Event` object with `event_type: "media"`.
4. Append to the same `evidence.json` used by all other artifact types.

**Scope for Day 2:** Metadata only — filename, file path, MIME type, and date added. Raw file bytes (actual image/video content) are **not** pulled in this pass. For on-scene triage, knowing *that* media exists, *where* it is, and *when* it was added is sufficient; full file retrieval is a heavier operation better suited to a later, opt-in stage once an officer flags something as relevant.

**Key snippet — acquisition (`acquire.py`):**
```python
def pull_media(audit):
    raw = run_adb(["shell", "content", "query", "--uri", "content://media/external/images/media"])
    audit.log("acquire_media", {"command": "content query media/external/images/media"})
    h = hash_bytes(raw.encode())
    audit.log("hash_artifact", {"artifact": "media", "sha256": h})
    return raw, h
```

**Key snippet — parsing (`parsers.py`):**
```python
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
```

### Key Finding: Inconsistent Timestamp Units Across Android Content Providers
The `call_log` and `sms` providers return `date` in **milliseconds** since epoch, while the `media` provider's `date_added` field is in **seconds** since epoch. This is an undocumented inconsistency in Android's own content provider APIs. Getting this wrong silently produces timestamps decades in the future or past with no error — a subtle bug class worth flagging explicitly for anyone extending this parser to additional providers (e.g., `content://media/external/video/media`, calendar, or call recordings).

### Testing Note
Since the emulator had no media files initially, a test image was pushed manually and indexed via a forced media scan:
```
adb push <local_image> /sdcard/Pictures/test_image.jpg
adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file:///sdcard/Pictures/test_image.jpg
```
This confirms the acquisition path against real MediaStore-indexed data, not just a manually inserted row — a more realistic validation than a raw content insert would have been.

---

## 3. FastAPI Backend Layer

**Purpose:** Serve already-acquired, already-hashed case data to a future dashboard frontend, without giving the frontend any direct file-system or write access — preserving the read-only forensic-soundness principle at the API boundary as well as the acquisition layer.

**Endpoints implemented:**

| Endpoint | Purpose |
|---|---|
| `GET /cases` | Lists all available case folders |
| `GET /case/{case_id}/events` | Returns all normalized events for a case |
| `GET /case/{case_id}/events?keyword=&date_from=&date_to=` | Same, filtered by keyword and/or date range |
| `GET /case/{case_id}/audit-log` | Returns the full hash-chained audit log for a case |

**Design decisions:**
- **Read-only by design.** No POST/PUT/DELETE endpoints exist. The API can only ever serve data that was already acquired and hashed by the acquisition pipeline — it cannot modify case data, which is an intentional forensic-integrity boundary, not just a scope-cutting shortcut.
- **Filtering done in-memory, not via a database.** At current case sizes (tens to low hundreds of events for a triage scenario) this is simpler and fast enough; would need revisiting if scaled to much larger datasets.
- **Kept to exactly the endpoints needed** by the dashboard's three required views (categorized events, keyword/date filtering, audit trail) rather than building a general-purpose CRUD API.

**Key snippet — event filtering endpoint:**
```python
@app.get("/case/{case_id}/events")
def get_events(case_id: str, keyword: Optional[str] = None,
               date_from: Optional[str] = None, date_to: Optional[str] = None):
    events = load_case_events(case_id)
    if keyword:
        events = [e for e in events if keyword.lower() in json.dumps(e["content_payload"]).lower()]
    if date_from:
        events = [e for e in events if e["timestamp"] >= date_from]
    if date_to:
        events = [e for e in events if e["timestamp"] <= date_to]
    return JSONResponse(content=events)
```

**Running the server:**
```
python -m uvicorn api:app --reload
```

**Verification performed:**
- `GET /cases` — confirmed listing of real case folders
- `GET /case/{id}/events` — confirmed full 7-event dataset returned (3 calls, 2 SMS, 1 contact, 1 media)
- `GET /case/{id}/events?keyword=test` — confirmed keyword filtering works
- `GET /case/{id}/audit-log` — confirmed hash-chained audit log returned correctly
- `GET /docs` — FastAPI's auto-generated interactive API documentation confirmed working; useful as a live, clickable demo tool for judges without needing a frontend built yet

---

## 4. Day 2 Deliverables Completed

- [x] Media metadata acquisition (`content://media/external/images/media`)
- [x] Media events normalized into the existing Unified Event Model — no schema changes required, confirming the model's design was sound from Day 1
- [x] FastAPI backend with 4 read-only endpoints
- [x] Keyword and date-range filtering functional at the API layer
- [x] Verified via browser and FastAPI's interactive `/docs` explorer

---

## 5. What's Next (Day 3)

Deleted-data recovery — scoped specifically to **WAL (Write-Ahead Log) and rollback-journal parsing**, rather than a full generic SQLite freeblock/freelist carver (a multi-week effort even for dedicated tools like Undark). Plan:
1. Build a test SQLite database with known rows, delete some via SQL, to create ground truth for validation.
2. Parse the resulting WAL/journal file to recover the deleted rows.
3. Feed recovered rows into the Unified Event Model with `recovery_method: "wal_recovery"` and appropriate `carve_status`.
4. Validate recovered content exactly matches the known-deleted test rows using `pytest`.
