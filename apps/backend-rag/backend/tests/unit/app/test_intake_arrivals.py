"""An idle feed cannot be kept green by requeues, empty blobs or a running poller."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from backend.app import intake_arrivals as arrivals

NOW = datetime(2027, 1, 10, tzinfo=UTC)


def test_new_files_only():
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
            CREATE TABLE document_instances
              (id, blob_hash, byte_size, created_at, first_source);
            CREATE TABLE intake_queue (instance_id, source, blob_hash, created_at);
            INSERT INTO document_instances VALUES
              (1, 'a', 1, 10, 'drive'), (2, 'b', 0, 40, 'drive'),
              (3, 'a', 1, 60, 'drive'), (4, 'c', 1, 70, 'drive'),
              (5, 'd', 1, 80, 'whatsapp'), (6, 'e', 1, 85, 'whatsapp');
            INSERT INTO intake_queue VALUES
              (1, 'drive', 'a', 10), (1, 'drive', 'a', 30),
              (2, 'drive', 'b', 40), (3, 'drive', 'a', 60),
              (5, 'whatsapp', 'd', 80), (6, 'drive', 'e', 85);
        """)
        assert dict(db.execute(arrivals.ARRIVALS_SQL, (0,))) == {"drive": 10, "whatsapp": 80}


def test_quiet_drive_despite_a_successful_copy(tmp_path):
    (tmp_path / "dropbox_intake.last_ok").write_text(str(int(NOW.timestamp())))
    book = tmp_path / "intake_book_mirror.json"
    book.write_text(json.dumps({"at": NOW.isoformat(), "applied": True, "counts": {}}))
    files = {"drive": NOW - timedelta(hours=25), "whatsapp": NOW - timedelta(hours=40)}
    assert arrivals.status(files, NOW, tmp_path) == {
        "drive": "stale",
        "whatsapp": "fresh",
        "dropbox": "fresh",
        "book": "fresh",
    }
    later = arrivals.status(files, NOW + timedelta(hours=1, seconds=1), tmp_path)
    assert later["book"] == later["whatsapp"] == "stale"
    assert later["dropbox"] == "fresh"
    assert arrivals.status(files, NOW + timedelta(hours=31), tmp_path)["dropbox"] == "stale"


@pytest.mark.parametrize(
    "data",
    [
        "broken",
        "[]",
        "{}",
        '{"applied":true,"at":"2027-01-10"}',
        '{"applied":true,"at":"2027-01-11T00:00:00Z"}',
        '{"applied":false,"at":"2027-01-10T00:00:00Z"}',
    ],
)
def test_no_false_success(tmp_path, data):
    (tmp_path / "intake_book_mirror.json").write_text(data)
    (tmp_path / "dropbox_intake.last_ok").write_text("NaN")
    result = arrivals.status({"drive": NOW + timedelta(hours=2)}, NOW, tmp_path)
    assert result["drive"] == result["book"] == result["dropbox"] == "unknown"
    assert result["whatsapp"] == "stale"
