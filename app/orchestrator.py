import json
import os
from datetime import datetime, timezone

from app.core.audit import AuditLog
from app.core.models import Event
from app.acquisition.standard import pull_call_log, pull_sms, pull_contacts, pull_media
from app.acquisition.parsers import (
    parse_call_log, parse_sms, parse_contacts, parse_media,
    recovered_strings_to_events,
)
from app.acquisition import whatsapp as wa
from app.recovery.wal_recovery import extract_wal_pages, extract_text_strings as wal_extract_strings, get_page_size
from app.recovery.journal_recovery import recover_from_journal
from app.recovery.chat_reconstruction import reconstruct_entries_from_pages, deduplicate_entries
from app.acquisition.parsers import grouped_entries_to_events

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASE_FOLDER_ROOT = os.path.join(PROJECT_ROOT, "case_folder")

def _recover_from_wal_and_journal(audit, all_events: list, db_path: str, source_label: str):
    """Runs WAL and/or rollback-journal recovery against a given base db_path,
    grouping recovered fragments into reconstructed chat entries rather than
    flat, ungrouped strings."""
    wal_path = db_path + "-wal"
    journal_path = db_path + "-journal"

    if os.path.exists(wal_path):
        page_size = get_page_size(db_path)
        pages = extract_wal_pages(wal_path, page_size)
        raw_entries = reconstruct_entries_from_pages(pages, wal_extract_strings)
        grouped = deduplicate_entries(raw_entries)
        all_events.extend(grouped_entries_to_events(grouped, f"{source_label}_wal_recovery", wal_path))
        audit.log("recover_wal", {
            "path": wal_path,
            "raw_page_hits": len(raw_entries),
            "grouped_entries": len(grouped),
        })

    if os.path.exists(journal_path):
        result = recover_from_journal(journal_path)
        # Journal recovery currently returns a flat string list (single-file, not paged
        # the same way WAL is) — wrap it as a single group for consistency.
        if result["recovered_strings"]:
            grouped = [{
                "key_ids": [s for s in result["recovered_strings"] if len(s) >= 16 and all(c in "0123456789ABCDEFabcdef" for c in s)],
                "content_candidates": [s for s in result["recovered_strings"] if not (len(s) >= 16 and all(c in "0123456789ABCDEFabcdef" for c in s))],
                "page_indices": [0],
            }]
            all_events.extend(grouped_entries_to_events(grouped, f"{source_label}_journal_recovery", journal_path))
        audit.log("recover_journal", {
            "path": journal_path,
            "header_status": result["header_status"],
            "recovered_count": len(result["recovered_strings"]),
        })

def run_triage(
    device_id: str,
    targets: list[str] = None,
    attempt_whatsapp: bool = False,
    whatsapp_mode: str = "both",  # "live", "backup", or "both"
) -> str:
    """Runs a full triage pass against whatever device is currently connected via ADB.

    Args:
        device_id: label for this device, used in the case folder name.
        targets: which standard artifact types to pull. Defaults to all.
        attempt_whatsapp: whether to also attempt WhatsApp recovery (requires root).
        whatsapp_mode: "live" (running app), "backup" (.crypt14 file), or "both".

    Returns:
        case_id: the identifier of the resulting case folder.
    """
    if targets is None:
        targets = ["calls", "sms", "contacts", "media"]

    case_id = f"CASE_{device_id}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"
    case_dir = os.path.join(CASE_FOLDER_ROOT, case_id)
    raw_dir = os.path.join(case_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)

    audit = AuditLog(os.path.join(case_dir, "audit_log.jsonl"))
    audit.log("case_opened", {"device_id": device_id, "case_id": case_id, "targets": targets, "attempt_whatsapp": attempt_whatsapp})

    all_events: list[Event] = []

    # --- Standard live acquisition ---
    if "calls" in targets:
        raw, h = pull_call_log(audit)
        all_events += parse_call_log(raw, h, "content://call_log/calls")

    if "sms" in targets:
        raw, h = pull_sms(audit)
        all_events += parse_sms(raw, h, "content://sms/")

    if "contacts" in targets:
        raw, h = pull_contacts(audit)
        all_events += parse_contacts(raw, h, "content://com.android.contacts/data/phones")

    if "media" in targets:
        raw, h = pull_media(audit)
        all_events += parse_media(raw, h, "content://media/external/images/media")

    # --- WhatsApp acquisition + recovery (opt-in, root-dependent, best-effort) ---
    if attempt_whatsapp:
        if whatsapp_mode in ("live", "both"):
            try:
                result = wa.pull_live_whatsapp_db(audit, raw_dir)
                if result["wal_path"]:
                    _recover_from_wal_and_journal(audit, all_events, result["db_path"], "whatsapp_live")
            except (FileNotFoundError, RuntimeError, Exception) as e:
                audit.log("whatsapp_live_recovery_failed", {"error": str(e)})

        if whatsapp_mode in ("backup", "both"):
            try:
                result = wa.pull_and_decrypt_backup(audit, raw_dir)
                # Note: decrypted backup has no accompanying WAL/journal file today —
                # recovery here currently only confirms decryption succeeded.
                # See Day 5 report Section 7.5 / 10 for the known limitation.
                audit.log("whatsapp_backup_decrypted_no_carve", {"path": result["decrypted_db_path"]})
            except (FileNotFoundError, RuntimeError, Exception) as e:
                audit.log("whatsapp_backup_recovery_failed", {"error": str(e)})

    # --- Write evidence file (must happen AFTER all recovery is added) ---
    evidence_path = os.path.join(case_dir, "evidence.json")
    with open(evidence_path, "w") as f:
        json.dump([e.model_dump(mode="json") for e in all_events], f, indent=2)

    audit.log("case_closed", {"total_events": len(all_events)})

    return case_id


if __name__ == "__main__":
    # Manual/CLI run for testing, mirrors the old main.py behavior
    result_case_id = run_triage(device_id="TEST_DEVICE_01", attempt_whatsapp=False)
    print(f"Done. Case created: {result_case_id}")