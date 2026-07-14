import json
import hashlib
import sys

def verify_chain(log_path: str) -> bool:
    with open(log_path) as f:
        lines = f.readlines()

    expected_prev = "0" * 64
    for i, line in enumerate(lines):
        entry = json.loads(line)
        stored_entry_hash = entry.pop("entry_hash")

        # Check the prev_hash matches what we expect from the chain
        if entry["prev_hash"] != expected_prev:
            print(f"❌ TAMPER DETECTED at line {i+1}: prev_hash mismatch")
            print(f"   Expected: {expected_prev}")
            print(f"   Found:    {entry['prev_hash']}")
            return False

        # Recompute the hash of this entry and compare
        recomputed = hashlib.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
        if recomputed != stored_entry_hash:
            print(f"❌ TAMPER DETECTED at line {i+1}: entry_hash mismatch (content was altered)")
            print(f"   Expected: {stored_entry_hash}")
            print(f"   Recomputed: {recomputed}")
            return False

        expected_prev = stored_entry_hash

    print(f"✅ Chain verified — all {len(lines)} entries intact, no tampering detected.")
    return True

if __name__ == "__main__":
    verify_chain(sys.argv[1])