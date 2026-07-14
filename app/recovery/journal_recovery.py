JOURNAL_HEADER_MAGIC = b"\xd9\xd5\x05\xf9\x20\xa1\x63\xd7"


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


def recover_from_journal(journal_path: str) -> dict:
    with open(journal_path, "rb") as f:
        raw = f.read()

    header_valid = raw[:8] == JOURNAL_HEADER_MAGIC
    header_status = "valid" if header_valid else "zeroed_or_invalid"

    # Whether or not the header is valid, page data may still be present —
    # scan the entire file for recoverable text content.
    strings_found = extract_text_strings(raw)

    return {
        "header_status": header_status,
        "recovered_strings": strings_found,
    }


if __name__ == "__main__":
    result = recover_from_journal("../evidence/sqlite_test_fixtures/journal_test.db-journal")
    print(f"Journal header status: {result['header_status']}")
    print(f"Recovered {len(result['recovered_strings'])} string(s):\n")
    for s in result["recovered_strings"]:
        print(f"  {s}")