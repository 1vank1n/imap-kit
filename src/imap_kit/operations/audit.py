"""Операция audit: read-only CSV-отчёты по папке (ничего не удаляет)."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from imap_kit.backends.base import MailboxBackend
from imap_kit.mailtext import (
    bulk_reasons,
    normalize_subject,
    parse_header_datetime,
    sender_from_header,
)
from imap_kit.models import SearchQuery
from imap_kit.progress import Progress, ProgressHook, null_progress
from imap_kit.utils import human_size

_HEADERS = (
    "From",
    "Subject",
    "Date",
    "List-ID",
    "List-Unsubscribe",
    "Precedence",
    "Auto-Submitted",
)


@dataclass
class _Bucket:
    count: int = 0
    size: int = 0
    first_date: datetime | None = None
    last_date: datetime | None = None
    name: str = ""
    domain: str = ""
    reasons: set[str] = field(default_factory=set)

    def add(self, size: int, when: datetime | None) -> None:
        self.count += 1
        self.size += size
        if when is not None:
            if self.first_date is None or when < self.first_date:
                self.first_date = when
            if self.last_date is None or when > self.last_date:
                self.last_date = when


@dataclass(frozen=True)
class BulkSender:
    sender: str
    name: str
    domain: str
    reasons: str
    count: int
    size_bytes: int

    @property
    def size_human(self) -> str:
        return human_size(self.size_bytes)


@dataclass(frozen=True)
class AuditReport:
    folder: str
    message_count: int
    total_size: int
    out_dir: str
    top_bulk: list[BulkSender]

    @property
    def total_human(self) -> str:
        return human_size(self.total_size)


def _date_str(value: datetime | None) -> str:
    return value.date().isoformat() if value else ""


def _by_size(buckets: dict[str, _Bucket]) -> list[tuple[str, _Bucket]]:
    return sorted(buckets.items(), key=lambda kv: kv[1].size, reverse=True)


def _bucket_row(key: str, bucket: _Bucket) -> dict[str, object]:
    return {
        "key": key,
        "count": bucket.count,
        "size_bytes": bucket.size,
        "size_human": human_size(bucket.size),
        "first_date": _date_str(bucket.first_date),
        "last_date": _date_str(bucket.last_date),
    }


def _write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def audit(
    backend: MailboxBackend,
    folder: str,
    out_dir: Path,
    *,
    top: int = 30,
    on_progress: ProgressHook = null_progress,
) -> AuditReport:
    """Собрать CSV-отчёты (senders/domains/lists/subjects/bulk_candidates) по папке."""
    session = backend.open(folder, readonly=True)
    uids = session.search(SearchQuery())

    senders: dict[str, _Bucket] = defaultdict(_Bucket)
    domains: dict[str, _Bucket] = defaultdict(_Bucket)
    lists: dict[str, _Bucket] = defaultdict(_Bucket)
    subjects: dict[str, _Bucket] = defaultdict(_Bucket)
    bulk: dict[str, _Bucket] = {}
    total_size = 0

    for scanned, meta in enumerate(
        session.fetch_meta(uids, headers=_HEADERS, want_size=True), start=1
    ):
        headers = meta.headers
        name, sender, domain = sender_from_header(headers.get("From"))
        sender_key = sender or "(unknown)"
        domain_key = domain or "(unknown)"
        subject = str(headers.get("Subject") or "").strip()
        subject_key = normalize_subject(subject) or "(empty)"
        list_id = str(headers.get("List-ID") or "").strip()
        when = parse_header_datetime(headers.get("Date"))
        reasons = bulk_reasons(headers, sender_key, subject)

        total_size += meta.size
        senders[sender_key].add(meta.size, when)
        senders[sender_key].name = name
        senders[sender_key].domain = domain
        domains[domain_key].add(meta.size, when)
        subjects[subject_key].add(meta.size, when)
        if list_id:
            lists[list_id].add(meta.size, when)
        if reasons:
            entry = bulk.setdefault(sender_key, _Bucket(name=name, domain=domain))
            entry.add(meta.size, when)
            entry.reasons.update(reasons)

        if scanned % 1000 == 0:
            on_progress(Progress(kind="message", folder=folder, current=scanned, total=len(uids)))

    session.close()
    out_dir.mkdir(parents=True, exist_ok=True)
    top_bulk = _write_reports(out_dir, senders, domains, lists, subjects, bulk)

    return AuditReport(
        folder=folder,
        message_count=len(uids),
        total_size=total_size,
        out_dir=str(out_dir),
        top_bulk=top_bulk[:top],
    )


def _write_reports(
    out_dir: Path,
    senders: dict[str, _Bucket],
    domains: dict[str, _Bucket],
    lists: dict[str, _Bucket],
    subjects: dict[str, _Bucket],
    bulk: dict[str, _Bucket],
) -> list[BulkSender]:
    sender_rows: list[dict[str, object]] = []
    for key, bucket in _by_size(senders):
        row = _bucket_row(key, bucket)
        row.update({"name": bucket.name, "domain": bucket.domain})
        sender_rows.append(row)

    domain_rows = [_bucket_row(k, b) for k, b in _by_size(domains)]
    list_rows = [_bucket_row(k, b) for k, b in _by_size(lists)]
    subject_rows = [_bucket_row(k, b) for k, b in _by_size(subjects) if b.count > 1]

    bulk_rows: list[dict[str, object]] = []
    bulk_senders: list[BulkSender] = []
    ordered_bulk = sorted(bulk.items(), key=lambda kv: (kv[1].size, kv[1].count), reverse=True)
    for key, bucket in ordered_bulk:
        reasons = "; ".join(sorted(bucket.reasons))
        row = _bucket_row(key, bucket)
        row.update({"name": bucket.name, "domain": bucket.domain, "reasons": reasons})
        bulk_rows.append(row)
        bulk_senders.append(
            BulkSender(
                sender=key,
                name=bucket.name,
                domain=bucket.domain,
                reasons=reasons,
                count=bucket.count,
                size_bytes=bucket.size,
            )
        )

    base = ["key", "count", "size_bytes", "size_human", "first_date", "last_date"]
    _write_csv(out_dir / "senders.csv", sender_rows, ["key", "name", "domain", *base[1:]])
    _write_csv(out_dir / "domains.csv", domain_rows, base)
    _write_csv(out_dir / "lists.csv", list_rows, base)
    _write_csv(out_dir / "subjects.csv", subject_rows, base)
    _write_csv(
        out_dir / "bulk_candidates.csv",
        bulk_rows,
        ["key", "name", "domain", "reasons", *base[1:]],
    )
    return bulk_senders
