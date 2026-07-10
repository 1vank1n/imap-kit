"""Тесты операций size и audit."""

from __future__ import annotations

from pathlib import Path

from imap_kit.operations import audit, measure_size
from tests.fakes import FakeBackend, FakeFolder, message


def test_measure_size() -> None:
    backend = FakeBackend(
        [
            FakeFolder(
                name="INBOX",
                messages=[message("1", size=100), message("2", size=200)],
                next_uid=3,
            ),
            FakeFolder(name="Archive", messages=[message("3", size=1000)], next_uid=4),
        ]
    )
    report = measure_size(backend)
    assert report.total_messages == 3
    assert report.total_bytes == 1300
    inbox = next(f for f in report.folders if f.folder == "INBOX")
    assert inbox.size_bytes == 300


def test_audit_writes_reports(tmp_path: Path) -> None:
    messages = [
        message(
            "1",
            size=500,
            headers={
                "From": "news@list.com",
                "Subject": "Newsletter выпуск",
                "Date": "Tue, 01 Jan 2019 00:00:00 +0000",
                "List-ID": "<news.list.com>",
            },
        ),
        message(
            "2",
            size=100,
            headers={
                "From": "friend@x.com",
                "Subject": "Привет",
                "Date": "Wed, 02 Jan 2019 00:00:00 +0000",
            },
        ),
    ]
    backend = FakeBackend([FakeFolder(name="Archive", messages=messages, next_uid=3)])
    report = audit(backend, "Archive", tmp_path)

    assert report.message_count == 2
    assert report.total_size == 600
    for name in ("senders.csv", "domains.csv", "lists.csv", "subjects.csv", "bulk_candidates.csv"):
        assert (tmp_path / name).exists()
    assert any(bulk.sender == "news@list.com" for bulk in report.top_bulk)
