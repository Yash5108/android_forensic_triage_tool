# Android Rapid Evidence Triage Tool

A lightweight, forensically-sound on-scene triage tool for Android devices — built for field officers who need a fast, read-only preview of high-value evidence (calls, SMS, contacts, media, and deleted/recovered chat data) within minutes of seizing a device, without waiting weeks for a full state forensic lab examination.

## What This Tool Does

- **Rapid acquisition** of calls, SMS, contacts, and media metadata from a connected Android device via ADB (no root required for this path).
- **Deleted-data recovery** from SQLite databases in both WAL and rollback-journal modes — including a fully validated real-world recovery of a deleted WhatsApp message (live app + offline `.crypt14` backup, both deletion types: "Delete for me" and "Delete for everyone").
- **Forensic integrity**: every acquired artifact is SHA-256 hashed; every action is recorded in a hash-chained, tamper-evident audit log.
- **Structured recovery output**: recovered fragments are grouped into coherent entries and filtered to separate genuine content from system noise and search-index artifacts, rather than dumping raw strings.
- **A real API**, not just scripts — triage runs are triggered via `POST /acquire` and results served via `GET /case/{id}/events`, ready for a dashboard frontend.

## Project Structure

```
app/
├── core/            # Unified Event Model, hash-chained audit logger, verification tool
├── acquisition/      # ADB-based acquisition (calls/sms/contacts/media) + WhatsApp-specific acquisition
├── recovery/         # WAL & rollback-journal recovery parsers, chat fragment reconstruction
├── orchestrator.py   # Single callable entry point tying acquisition + recovery together
└── api.py            # FastAPI backend

tests/                 # pytest suites for WAL, journal, and real WhatsApp recovery (9 tests)
evidence/               # Test fixtures and real recovered evidence, organized by source
case_folder/            # Output of real acquisition runs (evidence.json + audit_log.jsonl per case)
docs/                   # Day-by-day development reports (see below)
scratch/                # One-off investigation scripts kept for reference
```

## Running It

**1. Install dependencies:**
```
pip install fastapi uvicorn pydantic wa-crypt-tools pytest
```

**2. Start the API server** (from the project root):
```
python -m uvicorn app.api:app --reload
```

**3. Open the interactive API docs:**
```
http://127.0.0.1:8000/docs
```

**4. Trigger a triage run** via `POST /acquire`, with a device connected via ADB (USB debugging enabled):
```json
{
  "device_id": "TEST_DEVICE_01",
  "targets": ["calls", "sms", "contacts", "media"],
  "attempt_whatsapp": true,
  "whatsapp_mode": "both"
}
```
Set `"attempt_whatsapp": true` to also attempt WhatsApp live-database and backup recovery (requires root access on the device).

**5. Retrieve results:**
```
GET /case/{case_id}/events
GET /case/{case_id}/events?keyword=...&date_from=...&date_to=...
GET /case/{case_id}/audit-log
GET /cases
```

## Running the Tests
```
python -m pytest tests/ -v
```

## Requirements

- Android platform-tools (`adb`) installed and on PATH, or update `ADB_PATH` in `app/acquisition/standard.py` and `app/acquisition/whatsapp.py`
- Python 3.10+
- For WhatsApp backup decryption: `wa-crypt-tools` (`wadecrypt`)
- Root access on the target device is required for WhatsApp recovery and any acquisition beyond calls/SMS/contacts/media

## Development Documentation

Full day-by-day development reports — including methodology, real-device findings, cross-validation against FQLite, and known limitations — are in `docs/`. These document the project's engineering process in detail, including the reasoning behind key scoping decisions (e.g., why WAL/rollback-journal recovery was chosen over a full generic SQLite carver, and why acquisition capability is explicitly tiered by device root status).

## Known Limitations

- Deleted-data recovery works on SQLite databases in WAL or rollback-journal mode; a full generic freeblock/freelist carver (as used by tools like FQLite/Undark) is not implemented — see `docs/` for the reasoning behind this scoping decision.
- WhatsApp `.crypt14` backup files can be decrypted, but recovering deleted content *from within* a decrypted backup (as opposed to the live database) requires unallocated-space carving, not yet implemented.
- Signal and Telegram recovery are out of scope due to hardware-backed encryption (Signal) and differently-structured storage (Telegram) — see `docs/` for details.
- Recovered content classification (genuine message vs. system noise vs. search-index fragment) is heuristic-based, not exhaustive.

## Acknowledgment

Cross-validated against [FQLite](https://github.com/pawlaszczyk/fqlite) (Pawlaszczyk & Hummert), an independent, peer-reviewed SQLite forensic recovery tool, to confirm recovery accuracy.
