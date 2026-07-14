import os
import sys
import subprocess
import pytest
from app.recovery.wal_recovery import get_page_size, extract_wal_pages, extract_text_strings

TEST_DB = "evidence/sqlite_test_fixtures/pytest_chat_test.db"
DELETED_MARKER = "SECRET_DELETED_MESSAGE_PAYMENT_DETAILS_XYZ123"


def setup_test_db():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # tests/ -> project root
    helper_script = os.path.join(project_root, "tests", "fixtures", "_wal_test_setup_helper.py")
    result = subprocess.run(
        [sys.executable, helper_script],
        cwd=project_root,
        capture_output=True,
        text=True,
    )
    print("Helper stdout:", result.stdout)
    print("Helper stderr:", result.stderr)


@pytest.fixture(scope="module")
def wal_pages():
    setup_test_db()
    page_size = get_page_size(TEST_DB)
    wal_path = TEST_DB + "-wal"
    assert os.path.exists(wal_path), "WAL file was not created — checkpoint may have occurred prematurely."
    return extract_wal_pages(wal_path, page_size)


def test_wal_file_exists(wal_pages):
    assert len(wal_pages) > 0, "No pages extracted from WAL file."


def test_deleted_message_recovered(wal_pages):
    """Core test: the deleted message's exact content must be recoverable
    from at least one WAL page image."""
    all_recovered_strings = []
    for page in wal_pages:
        all_recovered_strings.extend(extract_text_strings(page))

    combined = " ".join(all_recovered_strings)
    assert DELETED_MARKER in combined, (
        f"Deleted message marker not found in recovered WAL content. "
        f"Recovered strings: {all_recovered_strings}"
    )


def test_non_deleted_messages_also_present(wal_pages):
    """Sanity check: non-deleted messages should also appear,
    confirming the parser reads real content, not garbage."""
    all_recovered_strings = []
    for page in wal_pages:
        all_recovered_strings.extend(extract_text_strings(page))

    combined = " ".join(all_recovered_strings)
    assert "Got it, see you then" in combined
    assert "5pm works for me" in combined