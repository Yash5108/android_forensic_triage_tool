import subprocess, hashlib, json

ADB_PATH = r"C:\Users\Ketan Jain\AppData\Local\Android\Sdk\platform-tools\adb.exe"

def run_adb(args: list[str]) -> str:
    result = subprocess.run([ADB_PATH] + args, capture_output=True, text=True, timeout=30)
    return result.stdout

def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def pull_call_log(audit):
    raw = run_adb(["shell", "content", "query", "--uri", "content://call_log/calls"])
    audit.log("acquire_call_log", {"command": "content query call_log/calls"})
    h = hash_bytes(raw.encode())
    audit.log("hash_artifact", {"artifact": "call_log", "sha256": h})
    return raw, h

def pull_sms(audit):
    raw = run_adb(["shell", "content", "query", "--uri", "content://sms/"])
    audit.log("acquire_sms", {"command": "content query sms/"})
    h = hash_bytes(raw.encode())
    audit.log("hash_artifact", {"artifact": "sms", "sha256": h})
    return raw, h

def pull_contacts(audit):
    raw = run_adb(["shell", "content", "query", "--uri",
                   "content://com.android.contacts/data/phones"])
    audit.log("acquire_contacts", {"command": "content query contacts/data/phones"})
    h = hash_bytes(raw.encode())
    audit.log("hash_artifact", {"artifact": "contacts", "sha256": h})
    return raw, h

def pull_media(audit):
    raw = run_adb(["shell", "content", "query", "--uri", "content://media/external/images/media"])
    audit.log("acquire_media", {"command": "content query media/external/images/media"})
    h = hash_bytes(raw.encode())
    audit.log("hash_artifact", {"artifact": "media", "sha256": h})
    return raw, h