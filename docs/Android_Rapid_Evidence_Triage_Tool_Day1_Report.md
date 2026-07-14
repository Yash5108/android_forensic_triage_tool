# Android Rapid Evidence Triage Tool — Day 1 Report

**Domain:** Digital Forensics
**Author's Scope:** Rapid Acquisition, Deleted Data Recovery, Forensic Preview Dashboard, Chain of Custody (individual role)
**Date:** July 2026
**Status:** Day 1 — Core acquisition pipeline (Calls, SMS, Contacts) implemented, tested, and verified.

---

## 1. Objective for Day 1

Build a working, end-to-end acquisition pipeline that:
- Pulls high-value artifacts (call logs, SMS, contacts) from a connected Android device
- Normalizes them into a single structured schema (Unified Event Model)
- Applies cryptographic hashing to every artifact for integrity
- Logs every action taken in a tamper-evident audit trail
- Outputs everything into a structured, per-device case folder

This forms the foundation ("always-works" acquisition track) that later stages (media metadata, deleted-data recovery, dashboard) will build on top of.

---

## 2. Acquisition Method

**Tooling:** Android Debug Bridge (ADB) + Android Content Provider queries (`content query`), requiring no root access for this track.

**Artifacts acquired:**

| Artifact | Content Provider URI |
|---|---|
| Call Logs | `content://call_log/calls` |
| SMS | `content://sms/` |
| Contacts | `content://com.android.contacts/data/phones` |

**Process flow:**
1. ADB shell command queries the relevant content provider.
2. Raw text output (`Row: 0 field=value, ...` format) is captured.
3. The raw output is immediately hashed (SHA-256) before any parsing, to preserve integrity of the original acquired data.
4. The raw text is parsed into one or more `Event` objects conforming to the Unified Event Model.
5. All normalized events are written to `evidence.json` inside a per-case folder.
6. Every step (query run, artifact hashed, case opened/closed) is recorded in a hash-chained audit log.

**Test environment:** Acquisition was developed and validated against an **Android Emulator (AVD, API 33, Google APIs system image)** running via Android Studio on Windows. A real physical Android device was also tested (see Section 5 — Key Findings) but hit a device-level security restriction, which is documented as a genuine forensic limitation rather than worked around.

---

## 3. Unified Event Model (Schema)

All artifacts — regardless of source app or acquisition method — are normalized into a single schema. This is the backbone that later stages (deleted-data recovery, dashboard, API) will consume without needing to know the original artifact type.

```python
class Event(BaseModel):
    event_id: str                     # unique identifier per event
    timestamp: datetime                # ISO 8601 event time
    source_app: str                    # e.g. "call_log", "sms", "contacts", "whatsapp"
    event_type: Literal["call", "sms", "contact", "media", "location", "chat"]
    is_deleted: bool = False
    recovery_method: Literal["live", "wal_recovery", "carved"] = "live"
    carve_status: Literal["intact", "partial", "carved"] = "intact"
    sha256_hash: str
    source_artifact_path: str
    content_payload: dict
    keyword_hits: list[str] = []
```

**Why `recovery_method` and `carve_status` exist even though Day 1 only produces `"live"` / `"intact"` data:** these fields are intentionally built in now so that later recovery stages (WAL/journal-based deleted-data recovery, WhatsApp decryption) can populate them without any schema changes — satisfying the requirement to flag partial/carved artifacts for analyst awareness.

---

## 4. Forensic Integrity Measures

- **Hashing:** SHA-256 computed over every pulled artifact immediately after acquisition, before parsing or transformation.
- **Audit log:** Every acquisition action (query executed, artifact hashed, case opened/closed) is appended to `audit_log.jsonl` — an append-only, line-per-action log.
- **Hash-chaining:** Each audit log entry stores:
  - `prev_hash` — the hash of the previous entry
  - `entry_hash` — the SHA-256 hash of the current entry's contents
  
  This forms a tamper-evident chain rooted at a genesis value of `"0" * 64`. Any modification to an earlier entry breaks the chain from that point forward, making tampering detectable.

- **Verification tool:** A standalone script, `verify_audit.py`, walks the entire chain and recomputes each entry's hash to confirm no entry has been altered.

**Key snippet — hash-chained audit logger:**
```python
def log(self, action: str, details: dict):
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "details": details,
        "prev_hash": self.last_hash,
    }
    entry_str = json.dumps(entry, sort_keys=True)
    entry_hash = hashlib.sha256(entry_str.encode()).hexdigest()
    entry["entry_hash"] = entry_hash
    with open(self.path, "a") as f:
        f.write(json.dumps(entry) + "\n")
    self.last_hash = entry_hash
```

**Key snippet — chain verification logic:**
```python
recomputed = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
if recomputed != stored_entry_hash:
    print(f"TAMPER DETECTED at line {i+1}: entry_hash mismatch")
```

### Live Tamper-Detection Test (performed and verified)
1. Ran `verify_audit.py` against the original, untouched audit log → result: **all 8 entries verified intact**.
2. Created a copy of the log and manually altered one character in a logged SHA-256 hash value (simulating an attempt to conceal evidence tampering).
3. Re-ran `verify_audit.py` against the tampered copy → result:
   ```
   TAMPER DETECTED at line 5: entry_hash mismatch (content was altered)
   Expected:   1942e7a939a39a98794051c79dac1dab69b3d0e7da88e08b8ee3d4bbf4810e25
   Recomputed: 821fc1dee5732c54cd104bdb27971e3fab0b3ba7aab728db65bb3d1d6934946f
   ```
4. This confirms the chain reliably detects tampering at the exact point of modification.

This is a reproducible, live-demonstrable proof of forensic soundness.

---

## 5. Key Technical Findings & Limitations

These findings are genuine engineering discoveries from today's build, documented honestly rather than glossed over — they directly inform the tool's scoping and are defensible talking points in review.

### 5.1 OEM/Hardened Device Restriction (Real Physical Device)
On a real, factory-reset physical Android device, running:
```
adb shell pm grant com.android.shell android.permission.READ_CALL_LOG
```
failed with:
```
SecurityException: grantRuntimePermission: Neither user 2000 nor current process
has android.permission.GRANT_RUNTIME_PERMISSIONS.
```
This means even **self-granting** of dangerous runtime permissions (READ_CALL_LOG, READ_SMS, READ_CONTACTS) to the ADB shell user was blocked by the device's security policy — a restriction beyond standard AOSP behavior, likely due to OEM hardening.

**Implication:** Non-root, content-provider-based acquisition is **not universally guaranteed** across all Android devices. It depends on the device/OEM security posture. This mirrors why commercial tools (Cellebrite UFED, Oxygen Forensic Detective) maintain device-specific unlock/exploit chains rather than relying on a single universal acquisition method.

### 5.2 SMS Write Restriction (Android Default-App Policy)
Since Android 4.4 (KitKat), only the app currently set as the **default SMS handler** may write to `content://sms/`. Attempts to insert synthetic test SMS via:
```
adb shell content insert --uri content://sms/inbox ...
```
were silently accepted by ADB (no error) but **never actually persisted** — querying the provider afterward returned no data.

**Resolution for testing:** Real SMS data was successfully seeded using the Android Emulator's built-in telephony simulation (Extended Controls → Phone → Receive SMS), which delivers messages through the actual telephony stack rather than a direct provider write.

**Implication:** This restriction only affects *writing/inserting* SMS data — it does not affect the tool's actual *read* path, which is what a forensic acquisition tool uses. This is not a limitation of the tool itself, but an important distinction to be able to explain if asked why direct ADB insertion doesn't work.

### 5.3 Contacts Require a Two-Table Insert
Android's Contacts Provider splits identity data across two linked tables:
- `raw_contacts` — creates the base contact record and returns an `_id`
- `data` — holds typed fields (e.g., phone numbers) linked via `raw_contact_id`

A usable contact requires inserting into both tables in sequence. This reflects the real underlying schema that the tool's parser must be able to handle when acquiring contact data from any real device.

### 5.4 Resulting Acquisition Tiering
These findings confirm a deliberate two-tier acquisition model for the overall tool:

| Tier | Conditions | Capability |
|---|---|---|
| **Tier 1 — Non-root** | Device unlocked, USB debugging authorized, permissions grantable | Calls, SMS, contacts, media metadata via content providers |
| **Tier 2 — Root/exploit required** | Locked device, hardened OEM security, or full app-database access needed | Full filesystem access, WhatsApp/Signal/Telegram database decryption, deleted-data carving |

---

## 6. Test Data Disclosure

All data referenced in this report and shown in the current prototype demo (call logs, SMS messages, contact record) is **synthetic test data seeded on an Android Emulator** for pipeline validation purposes. No real case or personal data was used. This distinction will be maintained and disclosed clearly in any live demonstration.

---

## 7. Day 1 Deliverables Completed

- [x] Unified Event Model schema (Pydantic) — finalized
- [x] ADB-based acquisition for call logs, SMS, and contacts
- [x] SHA-256 hashing of every acquired artifact
- [x] Hash-chained, tamper-evident audit logging
- [x] Standalone chain verification tool (`verify_audit.py`)
- [x] Live tamper-detection test performed and confirmed
- [x] Structured per-case output folder (`evidence.json` + `audit_log.jsonl`)

---

## 8. Roadmap — What Comes Next

| Stage | Scope |
|---|---|
| Day 2 | Media metadata acquisition (MTP); FastAPI skeleton to serve case-folder data |
| Day 3 | Deleted-data recovery — **scoped to WAL / rollback-journal parsing**, deliberately narrower than full unallocated-space/freelist carving (a multi-week research effort even for dedicated tools like Undark) |
| Day 4 | Integration of recovered data into the same Unified Event Model, surfaced through the same API/dashboard |
| Day 5 | WhatsApp decrypt + carve pipeline — **demonstrated only on a rooted test device/emulator**, using existing tools (wa-crypt-tools) rather than custom cryptography |
| Day 6 | Dashboard UI polish: keyword flagging (Aho-Corasick), date-range filtering, usability pass for non-technical field officers |
| Day 7 | Cross-validation of recovery output against reference tools (FQLite / Undark); documentation finalization |

**Explicitly out of scope, documented as known limitations:**
- Signal message recovery — infeasible without device-specific exploits due to Android Keystore-backed (hardware-backed) database encryption
- Telegram cache recovery — differently structured effort, not pursued given solo timeframe
- Full generic SQLite freeblock/freelist carver — narrowed to WAL/journal recovery instead
- Live-boot USB deployment — architecture is compatible (pure Python + platform-tools, no OS-level dependencies), but not built as bootable media within this timeframe

---

## 9. Why This Scoping Is the Right Engineering Decision

Commercial tools like **Cellebrite UFED** and **Oxygen Forensic Detective** maintain tiered, device-specific capabilities rather than a single universal extraction method — precisely because of the same constraints discovered in Section 5 (OEM security variance, app-level encryption, default-app restrictions). Presenting this tool with the same honest tiering, rather than a blanket "recovers everything" claim, demonstrates a correct understanding of the domain rather than a gap in capability.
