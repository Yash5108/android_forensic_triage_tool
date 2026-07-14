import hashlib, json, os
from datetime import datetime, timezone

class AuditLog:
    def __init__(self, path):
        self.path = path
        self.last_hash = "0" * 64  # genesis hash
        if os.path.exists(path):
            with open(path) as f:
                lines = f.readlines()
                if lines:
                    self.last_hash = json.loads(lines[-1])["entry_hash"]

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