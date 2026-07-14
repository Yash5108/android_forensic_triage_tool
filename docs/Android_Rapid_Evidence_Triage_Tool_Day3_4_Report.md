# Android Rapid Evidence Triage Tool — Day 3 Report

**Domain:** Digital Forensics
**Author's Scope:** Deleted & Cached Data Recovery
**Date:** July 2026
**Status:** Day 3 — Two independent deleted-data recovery mechanisms built and validated: WAL-mode recovery (synthetic test data) and rollback-journal-mode recovery (synthetic test data + a real, emulator-acquired, root-pulled Android SMS database).

---

## 1. Objective for Day 3

Prove, with a controlled test case, that recently deleted SQLite row data can be recovered from a database's **Write-Ahead Log (WAL)** file — the scoped recovery technique chosen in place of a full generic freeblock/freelist carver (a multi-week research effort even for dedicated tools like Undark).

This is the mechanism underlying "recently deleted chat recovery" for apps (WhatsApp, Telegram, Signal) that use SQLite in WAL mode — recovery here does not require decryption or root; it exploits how SQLite itself defers writing changes to the main database file.

---

## 2. Background Concept (for presentation)

SQLite, when running in **WAL mode**, does not delete data immediately from the main `.db` file. Instead:
1. Changes (inserts, updates, deletes) are first appended to a separate `-wal` file as a sequence of **frames**, each containing a full **page image** — a snapshot of a database page at that point in time.
2. Periodically, or when the connection closes cleanly, SQLite **checkpoints** — merging WAL frames into the main database file and clearing the WAL.
3. **Before a checkpoint happens**, older page images in the WAL file may still contain rows that have since been logically deleted from the "current" view of the database (as returned by a normal SQL query).

**This is the recovery opportunity:** if a phone is seized before the next checkpoint, "deleted" content may still be physically present in the WAL file, recoverable by reading the file directly rather than through SQLite's own query engine (which correctly hides logically-deleted rows).

---

## 3. Test Methodology

### 3.1 Test Database Construction
A controlled SQLite database was created with WAL mode explicitly enabled:
```python
conn = sqlite3.connect(DB_PATH)
conn.execute("PRAGMA journal_mode=WAL;")
```
Four messages were inserted into a `messages` table, one containing a deliberately identifiable marker string: `SECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123`.

### 3.2 Simulating Real-World Deletion Without Checkpoint
An initial attempt to delete a row and observe the WAL file failed, because a **clean connection close automatically triggers a checkpoint**, merging and removing the WAL file — exactly as a well-behaved app would do on normal shutdown.

To realistically simulate the forensic scenario (an app deletes a message, but the device is seized before the next checkpoint), the test was corrected to:
1. Delete the target row (`DELETE FROM messages WHERE id = 3`)
2. Commit the transaction
3. **Deliberately avoid a clean shutdown** using `os._exit(0)`, bypassing Python's and SQLite's normal cleanup — simulating an abrupt stop (e.g., device power-off, app kill, seizure)

This produced a real `chat_test.db-wal` file (4,152 bytes) alongside the main database, confirming the uncheckpointed delete was captured in the WAL as expected.

### 3.3 Confirming Normal Queries Hide the Deleted Row
A read-only SQL query against the database (`SELECT * FROM messages`) correctly returned only the 3 non-deleted messages — confirming that SQLite's query engine properly enforces the deletion logically, and that any recovery must bypass this layer and read the WAL file's raw bytes directly.

### 3.4 Raw WAL File Inspection (Proof of Concept)
A direct byte-level search of the WAL file confirmed the deleted message's exact text was still physically present:
```python
'SECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123' in open('chat_test.db-wal','rb').read().decode('latin-1')
# → True
```
This validated the core premise before investing in a structured parser.

---

## 4. WAL Parser Implementation

Rather than manually parsing SQLite's B-tree cell structures within each page (a much deeper, error-prone effort), the parser takes a scoped approach:

1. **Read the WAL file header** (32 bytes) and each subsequent **frame header** (24 bytes) to correctly step through the file frame-by-frame.
2. **Extract each frame's full page image** (page size determined from the main database file's header, e.g. 4096 bytes).
3. **Scan each page image for printable text runs** (ASCII range 32–126, minimum length threshold) — a text-carving approach rather than full row/cell reconstruction.

**Key snippet — WAL frame stepping:**
```python
def extract_wal_pages(wal_path: str, page_size: int) -> list[bytes]:
    pages = []
    with open(wal_path, "rb") as f:
        f.read(WAL_HEADER_SIZE)  # skip 32-byte WAL header
        while True:
            frame_header = f.read(FRAME_HEADER_SIZE)  # 24-byte frame header
            if len(frame_header) < FRAME_HEADER_SIZE:
                break
            page_data = f.read(page_size)
            if len(page_data) < page_size:
                break
            pages.append(page_data)
    return pages
```

**Key snippet — printable string extraction:**
```python
def extract_text_strings(data: bytes, min_len: int = 8) -> list[str]:
    results = []
    current = bytearray()
    for byte in data:
        if 32 <= byte <= 126:
            current.append(byte)
        else:
            if len(current) >= min_len:
                results.append(current.decode("ascii", errors="ignore"))
            current = bytearray()
    if len(current) >= min_len:
        results.append(current.decode("ascii", errors="ignore"))
    return results
```

### Result
Running the parser against the test WAL file recovered **all 4 original messages from a single page image, including the deleted one**:
```
AliceSECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123f
```
This confirms the recovery technique works end-to-end: delete → uncheckpointed WAL → raw page extraction → text recovery, without needing root access or decryption, for any SQLite database running in WAL mode.

---

## 5. Integration into the Unified Event Model

Recovered content is converted into `Event` objects using fields specifically designed in Day 1 for this purpose:

```python
Event(
    event_id=str(uuid.uuid4()),
    timestamp=datetime.now(tz=timezone.utc),
    source_app="sqlite_wal_recovery",
    event_type="chat",
    is_deleted=True,
    recovery_method="wal_recovery",
    carve_status="carved",
    sha256_hash=artifact_hash,
    source_artifact_path=source_path,
    content_payload={"recovered_string": s},
)
```

**Honest, documented limitation:** Recovered events use the **recovery time** as their timestamp, not the original message's true timestamp. This is because the current approach performs raw text-string carving across page images rather than structured row/cell parsing (which would require decoding SQLite's B-tree cell headers to correctly associate each recovered string with its original row and column, including the true `timestamp` column value). This is a direct, deliberate consequence of the Day 0 scoping decision to implement WAL/journal-based recovery rather than a full generic carver — full timestamp attribution is identified as a natural next enhancement rather than a gap in the current design.

Similarly, `carve_status: "carved"` (rather than `"intact"`) is used deliberately for all WAL-recovered content, correctly signaling to an analyst that this data was reconstructed via string carving rather than cleanly extracted, satisfying the requirement to flag partial/carved artifacts for analyst awareness.

---

## 6. Automated Validation (pytest)

The manual proof-of-concept was formalized into an automated `pytest` suite (`test_wal_recovery.py`), so the recovery capability is repeatable and verifiable on demand rather than relying on a one-off manual run.

**Key challenge — reproducing the abrupt-stop scenario inside a test runner:** A normal SQLite connection close (`conn.close()`) triggers an automatic checkpoint, which merges and deletes the WAL file — this is correct SQLite behavior, but it means a naive pytest fixture that builds the test database in-process will never produce a WAL file to test against (confirmed by an initial failed test run: `AssertionError: WAL file was not created`).

**Fix:** The database setup and abrupt-stop simulation (`os._exit(0)`, bypassing all cleanup) was moved into a separate helper script (`_wal_test_setup_helper.py`), which pytest invokes as a **subprocess**. This lets the subprocess terminate abruptly — leaving its WAL file uncheckpointed — while the main pytest process survives to inspect the result. This mirrors the real forensic scenario more faithfully than any in-process test could: an app or device is not stopped gracefully when seized, and the test setup now reflects that.

**Test suite results:**
```
test_wal_recovery.py::test_wal_file_exists PASSED
test_wal_recovery.py::test_deleted_message_recovered PASSED
test_wal_recovery.py::test_non_deleted_messages_also_present PASSED
================================================== 3 passed in 0.23s ==================================================
```

- `test_wal_file_exists` — confirms the uncheckpointed WAL file is present and readable, and that at least one page was extracted.
- `test_deleted_message_recovered` — the core test: asserts the exact known-deleted marker string is present in the recovered content, formally proving the recovery mechanism.
- `test_non_deleted_messages_also_present` — sanity check that the parser reads genuine content rather than noise, by confirming non-deleted messages also appear as expected.

This test suite can be re-run at any time (`python -m pytest test_wal_recovery.py -v`) to confirm the recovery pipeline hasn't regressed as the codebase evolves — a meaningful piece of evidence for the "Verification & Quality" requirement.

---

## 7. Second Recovery Path: Rollback-Journal Mode

### 7.1 Why This Was Needed
WAL mode is not the only journaling mode SQLite databases use. When investigating a real Android database — the built-in SMS provider's `mmssms.db` — its journal mode was checked directly:
```
adb shell "sqlite3 /data/data/com.android.providers.telephony/databases/mmssms.db 'PRAGMA journal_mode;'"
→ delete
```
This is a genuine, important finding: **not every app/database uses WAL mode.** Some — including Android's own core SMS database — use the older **rollback-journal** mode (`delete`, `truncate`, or `persist` variants). A tool that only implements WAL recovery would silently fail to recover anything from a database like this. A second, format-specific recovery path was therefore built, rather than assuming one technique covers all cases.

### 7.2 Rollback-Journal Format (for presentation)
In rollback-journal mode, before modifying any page, SQLite writes the **original, pre-transaction version of that page** into a `<dbname>-journal` file. On a clean commit, this journal is deleted. If the process is interrupted mid-transaction, the journal survives — containing the exact pre-delete page image.

The documented header format:
```
Offset   Size   Field
0        8      Magic header bytes: 0xd9 0xd5 0x05 0xf9 0x20 0xa1 0x63 0xd7
8        4      Page count in journal (or 0xFFFFFFFF = "all pages")
12       4      Random nonce (used for page checksums)
16       4      Initial database size in pages
20       4      Disk sector size
24       4      Page size
```

### 7.3 Key Finding: Zeroed Headers Are Normal, Not a Bug
An initial parser attempt failed with a magic-bytes mismatch. Inspecting the raw header revealed it was **all zeros** (`0000000000000000`), not the expected magic number. This is genuine, correct SQLite behavior: SQLite writes a **zeroed header first**, and only fills in the real magic number after safely syncing page data to disk — a safety mechanism preventing a partially-written journal from being mistaken for a complete, valid one during crash recovery.

Because the test's abrupt-stop technique (`os._exit(0)`) deliberately interrupts *before* this final sync, it reliably captures the journal in this "zeroed header, but page data already present" state. **This has real forensic significance:** a journal file recovered from a genuinely seized device could be in either state (valid header or zeroed header) depending on the exact moment of interruption, and a robust recovery tool must handle both.

**Resulting design decision:** rather than relying on the header to locate page boundaries, the parser scans the **entire journal file** for printable text content — a text-carving approach consistent with the WAL parser's philosophy, and one that works regardless of header validity. The parser explicitly reports header status (`valid` vs `zeroed_or_invalid`) alongside recovered content, so this ambiguity is surfaced to the analyst rather than hidden.

**Key snippet:**
```python
def recover_from_journal(journal_path: str) -> dict:
    with open(journal_path, "rb") as f:
        raw = f.read()
    header_valid = raw[:8] == JOURNAL_HEADER_MAGIC
    header_status = "valid" if header_valid else "zeroed_or_invalid"
    strings_found = extract_text_strings(raw)
    return {"header_status": header_status, "recovered_strings": strings_found}
```

### 7.4 Test Result (Controlled Test Database)
Running the parser against a controlled test journal (containing a known deleted marker string, `SECRET_DELETED_ROLLBACK_JOURNAL_MSG_XYZ789`) recovered all 4 original messages, including the deleted one:
```
Journal header status: zeroed_or_invalid
Recovered 4 string(s):
  BobGot it, see you thenf
  AliceSECRET_DELETED_ROLLBACK_JOURNAL_MSG_XYZ789f
  BobYes, 5pm works for mef
  AliceHey, are we still on for tomorrow?f
```

### 7.5 Automated Validation (pytest)
Following the same pattern as the WAL test suite, a subprocess-based fixture (`_journal_test_setup_helper.py`) was used to realistically create an uncommitted, abruptly-terminated journal file for testing:
```
test_journal_recovery.py::test_journal_file_produces_strings PASSED
test_journal_recovery.py::test_deleted_message_recovered PASSED
test_journal_recovery.py::test_non_deleted_messages_also_present PASSED
================================================== 3 passed in 0.15s ==================================================
```
**Debugging note:** an early run of this test failed silently because a file-path constant (`TEST_DB`) had been edited in the editor but the edit did not persist to disk — a reminder to always verify file contents directly (`type <file>`) rather than assuming an edit was saved, especially when a test's behavior doesn't change after an intended fix.

With this, the tool now has **two independently validated recovery mechanisms** — WAL-mode and rollback-journal-mode — covering the two most common SQLite journaling configurations found across Android apps.

---

## 8. Real-World Validation: Recovery Against a Genuine On-Device Database (Emulator-Acquired)

### 8.1 Scope and Honest Terminology
This validation was performed against an **Android Emulator (AVD)**, rooted via `adb root`, **not a physical device**. This distinction is stated explicitly and should be maintained in all future reporting: the emulator runs genuine, unmodified Android OS code (the same `content` providers, SQLite engine, and file formats as physical hardware), so the recovery mechanism proven here is not emulator-specific — but the *acquisition path* (root access method, USB/driver behavior, OEM security posture) can differ significantly on physical hardware, as already documented from testing against a real physical phone (Section 5.1 of the Day 1 report), where OEM hardening blocked even shell-level permission grants.

### 8.2 Locating a Real Target Database
The device's own SMS provider database was located via root shell access:
```
adb shell find /data/data -iname "mmssms.db*"
→ /data/data/com.android.providers.telephony/databases/mmssms.db
```
This is Android's genuine, unmodified SMS storage — not a synthetic test file — confirmed to use rollback-journal (`delete`) mode, making it the correct real-world target for the journal parser built in Section 7.

### 8.3 Producing a Real, Uncommitted Journal File
Multiple approaches to trigger a real on-device delete inside an open, uncommitted transaction were attempted:
- Backgrounding a `sqlite3` process on-device via `adb shell "... & pkill ..."` — the background process was cleaned up when the ADB shell session closed, leaving no journal.
- Driving an interactive `sqlite3` session from a Python subprocess on the host machine, then killing the host-side process — this closed the pipe but did not necessarily kill the *remote* on-device process, and no journal was produced.
- Keeping stdin open indefinitely with `tail -f /dev/null` before forcibly killing — this caused the ADB shell command to hang indefinitely, requiring manual interruption (Ctrl+C).

**The manual Ctrl+C interruption of the hung command turned out to be the successful abrupt-stop event** — it killed the on-device `sqlite3` process abruptly enough to leave a real, uncommitted journal file on disk:
```
adb shell ls -la /data/data/com.android.providers.telephony/databases/
→ mmssms.db          118784 bytes
→ mmssms.db-journal   16928 bytes
```
This is a documented, honest account of the actual (somewhat improvised) path to a real result, rather than a claim that the abrupt-stop technique was engineered perfectly on the first attempt — a genuine reflection of how forensic acquisition timing often works in practice: the exact moment of interruption is frequently outside the investigator's precise control.

### 8.4 Recovery Result
Both files were pulled to the host machine and run through the existing `journal_parser.py` without modification:
```
Header status: zeroed_or_invalid
Recovered 6 string(s):
  6505551212
  Android is always a scom.google.android.apps.messagingm
  6505551212
  Android is always a sweet treat!com.google.android.apps.messaging{
  Android is always a s
  Android is always a sweet treat!{
```
The deleted message's full original text (**"Android is always a sweet treat!"**) was successfully recovered, alongside the associated phone number and the originating app's package name (`com.google.android.apps.messaging`) — both useful contextual metadata that a real investigation would want. A second, truncated fragment of the same message was also recovered, reflecting a partial/earlier page state captured during the interrupted write.

### 8.5 Significance
This result demonstrates the complete, intended pipeline working end-to-end against a genuine Android database, using the same parser code validated against synthetic test data in Section 7 — no special-casing or modification was needed to handle the real file. This is strong evidence that the recovery technique generalizes beyond the controlled test case it was originally developed against.

Evidence files from this test are preserved in `emulator_acquired_evidence/` for reproducibility.

---

## 9. Cross-Validation Against a Reference Tool (FQLite)

### 9.1 Purpose
Per the original verification plan, the tool's recovery output was cross-checked against an established, independently developed reference tool — **FQLite v4.22** (Pawlaszczyk & Hummert), a peer-reviewed, academically published SQLite forensic recovery tool ("Making the Invisible Visible – Techniques for Recovering Deleted SQLite Data Records," *International Journal of Cyber Forensics and Advanced Threat Investigations*, 2021). This addresses the "depth and accuracy of artifact and deleted-data recovery" evaluation criterion with an independent point of comparison, rather than relying solely on this project's own tests.

### 9.2 Setup
FQLite (Windows installer build, bundled JRE) was installed and pointed at the same controlled test database used in Section 3 (`test_data/chat_test.db`), which contains a known, deliberately identifiable deleted message marker: `SECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123`.

FQLite loads a database and its associated WAL file as two separate, browsable entries, each exposing their own table structure — allowing inspection of both the main `.db` file and the `-wal` file independently.

### 9.3 Test 1 — Searching the WAL File Specifically
Using FQLite's full-text search against the `chat_test.db-wal` entry:
- Searching for `"Alice"` (a sender name appearing in **two** messages in the test data — one intact, one deleted) returned only **1 match**, corresponding to the intact "Hey, are we still on for tomorrow?" message.
- Searching for the deleted marker string directly against the WAL entry returned **0 matches**.

**Interpretation:** FQLite's WAL-specific view appears to require stricter structural/checksum validity to parse a frame into a row — it did not surface the deleted row from this particular WAL frame. This is a genuinely useful, honest finding: FQLite's own table view for `chat_test.db-wal` displayed only 1 structured row (correctly labeled with `sender`, `body`, `timestamp` columns) despite the WAL file containing more recoverable content, as this project's own tool had already demonstrated (Section 3.4).

### 9.4 Test 2 — Searching the Main Database File
The same deleted marker string was then searched against the **main `chat_test.db` file** (not the WAL entry) using FQLite's full-text search:
```
"SECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123"
table: messages   row: 3   column: 8
→ 1 match
```
**FQLite successfully recovered the identical deleted message content — but from the main database file's freelist/unallocated space, not from the WAL file.** This is consistent with FQLite's documented approach (per its published paper), which centers on freelist and unallocated-space carving within the primary database file.

### 9.5 Result and Interpretation
Both tools independently recovered the exact same deleted content, but via two different mechanisms operating on two different parts of the same forensic artifact set:

| | This project's tool | FQLite |
|---|---|---|
| **Recovery target** | WAL file, direct frame/page text-carving | Main `.db` file, freelist/unallocated-space analysis |
| **Found the deleted message?** | Yes (Section 3.4) | Yes (main file only, not WAL) |
| **Row/column structure preserved?** | No (raw text fragments) | Yes (correctly identified `sender`, `body`, `timestamp` columns) |
| **Found it in the WAL file specifically?** | Yes | No (0 matches in WAL-specific search) |

This is a meaningful, two-sided cross-validation outcome:
- **Convergent validation:** two independently engineered tools, using different techniques, agree on the actual deleted content — this substantially increases confidence that the recovered string is a genuine artifact of the deletion, not a parsing artifact or false positive.
- **Complementary coverage, not a strict subset:** this project's WAL-focused carving approach recovered content from a location (the uncheckpointed WAL frame) that FQLite's WAL view did not surface in this test, suggesting the two tools have complementary rather than identical coverage — a broader, more aggressive text-carving approach (this project) can catch content that a stricter, structurally-validated approach (FQLite's WAL parsing) may miss, at the cost of not preserving row/column structure the way FQLite does for content it does recover.

This trade-off is exactly why recovered events in this project's Unified Event Model are explicitly flagged `carve_status: "carved"` rather than `"intact"` — signaling to an analyst that the content, while genuine, has not been structurally validated to the same degree a tool like FQLite achieves for the records it successfully parses.

---

## 10. Day 3 Deliverables Completed

- [x] Controlled test SQLite database with WAL mode enabled
- [x] Realistic simulation of an uncheckpointed delete (abrupt-stop scenario)
- [x] Confirmed normal SQL queries correctly hide deleted rows (establishing the need for raw file parsing)
- [x] Raw byte-level proof that deleted content persists in the WAL file
- [x] Working WAL frame/page parser (`wal_parser.py`)
- [x] Confirmed recovery of a specific, known-deleted test message from the WAL file
- [x] Recovered content correctly mapped into the Unified Event Model with honest `recovery_method` / `carve_status` flags
- [x] Automated `pytest` suite formally validating the WAL recovery mechanism
- [x] Second recovery parser built for rollback-journal mode (`journal_parser.py`), addressing a real database (Android's own SMS provider) that does not use WAL
- [x] Automated `pytest` suite formally validating the rollback-journal recovery mechanism
- [x] Real-world validation: recovered a genuine deleted SMS message from an emulator-acquired, root-pulled `mmssms.db` + journal file pair, using the parser unmodified
- [x] Cross-validated recovery output against FQLite (v4.22), an independent, peer-reviewed reference tool — confirmed convergent recovery of the same deleted content via a different mechanism (freelist/unallocated-space analysis vs. this project's WAL-frame text-carving)

---

## 11. Known Limitations (for the final report)

- **Timestamp attribution:** Recovered strings are tagged with recovery time, not original message time, due to the string-carving (not row-level) approach used by both parsers.
- **No row/column association:** A recovered string is not currently linked back to which table, column, or row it originally belonged to — it is recovered as a raw fragment. Row-level reconstruction would require B-tree cell header parsing, explicitly out of scope for this project's timeframe.
- **Emulator vs. physical device:** The real-recovery validation in Section 8 was performed on a rooted Android Emulator, not physical hardware. The recovery mechanism itself is a property of SQLite and Android's own file formats, so it is expected to generalize to physical devices — but the acquisition path (achieving root, transferring files) may differ, as already observed with the physical device's OEM permission restrictions.
- **Single-page/small test cases:** Test databases used were small enough to produce a single WAL page or a single journal segment. Behavior across larger, multi-page files has not yet been validated.
- **WhatsApp/Signal/Telegram not yet attempted:** Both recovery parsers have only been validated against unencrypted SQLite databases (test data and Android's native SMS provider). Applying them to WhatsApp requires an additional decryption step (crypt14/15) before carving; Signal's Keystore-backed encryption is expected to remain out of reach without a device-specific exploit, consistent with the Day 0 scoping decision.

---

## 12. What's Next

- Wire both WAL and rollback-journal recovery into `main.py` so recovered events appear in `evidence.json` alongside live-acquired data. *(Completed — see integration note below.)*
- Test against larger, multi-page WAL and journal files to confirm both parsers scale correctly.
- Attempt the WhatsApp decrypt (via wa-crypt-tools) → carve pipeline on a rooted test device, per the original Day 0 plan (Section 3 of the initial scoping).
- Investigate why FQLite's WAL-specific view did not surface the deleted row that both this project's tool and FQLite's own main-file freelist scan found — understanding this gap could reveal whether it's a genuine coverage difference or a test-setup artifact worth accounting for in documentation.

---

## 13. Integration Note (Post-Day-3)

Both recovery parsers (WAL and rollback-journal) were subsequently wired directly into `main.py`, so recovered/deleted content is automatically included in `evidence.json` alongside live-acquired data whenever WAL/journal files are present for a configured target database. This was verified by:
- Running `main.py` against `emulator_acquired_evidence/emulator_mmssms_delete_test.db`, confirming recovered events appear correctly tagged (`is_deleted: true`, `recovery_method: "carved"`, `carve_status: "carved"`) in the resulting `evidence.json`.
- Querying the existing FastAPI backend's keyword-search endpoint (`/case/{id}/events?keyword=...`) and confirming it correctly surfaces recovered/deleted content alongside live data in a single unified search — proving the full acquisition → recovery → API pipeline works end-to-end without additional backend changes.

**Bug found and fixed during integration:** the recovery block was initially placed after the `evidence.json` write statement, so recovered events were computed but never persisted to disk. Reordering the code (recovery before the file write) resolved this — a reminder to verify output artifacts directly rather than assuming code order guarantees correct behavior.
