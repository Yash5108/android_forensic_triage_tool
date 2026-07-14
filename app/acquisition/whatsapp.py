import subprocess
import os

ADB_PATH = r"C:\Users\Ketan Jain\AppData\Local\Android\Sdk\platform-tools\adb.exe"
WADECRYPT_PATH = r"C:\Users\Ketan Jain\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\LocalCache\local-packages\Python312\Scripts\wadecrypt.exe"

WHATSAPP_LIVE_DB = "/data/data/com.whatsapp/databases/msgstore.db"
WHATSAPP_LIVE_WAL = "/data/data/com.whatsapp/databases/msgstore.db-wal"


def run_adb(args: list[str], timeout=30) -> str:
    result = subprocess.run([ADB_PATH] + args, capture_output=True, text=True, timeout=timeout)
    return result.stdout


def pull_live_whatsapp_db(audit, output_dir: str) -> dict:
    """Pulls WhatsApp's live, unencrypted runtime database + WAL file.
    Requires root. Returns paths to the pulled files, or raises if unavailable."""
    check = run_adb(["shell", "find", "/data/data/com.whatsapp", "-iname", "msgstore.db"])
    if "msgstore.db" not in check:
        audit.log("whatsapp_live_pull_failed", {"reason": "WhatsApp data directory not accessible (root required, or app not installed)"})
        raise FileNotFoundError("WhatsApp live database not accessible")

    db_out = os.path.join(output_dir, "whatsapp_msgstore.db")
    wal_out = os.path.join(output_dir, "whatsapp_msgstore.db-wal")

    run_adb(["pull", WHATSAPP_LIVE_DB, db_out])
    audit.log("whatsapp_pull_live_db", {"source": WHATSAPP_LIVE_DB, "dest": db_out})

    run_adb(["pull", WHATSAPP_LIVE_WAL, wal_out])
    wal_pulled = os.path.exists(wal_out)
    audit.log("whatsapp_pull_live_wal", {"source": WHATSAPP_LIVE_WAL, "dest": wal_out, "found": wal_pulled})

    return {"db_path": db_out, "wal_path": wal_out if wal_pulled else None}


def pull_and_decrypt_backup(audit, output_dir: str) -> dict:
    """Locates and pulls WhatsApp's offline .crypt14 backup + key, decrypts it.
    Requires root. Returns path to the decrypted database, or raises if unavailable."""
    find_result = run_adb(["shell", "find", "/", "-iname", "msgstore.db.crypt*"], timeout=60)
    crypt_paths = [line.strip() for line in find_result.splitlines() if "msgstore.db.crypt" in line]
    if not crypt_paths:
        audit.log("whatsapp_backup_not_found", {})
        raise FileNotFoundError("No WhatsApp .crypt14/15 backup found on device")

    device_crypt_path = crypt_paths[0]
    crypt_out = os.path.join(output_dir, "msgstore.db.crypt14")
    key_out = os.path.join(output_dir, "whatsapp_key")
    decrypted_out = os.path.join(output_dir, "whatsapp_decrypted.db")

    run_adb(["pull", device_crypt_path, crypt_out])
    audit.log("whatsapp_pull_backup", {"source": device_crypt_path, "dest": crypt_out})

    run_adb(["pull", "/data/data/com.whatsapp/files/key", key_out])
    audit.log("whatsapp_pull_key", {"dest": key_out})

    result = subprocess.run(
        [WADECRYPT_PATH, key_out, crypt_out, decrypted_out],
        capture_output=True, text=True,
    )
    success = os.path.exists(decrypted_out)
    audit.log("whatsapp_decrypt_backup", {
        "dest": decrypted_out,
        "success": success,
        "stderr": result.stderr[:500] if result.stderr else None,
    })

    if not success:
        raise RuntimeError("wadecrypt failed to produce a decrypted database")

    return {"decrypted_db_path": decrypted_out}