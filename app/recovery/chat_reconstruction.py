import re

HEX_ID_PATTERN = re.compile(r"^[0-9A-Fa-f]{16,40}$")
SQL_OPERATION_PATTERN = re.compile(r"^(INSERT|UPDATE|DELETE|SELECT)[A-Za-z_]+$", re.IGNORECASE)
FILESYSTEM_PATTERN = re.compile(r"[A-Za-z]:\\|/data/|/system/|\.exe$|\.dll$|\.so$")

# Known WhatsApp internal table/schema names — not user content.
# Sourced from the full schema dump (Day 5, Section 4.1) rather than guessed.
KNOWN_SYSTEM_TABLE_NAMES = {
    "receipt_user", "receipt_device", "receipt_coex", "receipt_orphaned",
    "frequent", "frequent_forward_chat", "deleted_chat_job", "user_device",
    "user_device_info", "reporting_info", "reporting_info_content",
    "backup_changes", "chat", "chat_ephemeral", "message", "lid_chat_state",
    "aea_chat_state", "jid", "jid_map", "jid_user_metadata",
}


def classify_string(s: str) -> str:
    """Classifies a recovered string as a key/hash ID, system noise,
    an FTS index fragment, or actual content."""
    stripped = s.strip()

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


def reconstruct_entries_from_pages(pages: list[bytes], extract_text_strings_fn) -> list[dict]:
    entries = []
    for page_index, page in enumerate(pages):
        strings_found = extract_text_strings_fn(page)
        if not strings_found:
            continue

        key_ids = []
        content_candidates = []
        fts_fragments = []
        for s in strings_found:
            classification = classify_string(s)
            if classification == "key_id":
                key_ids.append(s)
            elif classification == "content":
                content_candidates.append(s)
            elif classification == "fts_fragment":
                fts_fragments.append(s)
            # "system_noise" is dropped entirely

        if not content_candidates and not fts_fragments:
            continue  # page had only IDs/noise, nothing worth keeping

        entries.append({
            "page_index": page_index,
            "key_ids": key_ids,
            "content_candidates": content_candidates,
            "fts_fragments": fts_fragments,
        })

    return entries


def deduplicate_entries(entries: list[dict]) -> list[dict]:
    seen = {}
    for entry in entries:
        key = (tuple(sorted(entry["content_candidates"])), tuple(sorted(entry["fts_fragments"])))
        if key not in seen:
            seen[key] = {
                "key_ids": set(entry["key_ids"]),
                "content_candidates": entry["content_candidates"],
                "fts_fragments": entry["fts_fragments"],
                "page_indices": [entry["page_index"]],
            }
        else:
            seen[key]["key_ids"].update(entry["key_ids"])
            seen[key]["page_indices"].append(entry["page_index"])

    return [
        {
            "key_ids": sorted(v["key_ids"]),
            "content_candidates": v["content_candidates"],
            "fts_fragments": v["fts_fragments"],
            "page_indices": v["page_indices"],
        }
        for v in seen.values()
    ]

def looks_like_fts_fragment(s: str) -> bool:
    """Heuristic: FTS (full-text search) index tokens tend to be short,
    lowercase, single words/fragments without natural sentence punctuation —
    structurally different from genuine message content."""
    stripped = s.strip()

    if len(stripped) > 25:
        return False  # real messages are often longer than isolated index tokens

    if stripped != stripped.lower():
        return False  # real messages usually have some mixed case (names, sentence starts)

    # Real sentences usually have a space or punctuation; isolated FTS tokens often don't,
    # or have unusual spacing artifacts like "message noted0 g"
    has_natural_punctuation = any(c in stripped for c in ".,!?;:")
    has_multiple_real_words = len(stripped.split()) >= 3 and not re.search(r"\d\s*g$", stripped)

    if has_natural_punctuation or has_multiple_real_words:
        return False

    return True