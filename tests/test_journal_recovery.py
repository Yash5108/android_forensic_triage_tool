import os
import sys
import subprocess
import pytest
from app.recovery.journal_recovery import recover_from_journal

TEST_DB = "evidence/sqlite_test_fixtures/pytest_journal_test.db"
DELETED_MARKER = "SECRET_DELETED_ROLLBACK_JOURNAL_MSG_XYZ789"


def setup_test_db():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # tests/ -> project root
    helper_script = os.path.join(project_root, "tests", "fixtures", "_journal_test_setup_helper.py")
    result = subprocess.run(
        [sys.executable, helper_script],
        cwd=project_root,
        capture_output=True,
        text=True,
    )
    print("Helper stdout:", result.stdout)
    print("Helper stderr:", result.stderr)


@pytest.fixture(scope="module")
def journal_result():
    setup_test_db()
    journal_path = TEST_DB + "-journal"
    assert os.path.exists(journal_path), "Journal file was not created — transaction may have committed/rolled back cleanly."
    return recover_from_journal(journal_path)


def test_journal_file_produces_strings(journal_result):
    assert len(journal_result["recovered_strings"]) > 0


def test_deleted_message_recovered(journal_result):
    combined = " ".join(journal_result["recovered_strings"])
    assert DELETED_MARKER in combined, (
        f"Deleted message marker not found. Recovered: {journal_result['recovered_strings']}"
    )


def test_non_deleted_messages_also_present(journal_result):
    combined = " ".join(journal_result["recovered_strings"])
    assert "Got it, see you then" in combined
    assert "5pm works for me" in combined