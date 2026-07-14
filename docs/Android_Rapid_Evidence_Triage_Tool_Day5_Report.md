# Android Rapid Evidence Triage Tool — Day 5 Report

**Domain:** Digital Forensics
**Author's Scope:** Deleted & Cached Data Recovery — WhatsApp
**Date:** July 2026
**Status:** Day 5 — Complete. Real, deleted WhatsApp messages recovered from a live, actively-used WhatsApp account (unencrypted runtime database) via the existing WAL parser, formally validated with an automated pytest suite, cross-confirmed via a second, independent path (decryption of an offline `.crypt14` backup using wa-crypt-tools), and tested against both of WhatsApp's local deletion mechanisms ("Delete for me" and "Delete for everyone").

---

## 1. Objective for Day 5

Validate deleted-data recovery against WhatsApp specifically — the flagship "high-value emerging app" target named in the original problem statement — using a real WhatsApp account rather than only a scoped SQLite test case.

---

## 2. Setup: Real WhatsApp Account on a Rooted Emulator

### 2.1 Why a Real Account, Not Just Sample Data
While wa-crypt-tools ships with sample/test encrypted database fixtures sufficient to validate a decryption pipeline in isolation, a real account provides a more convincing, end-to-end demonstration: real message creation, a real user-triggered deletion, and recovery from the exact live environment a seized device would present.

### 2.2 Overcoming Emulator Verification Limitations
WhatsApp requires SMS-based OTP verification, which an Android Emulator cannot receive directly (no real telecom connectivity). This was resolved using WhatsApp's standard multi-device-adjacent verification flow: a **newly activated SIM card** was inserted into a separate, non-rooted physical device solely to receive the OTP SMS; the 6-digit code was then manually entered into WhatsApp running on the rooted emulator. Root/non-root status of the SIM-holding device was irrelevant, since it served only as an SMS mailbox — all subsequent investigation was performed on the rooted emulator.

This setup avoided disrupting any pre-existing WhatsApp account (a fresh, previously-unused SIM was used specifically to sidestep the account-transfer/logout behavior that would occur if an already-active number were re-verified on a new device).

### 2.3 Test Data Creation
A short conversation was created within the app, including a message containing a unique, identifiable marker string (`SECRET_WHATSAPP_MESSAGE_XYZ987`), which was then deleted via WhatsApp's **"Delete for me"** option — the standard, most common deletion action a user performs, and the correct target for local, on-device recovery. A second deletion type, "Delete for everyone," was investigated separately (Section 8).

---

## 3. Locating and Acquiring WhatsApp's Database

### 3.1 Root Access Requirement Confirmed
As anticipated in earlier scoping (Day 0/Day 3 documentation), WhatsApp's data directory is only accessible with root:
```
find: '/data/data/com.whatsapp': Permission denied   (without root)
```
Root access was re-established via `adb root` (noting that root status had silently dropped following an emulator restart during WhatsApp installation/setup — re-verifying `adb shell id` before acquisition steps is now treated as a standard pre-flight check).

### 3.2 Key Finding: The Live Runtime Database Is Not Encrypted
Locating WhatsApp's database files revealed:
```
/data/data/com.whatsapp/databases/msgstore.db
/data/data/com.whatsapp/databases/msgstore.db-wal
/data/data/com.whatsapp/databases/msgstore.db-shm
```
This is a significant, presentation-worthy finding: **while WhatsApp is actively running, its message database is stored in a decrypted, directly-readable state** at this path. The `.crypt14`/`.crypt15` encrypted format — the target originally scoped for the wa-crypt-tools decryption pipeline — applies specifically to WhatsApp's **periodic backup file** (typically written once daily to external/shared storage), not to the live runtime database used while the app is active.

**Practical implication:** with root access to a device where WhatsApp is (or recently was) running, deleted-message recovery is achievable directly against the live `msgstore.db` + `msgstore.db-wal` pair, **without requiring any decryption step**. The crypt14/15 decryption pipeline remains necessary only for the scenario where investigators have access solely to an offline backup file, without live app/process access (see Section 7).

### 3.3 Acquisition
Both files were pulled directly:
```
adb pull /data/data/com.whatsapp/databases/msgstore.db
adb pull /data/data/com.whatsapp/databases/msgstore.db-wal
```
Resulting in a 2,539,520-byte database and a 420,272-byte WAL file — a real, substantial, production-schema WhatsApp database (170+ tables, reflecting the significant schema complexity of the current WhatsApp version), not a synthetic minimal test file.

---

## 4. Investigating WhatsApp's Modern Schema

### 4.1 Schema Complexity
Modern WhatsApp's database schema is deeply normalized across **170+ tables** — a substantial departure from the single flat `messages` table assumed in older forensic literature and in this project's original Day 0 research. Locating message content required direct schema inspection rather than relying on prior assumptions:
```sql
SELECT name FROM sqlite_master WHERE type='table';
```

### 4.2 Locating Message Content
An initial hypothesis — that message text lives in a `message_text` table — was tested and disproven: `message_text` contains only link-preview/styling metadata (`description`, `page_title`, `url`, `font_style`, etc.), no message body content.

The actual message content was found directly in the `message` table's `text_data` column:
```sql
PRAGMA table_info(message);
-- ... text_data TEXT ...
```

### 4.3 Key Finding: "Delete for Me" Is a Soft-Delete, Not a Row Deletion
Querying recent rows in the `message` table revealed the deleted message record still exists as a row, but with `text_data = NULL` and `message_type = 7` (a placeholder/tombstone type), rather than the row having been removed via a SQL `DELETE` statement:
```
(3, 2, 1, 'AC94F34CF6EF5A7E14E1FCF61F3F0DF0', 0, 6, 0, 0, ..., text_data=None, ...)
```
The `message_revoked` table (initially suspected as a possible tombstone/audit table) was checked and found empty at this point, ruling it out as the mechanism behind "Delete for me" — it turned out instead to be the audit table for "Delete for everyone" (confirmed later in Section 8).

**Forensic significance:** because WhatsApp's "Delete for me" is implemented as an `UPDATE` (nulling `text_data`) rather than a `DELETE`, the original pre-update value still triggers a genuine WAL page write containing the prior page image — the exact same recovery opportunity this project's WAL parser was built to exploit for `DELETE` operations, confirming the technique generalizes to `UPDATE`-based soft-deletes as well.

---

## 5. Recovery Result ("Delete for Me")

The existing `wal_parser.py` — built and validated entirely against synthetic SQLite test data in Day 3, with no WhatsApp-specific modifications — was run directly against the pulled `msgstore.db` / `msgstore.db-wal` pair.

**Result:** the deleted marker message was recovered from **four separate WAL pages** (18, 53, 57, 64), each also containing the message's `key_id` (`3A414376CBDB47E4AAD6`) and related message key IDs, allowing direct cross-reference back to the specific message record identified in Section 4.3:
```
--- Page 18 ---
  ACE533E4F177956EFBBA310D15B07FE9
  SECRET_WHATSAPP_MESSAGE_XYZ987
  3A414376CBDB47E4AAD6
  AC94F34CF6EF5A7E14E1FCF61F3F0DF0
  AC877110ABAC5C1AA0A1FB833D340B6E

--- Page 22 ---
  secret_whatsapp_message_xyz9871 g
```
A lowercase, slightly-mangled variant on Page 22 is consistent with WhatsApp's **full-text search index tables** (`message_ftsv2` and related FTS shadow tables, visible in the schema listing) maintaining their own normalized copy of message content — meaning FTS index artifacts represent an additional, distinct recovery surface beyond the primary `message` table, noted here as a direction for further investigation rather than pursued further within Day 5's scope.

---

## 6. Automated Validation (pytest)

To ensure this result is reproducible rather than a one-off manual find, the evidence files were preserved (`whatsapp_evidence/`) and a dedicated pytest suite was written:
```
test_whatsapp_recovery.py::test_wal_file_exists_and_has_pages PASSED
test_whatsapp_recovery.py::test_deleted_whatsapp_message_recovered PASSED
test_whatsapp_recovery.py::test_recovered_message_linked_to_key_id PASSED
================================================== 3 passed in 0.23s ==================================================
```
- `test_wal_file_exists_and_has_pages` — confirms the evidence WAL file is present and parseable.
- `test_deleted_whatsapp_message_recovered` — the core test: confirms the exact deleted marker text is recoverable.
- `test_recovered_message_linked_to_key_id` — confirms the recovered content co-occurs with the message's `key_id`, supporting cross-referencing recovered fragments back to structured message metadata.

---

## 7. Fallback Path: Decrypting an Offline `.crypt14` Backup

### 7.1 Purpose
While Sections 3–6 demonstrated recovery directly from WhatsApp's live, unencrypted runtime database, this section addresses the complementary scenario: an investigator has root access to a device but the WhatsApp app is not currently running (or its live database is otherwise inaccessible), and only WhatsApp's periodic encrypted backup file is available. This requires the decrypt-first pipeline originally scoped in Day 0.

### 7.2 Locating the Backup and Key
A manual backup was triggered from WhatsApp's in-app settings (Settings → Chats → Chat backup → Back up), producing a local `.crypt14` file. This file was located via a full-filesystem root search (necessary because modern Android's scoped storage places it under an app-specific media path rather than the classic `/sdcard/WhatsApp/` location assumed in older forensic literature):
```
adb shell find / -iname "msgstore.db.crypt*"
→ /storage/emulated/0/Android/media/com.whatsapp/WhatsApp/Databases/msgstore.db.crypt14
```
The corresponding decryption key was located directly within WhatsApp's private app data:
```
/data/data/com.whatsapp/files/key   (158 bytes)
```
Both files require root access to reach, consistent with this project's established Tier 2 (rooted-device) acquisition model.

### 7.3 Decryption
Both files were pulled to the host machine and decrypted using **wa-crypt-tools** (`wadecrypt`), per the original Day 0 tooling plan:
```
wadecrypt test_data/whatsapp_key test_data/msgstore.db.crypt14 test_data/whatsapp_decrypted.db
→ [I] Crypt12/14 key loaded
→ [I] Done
```

### 7.4 Verification
The output file was confirmed to be a valid SQLite database (correct magic header, `SQLite format 3\x00`), and directly queryable:
```
(7, 'Delete imediately', 0)
(6, 'Message noted', 0)
(4, 'Hey', 0)
(3, None, 7)
(2, None, 7)
(1, None, None)
```
Notably, the same soft-delete tombstone pattern identified in Section 4.3 (`text_data = NULL`, `message_type = 7`) is present here too, confirming that content deleted via "Delete for me" persists in this same recognizable pattern through the backup/decrypt pipeline, not just in the live runtime database.

### 7.5 Result
This confirms the complete originally-scoped Day 0 pipeline — **decrypt (wa-crypt-tools) → read/carve** — works end-to-end against a real, device-acquired `.crypt14` backup. Combined with Sections 3–6 (live database recovery), the tool now supports **two independent WhatsApp acquisition paths**, covering both the "app currently running" and "app not running, backup only" scenarios an investigator might encounter.

**Noted limitation:** WhatsApp's backup file is a single-snapshot `.crypt14` archive without an accompanying WAL or rollback-journal file, so the WAL/journal-carving technique used elsewhere in this project does not directly apply to the decrypted backup itself. Recovering deleted content specifically from within a decrypted backup (as opposed to the tombstoned-but-still-visible pattern observed here) would require unallocated-space/freelist scanning within the single decrypted file — the same class of technique FQLite uses (see Section 9 of the Day 3 report) — and is noted as a direction for further work rather than completed within Day 5's scope.

---

## 8. "Delete for Everyone" vs. "Delete for Me": Comparative Investigation

### 8.1 Motivation
Sections 3–6 validated recovery against "Delete for me" — a purely local, client-side deletion. WhatsApp also offers **"Delete for everyone"**, which additionally sends a revoke instruction to the recipient(s), and is only available within a limited time window (approximately 2 days of sending). This mechanism was investigated separately to determine whether it behaves differently at the database level, and whether the same recovery technique still applies.

### 8.2 Test Method
A new test message (`SECRET_DELETE_FOR_EVERYONE_TEST_ABC123`) was sent and then deleted using **"Delete for everyone"** rather than "Delete for me." The live database and WAL file were pulled immediately afterward, using the same acquisition commands as Section 3.3.

### 8.3 Key Finding: A Distinct Tombstone Type, Plus a New Metadata Signal
Querying the `message` table showed the same soft-delete pattern as before — `text_data = NULL` — but with **`message_type = 15`**, distinct from the `message_type = 7` value observed for "Delete for me" (Section 4.3). This means the two deletion types are **distinguishable from message metadata alone**, even before considering recovered content.

Additionally, the `message_revoked` table — found empty during the original "Delete for me" test (Section 4.3) — was now populated:
```
(7, 'AC14765D9D862F63898254645ABD3276', None, 1783982201948)
(8, 'AC952F0F2C112A1F2BDA6514F32929C8', None, 1783982347453)
```
Each row records the revoked message's `key_id` and a `revoke_timestamp`. This confirms `message_revoked` is specifically the audit table for "Delete for everyone," not "Delete for me" — and provides a **valuable forensic signal in its own right**: it proves definitively that a message was revoked, with an exact timestamp, independent of whether the original message content is separately recoverable.

### 8.4 Recovery Result
The existing `wal_parser.py` was run against the fresh pull without any modification. The deleted marker text was recovered from **five separate WAL pages** (2, 59, 63, 93, 97), alongside the message's `key_id` (`AC952F0F2C112A1F2BDA6514F32929C8`) — consistent with the recovery pattern established in Section 5, including the same lowercase FTS-index-derived variant observed there.

### 8.5 Conclusion
Both WhatsApp deletion types are implemented as local soft-delete `UPDATE` operations rather than true row deletions, meaning **both are recoverable via the same WAL-carving technique** without requiring any deletion-type-specific handling in the parser. The two types are distinguished by `message_type` (7 vs. 15) and by whether a corresponding `message_revoked` entry exists — information that can be surfaced to an analyst alongside recovered content for additional context.

| | "Delete for me" | "Delete for everyone" |
|---|---|---|
| Mechanism | Local `UPDATE`, nulls `text_data` | Local `UPDATE`, nulls `text_data` + revoke record |
| `message_type` | 7 | 15 |
| `message_revoked` table | Empty | Populated (`revoked_key_id`, `revoke_timestamp`) |
| Recoverable via WAL carving | Yes | Yes |
| Extra forensic signal | None | Explicit revocation record, useful even if text is unrecoverable |

---

## 9. Day 5 Deliverables Completed

- [x] Real WhatsApp account created and verified on a rooted Android Emulator, using a dedicated new SIM for OTP receipt on a separate non-rooted device
- [x] Real test message created and deleted via "Delete for me"
- [x] Root-based acquisition of WhatsApp's live runtime database and WAL file
- [x] Key finding: live runtime database is unencrypted; `.crypt14/15` encryption applies only to WhatsApp's separate backup file
- [x] Modern WhatsApp schema investigated; message content located in `message.text_data`
- [x] Key finding: "Delete for me" is implemented as an `UPDATE` (soft-delete), not a `DELETE` — confirmed the WAL-recovery technique applies equally to this case
- [x] Successful recovery of a real, user-deleted WhatsApp message using the existing, unmodified WAL parser
- [x] Automated pytest suite validating the recovery result for reproducibility
- [x] Located and pulled WhatsApp's offline `.crypt14` backup file and its decryption key from a rooted device
- [x] Successfully decrypted the backup using wa-crypt-tools (`wadecrypt`), confirmed via valid SQLite header and readable message content
- [x] Confirmed the same soft-delete tombstone pattern persists through the backup/decrypt pipeline, consistent with the live-database finding
- [x] Tested and characterized "Delete for everyone" as a distinct but equally recoverable deletion mechanism, with a bonus forensic signal (`message_revoked`) not present for "Delete for me"

---

## 10. Known Limitations / Next Steps

- **FTS index recovery surface not yet explored as its own path.** Lowercase variants found alongside recovered messages (Sections 5, 8.4) suggest WhatsApp's full-text search shadow tables (`message_ftsv2*`) hold an additional, separately recoverable copy of message content — confirmed present, but not yet investigated as an independent, deliberately-targeted recovery technique.
- **Recovered fragments are not yet reconstructed into structured chat entries.** Current output is a flat list of recovered strings (sender name, message text, key IDs found nearby in the same page) rather than a single structured record tying them together. Planned as part of Day 6 dashboard work — either via proximity-based grouping of nearby recovered strings, or full SQLite record/cell parsing for exact row reconstruction.
- **Crypt14 backup-internal carving not yet implemented.** As noted in Section 7.5, the decrypted backup file has no accompanying WAL/journal file, so recovering deleted content from within the backup itself (beyond the still-visible tombstone pattern) would require unallocated-space/freelist scanning — the same technique class FQLite uses — not yet built.
- **Single test account/conversation.** All results reflect a single controlled test account with a small number of test messages; broader validation across multiple conversations, media types, and group chats has not yet been performed.

---

## 11. What's Next

- Build structured chat-entry reconstruction (grouping or full record parsing) as part of the Day 6 dashboard, so recovered messages render as coherent entries rather than raw fragments.
- Investigate WhatsApp's FTS shadow tables as a dedicated, independent recovery surface.
- Attempt unallocated-space/freelist carving within a decrypted `.crypt14` backup file to extend recovery coverage to the backup-only scenario.
