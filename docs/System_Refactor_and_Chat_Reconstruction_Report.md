# Android Rapid Evidence Triage Tool — System Refactor & Chat Reconstruction Report

**Domain:** Digital Forensics
**Scope:** Codebase restructuring into a production-style package; conversion of manual acquisition steps into a callable, API-triggered pipeline; structured reconstruction and noise-filtering of recovered chat fragments.
**Date:** July 2026
**Status:** Complete. The tool is now a real, callable system triggered via a single API endpoint, rather than a collection of manually-run scripts.

---

## 1. Objective

Before beginning dashboard/UI work, the project was restructured from a flat folder of scripts (many written incrementally during Days 1–5) into a clean, importable Python package with one real orchestration entry point. This was done deliberately *before* UI work, on the reasoning that a frontend needs a stable, callable backend to talk to — building UI against ad hoc scripts would have required redoing this work later anyway, at a worse time.

A second, related piece of work — reconstructing recovered WAL fragments into readable, structured chat entries rather than a flat list of strings — is documented in Sections 5–7.

---

## 2. Codebase Restructuring

### 2.1 Problem with the Prior Structure
The Day 1–5 codebase, while functionally correct and fully tested, had accumulated as a flat folder of scripts: acquisition, recovery, API, tests, and one-off investigation scripts (`check_whatsapp_tables.py`, `check_revoke.py`, etc.) all sitting alongside each other with no separation of concerns. Critically, `main.py` — the script tying everything together — used **hardcoded values** (a fixed `device_id`, a fixed `RECOVERY_DB_PATH` pointing at one specific evidence file) and was not callable as a function. This meant the "product" could only ever process one predetermined case, not "whichever device is connected right now" — a hard blocker for any real frontend.

### 2.2 New Structure
```
android_forensic_triage_tool/
├── app/
│   ├── core/            # models.py, audit.py, verify_audit.py
│   ├── acquisition/     # standard.py, parsers.py, whatsapp.py
│   ├── recovery/        # wal_recovery.py, journal_recovery.py, chat_reconstruction.py
│   ├── orchestrator.py  # single callable entry point
│   └── api.py           # FastAPI backend
├── tests/                # all pytest suites + fixtures/
├── scratch/              # one-off investigation scripts, kept for reference
├── evidence/             # categorized: sqlite_test_fixtures/, real_sms_recovery/, real_whatsapp_recovery/
├── case_folder/          # acquisition run outputs (unchanged)
├── docs/                 # day-wise reports
└── tools/                # external binaries (e.g. FQLite), not committed
```

Each source file was moved into its appropriate module and had its imports corrected to reflect the new package paths (e.g. `from models import Event` → `from app.core.models import Event`). Empty `__init__.py` files were added to `app/` and its subpackages to make them proper importable Python packages.

### 2.3 Verification the Restructure Didn't Break Anything
The full pytest suite (9 tests across WAL recovery, rollback-journal recovery, and real WhatsApp recovery) was re-run against the new structure after fixing import paths and evidence file locations:
```
9 passed in 0.49s
```
This confirmed the restructure was purely organizational — no functional regressions were introduced.

---

## 3. From Scripts to a Callable Orchestrator

### 3.1 `orchestrator.py`
The old `main.py` was rewritten as `run_triage(...)`, a single parameterized function:
```python
def run_triage(
    device_id: str,
    targets: list[str] = None,
    attempt_whatsapp: bool = False,
    whatsapp_mode: str = "both",
) -> str:
    ...
    return case_id
```
This replaced hardcoded values with real parameters, and — critically — made the entire acquisition pipeline **callable from other code**, not just runnable as a top-level script.

### 3.2 WhatsApp Acquisition Became Real Code
Days 5's WhatsApp recovery (live database pull, backup discovery, key extraction, decryption) had only ever existed as a sequence of manual ADB and `wadecrypt` commands typed during investigation. These were converted into two reusable, importable functions in `app/acquisition/whatsapp.py`:
- `pull_live_whatsapp_db(audit, output_dir)` — locates and pulls the live, unencrypted runtime database + WAL file
- `pull_and_decrypt_backup(audit, output_dir)` — performs a full-filesystem search for the `.crypt14` backup, pulls it alongside the decryption key, and runs `wadecrypt`

Both functions are wrapped in `try/except` inside the orchestrator, so a failure (no root, WhatsApp not installed, no backup present) is logged to the audit trail as a named failure event rather than crashing the entire triage run — a partial result (e.g., standard acquisition succeeded, WhatsApp recovery failed) is still useful to a field officer and should not be discarded.

### 3.3 New API Endpoint: `POST /acquire`
```python
class AcquireRequest(BaseModel):
    device_id: str
    targets: list[str] = ["calls", "sms", "contacts", "media"]
    attempt_whatsapp: bool = False
    whatsapp_mode: str = "both"

@app.post("/acquire")
def start_acquisition(request: AcquireRequest):
    case_id = run_triage(...)
    return {"status": "success", "case_id": case_id}
```
This is the endpoint a future "Start Triage" button in the dashboard will call. It was tested directly via FastAPI's interactive `/docs` interface against a real, connected, rooted emulator with an active WhatsApp account, and confirmed to work end-to-end — including the full WhatsApp live-recovery and backup-decrypt flow, previously only ever run manually.

**First full end-to-end automated run result:**
```json
{ "status": "success", "case_id": "CASE_TEST_DEVICE_01_20260714T075913" }
```
Audit log confirmed a complete, correctly hash-chained 17-entry sequence covering standard acquisition, WhatsApp live DB/WAL pull, WAL recovery (597 raw strings at this stage — see Section 5), backup discovery/pull/decryption, and case closure. Total: 604 events, one API call, zero manual commands.

---

## 4. Debugging Notes (Process Learnings)

Two recurring issues surfaced repeatedly during this phase and are worth recording as process notes rather than one-off bugs:

1. **Unsaved file edits silently reappearing as "no effect."** On at least three occasions during this phase, a code change was described as applied but had not actually been saved to disk, leading to confusion about why behavior wasn't changing. The fix each time was the same: directly inspect the file's actual on-disk content (`type <file>` or `findstr`) immediately after any edit, before re-running, rather than assuming an edit succeeded.
2. **Stale bytecode cache.** One instance of unexpected old behavior was traced to a `__pycache__/*.pyc` file with a timestamp older than the corresponding source edit. Deleting all `__pycache__` directories and fully restarting the server (not relying solely on `--reload`) resolved it.

Both are now standard checks when debugging "my change had no effect" in this project.

---

## 5. Chat Fragment Reconstruction

### 5.1 Motivation
The first full automated WhatsApp recovery run (Section 3.3) recovered **597 individual strings** from the live WAL file — a flat, ungrouped list. This is not usable output for a field officer: no indication of which fragments belonged together, no separation of genuine message content from surrounding noise, and far too large a volume to review manually. This was identified as the most urgent remaining functional gap before UI work could proceed (a dashboard cannot render 597 disconnected fragments meaningfully).

### 5.2 Approach: Page-Based Grouping
SQLite/WAL pages store their contents physically adjacent to one another — strings recovered from the same page are more likely to have originated from the same original database row than strings from different pages. `app/recovery/chat_reconstruction.py` groups recovered strings by page index as a pragmatic proxy for "these likely belong together," rather than performing full SQLite record/cell-header parsing (explicitly out of scope, consistent with the project's Day 0 scoping decisions).

**Result of grouping alone:** 597 raw strings → 44 page-level hits → **15 deduplicated grouped entries** (duplicate page content across multiple WAL frames, e.g. from repeated checkpointing, was merged).

### 5.3 Problem: Grouping Alone Surfaced System Noise
Inspecting the 15 grouped entries revealed most were not genuine message content:
- **SQL operation-log strings** (e.g., `INSERTreceipt_device`, `DELETEmessage`, `UPDATEfrequent`) — internal database operation traces, not user content
- **Internal WhatsApp schema/table names** (e.g., `receipt_user`, `frequent`, `deleted_chat_job`) — sourced directly from the 170+ table schema dump in the Day 5 report
- **A leaked local filesystem path** — the developer machine's own `adb.exe` path, which had ended up in memory/WAL proximity to genuine recovered content

Only 1 of the 15 entries was unambiguously genuine, readable recovered message content.

### 5.4 Classification and Filtering
A classification function was added to distinguish string types before grouping:
```python
def classify_string(s: str) -> str:
    if HEX_ID_PATTERN.match(stripped):
        return "key_id"
    if SQL_OPERATION_PATTERN.match(stripped):
        return "system_noise"
    if FILESYSTEM_PATTERN.search(stripped):
        return "system_noise"
    if stripped.lower() in KNOWN_SYSTEM_TABLE_NAMES:
        return "system_noise"
    if looks_like_fts_fragment(stripped):
        return "fts_fragment"
    return "content"
```
`system_noise` strings are dropped entirely. This reduced grouped output from 15 entries to 6, with SQL-operation and known-table-name noise eliminated.

### 5.5 A Genuine Forensic Distinction: FTS Index Fragments
Several remaining strings (`"everyone"`, `"whatsapp"`, `"message noted0 g"`) were identified as fragments of WhatsApp's **full-text search index** (`message_ftsv2` and related shadow tables — first observed in Day 5, Section 5) rather than the original message content itself. These are genuine, real artifacts of a deleted message's existence, but are lowercase, tokenized, and stripped of original formatting — structurally and evidentially different from a fully recovered message.

**Decision:** rather than discarding these as noise (simpler) or leaving them mixed in with genuine content (misleading), they are preserved but explicitly tagged separately via a new `carve_status` value, `"fts_index_only"`, distinct from `"carved_grouped"` (genuine recovered content). This was a deliberate choice to avoid regretting the omission of a real, if lower-confidence, category of evidence — even though it added implementation time. The rationale: in a scenario where a message's primary content is fully unrecoverable but its search-index fragment survives, that fragment could be the only remaining clue that a specific word or name was ever typed — real evidentiary value the tool should not silently discard.

**Heuristic used** (structural, not exhaustive):
```python
def looks_like_fts_fragment(s: str) -> bool:
    if len(stripped) > 25: return False
    if stripped != stripped.lower(): return False
    if has_natural_punctuation or has_multiple_real_words: return False
    return True
```

### 5.6 Final Result
Re-running the same live WhatsApp acquisition after these changes produced:
- **2 entries** with `carve_status: "carved_grouped"` — genuine recovered content, including both test markers (`SECRET_DELETE_FOR_EVERYONE_TEST_ABC123`, `Message noted`), correctly cross-referenced with 6–7 related key IDs each
- **3 entries** with `carve_status: "fts_index_only"` — search-index fragments, clearly separated and lower-confidence-labeled
- **1 remaining false positive**: the tokenized/escaped ADB filesystem path was long enough (after WAL tokenization added spacing) to evade the length-based FTS-fragment heuristic, and was misclassified as genuine `content_candidates`

---

## 6. Known Limitation

Filtering and classification in Section 5 is heuristic-based, not exhaustive. A small number of non-message artifacts (specifically, filesystem paths that have been broken into space-separated tokens, likely by the FTS tokenizer, before being written to a WAL page) can still evade both the filesystem-path regex and the FTS-fragment length heuristic, and surface as false-positive `content_candidates`. This is documented as a known, minor limitation rather than a claim of perfect classification. Further refinement was deliberately deprioritized in favor of remaining project work (UI, final documentation), as the practical impact — one occasional false positive per run, easily visually distinguished from genuine message content by a reviewing analyst — was judged low relative to the time cost of further heuristic tuning.

---

## 7. Deliverables Completed

- [x] Full codebase restructured into a clean, importable Python package (`app/core`, `app/acquisition`, `app/recovery`)
- [x] All imports and evidence-file paths corrected and verified via full pytest suite (9/9 passing) post-restructure
- [x] `orchestrator.py` — a single, parameterized, callable pipeline entry point, replacing hardcoded script-based `main.py`
- [x] WhatsApp acquisition (live DB + backup decrypt) converted from manual commands into reusable, error-handled, audit-logged functions
- [x] `POST /acquire` — new API endpoint enabling a future dashboard to trigger real acquisition runs on demand
- [x] Confirmed full pipeline (standard + WhatsApp live + WhatsApp backup) working end-to-end via a single real API call against a live rooted emulator
- [x] Page-based grouping of recovered WAL fragments (597 → 15 grouped entries)
- [x] Noise filtering: SQL operation-log strings and known internal schema/table names removed (15 → 6 entries)
- [x] FTS index-fragment detection and separate labeling (`fts_index_only` vs `carved_grouped`), preserving lower-confidence evidence rather than discarding it
- [x] `Event` model (`carve_status` field) widened to support the new classification states

---

## 8. What's Next

- Refine the FTS-fragment heuristic to catch tokenized filesystem-path artifacts, if time allows (low priority — see Section 6).
- Delete `orchestrator_OLD_reference.py` and remaining superseded duplicate evidence files.
- Write project `README.md`.
- Proceed to dashboard UI, now that the backend provides a stable, callable, well-structured API surface to build against.
