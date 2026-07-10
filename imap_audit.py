#!/usr/bin/env python3
"""
Аудит IMAP-папки перед чисткой.

Скрипт ничего не удаляет. Он читает только заголовки писем и размеры, затем
создаёт CSV-отчёты по отправителям, доменам, рассылкам и повторяющимся темам.
"""

import argparse
import base64
import csv
import getpass
import imaplib
import re
from collections import defaultdict
from datetime import timezone
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

SRC = {
    "host": "",
    "port": 993,
    "user": "",
    "password": "",
}

FETCH_BATCH = 200
HEADER_FIELDS = (
    "FROM SUBJECT DATE LIST-ID LIST-UNSUBSCRIBE PRECEDENCE AUTO-SUBMITTED "
    "X-AUTO-RESPONSE-SUPPRESS"
)

imaplib._MAXLINE = 50_000_000


def _b64e(value):
    return base64.b64encode(value.encode("utf-16-be")).rstrip(b"=").replace(
        b"/", b","
    ).decode("ascii")


def utf7_encode(value):
    out = []
    buf = ""
    for char in value:
        if 0x20 <= ord(char) <= 0x7E:
            if buf:
                out.append("&" + _b64e(buf) + "-")
                buf = ""
            out.append("&-" if char == "&" else char)
        else:
            buf += char
    if buf:
        out.append("&" + _b64e(buf) + "-")
    return "".join(out)


def connect(cfg):
    mailbox = imaplib.IMAP4_SSL(cfg["host"], cfg["port"])
    mailbox.login(cfg["user"], cfg["password"])
    return mailbox


def human(size):
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.2f} {unit}"
        size /= 1024


def parse_date(value):
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def update_dates(bucket, dt):
    if dt is None:
        return
    if bucket["first_date"] is None or dt < bucket["first_date"]:
        bucket["first_date"] = dt
    if bucket["last_date"] is None or dt > bucket["last_date"]:
        bucket["last_date"] = dt


def date_value(dt):
    return dt.date().isoformat() if dt else ""


def sender_from_header(value):
    parsed = getaddresses([value or ""])
    if not parsed:
        return "", "", ""

    name, address = parsed[0]
    address = address.lower().strip()
    domain = address.rsplit("@", 1)[1] if "@" in address else ""
    return name.strip(), address, domain


def normalize_subject(value):
    subject = re.sub(r"\s+", " ", value or "").strip()
    subject = re.sub(r"^((re|fw|fwd|ответ):\s*)+", "", subject, flags=re.I)
    subject = re.sub(r"^\[[^\]]+\]\s*", "", subject)
    subject = re.sub(r"\b\d{4,}\b", "0000", subject)
    return subject[:140]


def bulk_reasons(headers, sender, subject):
    reasons = []
    sender_l = sender.lower()
    subject_l = subject.lower()

    if headers.get("List-ID"):
        reasons.append("List-ID")
    if headers.get("List-Unsubscribe"):
        reasons.append("List-Unsubscribe")
    if (headers.get("Precedence") or "").lower() in {"bulk", "junk", "list"}:
        reasons.append("Precedence")
    if (headers.get("Auto-Submitted") or "").lower() not in {"", "no"}:
        reasons.append("Auto-Submitted")
    if re.search(r"(no-?reply|newsletter|notification|notify|robot|mailer)", sender_l):
        reasons.append("automated sender")
    if re.search(r"(unsubscribe|отпис|рассылк|newsletter|digest|дайджест)", subject_l):
        reasons.append("bulk subject")

    return reasons


def blank_bucket():
    return {"count": 0, "size": 0, "first_date": None, "last_date": None}


def add_to_bucket(bucket, size, dt):
    bucket["count"] += 1
    bucket["size"] += size
    update_dates(bucket, dt)


def fetch_messages(mailbox, nums):
    query = f"(RFC822.SIZE BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])"
    for idx in range(0, len(nums), FETCH_BATCH):
        batch = nums[idx:idx + FETCH_BATCH]
        typ, resp = mailbox.fetch(b",".join(batch), query)
        if typ != "OK":
            continue

        for item in resp:
            if not isinstance(item, tuple) or len(item) != 2:
                continue

            meta, raw_headers = item
            size_match = re.search(rb"RFC822\.SIZE\s+(\d+)", meta)
            size = int(size_match.group(1)) if size_match else 0
            message = BytesParser(policy=policy.default).parsebytes(raw_headers)

            yield size, message


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8") as file_obj:
        writer = csv.DictWriter(file_obj, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def bucket_row(key, bucket):
    return {
        "key": key,
        "count": bucket["count"],
        "size_bytes": bucket["size"],
        "size_human": human(bucket["size"]),
        "first_date": date_value(bucket["first_date"]),
        "last_date": date_value(bucket["last_date"]),
    }


def audit(mailbox, folder, out_dir, top):
    encoded_folder = utf7_encode(folder)
    typ, _ = mailbox.select(f'"{encoded_folder}"', readonly=True)
    if typ != "OK":
        raise RuntimeError(f"Не удалось открыть папку: {folder}")

    typ, data = mailbox.search(None, "ALL")
    nums = data[0].split() if typ == "OK" and data and data[0] else []

    senders = defaultdict(blank_bucket)
    domains = defaultdict(blank_bucket)
    lists = defaultdict(blank_bucket)
    subjects = defaultdict(blank_bucket)
    bulk = {}
    total_size = 0

    for scanned, (size, message) in enumerate(fetch_messages(mailbox, nums), start=1):
        name, sender, domain = sender_from_header(message.get("From"))
        sender_key = sender or "(unknown)"
        domain_key = domain or "(unknown)"
        list_id = str(message.get("List-ID") or "").strip()
        subject = str(message.get("Subject") or "").strip()
        subject_key = normalize_subject(subject) or "(empty)"
        dt = parse_date(message.get("Date"))
        headers = {
            "List-ID": list_id,
            "List-Unsubscribe": str(message.get("List-Unsubscribe") or ""),
            "Precedence": str(message.get("Precedence") or ""),
            "Auto-Submitted": str(message.get("Auto-Submitted") or ""),
        }
        reasons = bulk_reasons(headers, sender_key, subject)

        total_size += size
        add_to_bucket(senders[sender_key], size, dt)
        senders[sender_key]["name"] = name
        senders[sender_key]["domain"] = domain
        add_to_bucket(domains[domain_key], size, dt)
        add_to_bucket(subjects[subject_key], size, dt)

        if list_id:
            add_to_bucket(lists[list_id], size, dt)

        if reasons:
            if sender_key not in bulk:
                bulk[sender_key] = blank_bucket()
                bulk[sender_key]["name"] = name
                bulk[sender_key]["domain"] = domain
                bulk[sender_key]["reasons"] = set()
            add_to_bucket(bulk[sender_key], size, dt)
            bulk[sender_key]["reasons"].update(reasons)

        if scanned % 1000 == 0:
            print(f"Просканировано {scanned}/{len(nums)} писем...")

    out_dir.mkdir(parents=True, exist_ok=True)

    sender_rows = []
    for sender, bucket in senders.items():
        row = bucket_row(sender, bucket)
        row.update({"name": bucket.get("name", ""), "domain": bucket.get("domain", "")})
        sender_rows.append(row)
    sender_rows.sort(key=lambda row: row["size_bytes"], reverse=True)

    domain_rows = [bucket_row(domain, bucket) for domain, bucket in domains.items()]
    domain_rows.sort(key=lambda row: row["size_bytes"], reverse=True)

    list_rows = [bucket_row(list_id, bucket) for list_id, bucket in lists.items()]
    list_rows.sort(key=lambda row: row["size_bytes"], reverse=True)

    subject_rows = [
        bucket_row(subject, bucket)
        for subject, bucket in subjects.items()
        if bucket["count"] > 1
    ]
    subject_rows.sort(key=lambda row: row["size_bytes"], reverse=True)

    bulk_rows = []
    for sender, bucket in bulk.items():
        row = bucket_row(sender, bucket)
        row.update({
            "name": bucket.get("name", ""),
            "domain": bucket.get("domain", ""),
            "reasons": "; ".join(sorted(bucket.get("reasons", []))),
        })
        bulk_rows.append(row)
    bulk_rows.sort(key=lambda row: (row["size_bytes"], row["count"]), reverse=True)

    write_csv(
        out_dir / "senders.csv",
        sender_rows,
        ["key", "name", "domain", "count", "size_bytes", "size_human", "first_date", "last_date"],
    )
    write_csv(
        out_dir / "domains.csv",
        domain_rows,
        ["key", "count", "size_bytes", "size_human", "first_date", "last_date"],
    )
    write_csv(
        out_dir / "lists.csv",
        list_rows,
        ["key", "count", "size_bytes", "size_human", "first_date", "last_date"],
    )
    write_csv(
        out_dir / "subjects.csv",
        subject_rows,
        ["key", "count", "size_bytes", "size_human", "first_date", "last_date"],
    )
    write_csv(
        out_dir / "bulk_candidates.csv",
        bulk_rows,
        ["key", "name", "domain", "reasons", "count", "size_bytes", "size_human", "first_date", "last_date"],
    )

    print()
    print(f"Папка: {folder}")
    print(f"Писем: {len(nums)}")
    print(f"Размер по RFC822.SIZE: {human(total_size)}")
    print(f"Отчёты: {out_dir}")
    print()
    print("Крупнейшие кандидаты на чистку:")
    for row in bulk_rows[:top]:
        print(
            f"{row['size_human']:>10}  {row['count']:>6} писем  "
            f"{row['key']}  [{row['reasons']}]"
        )


def main():
    parser = argparse.ArgumentParser(description="Собрать CSV-аудит IMAP-папки.")
    parser.add_argument("--folder", default="Archive", help="IMAP-папка для анализа")
    parser.add_argument("--out", default="audit_archive", help="папка для CSV-отчётов")
    parser.add_argument("--top", type=int, default=30, help="сколько кандидатов показать")
    args = parser.parse_args()

    cfg = SRC.copy()
    if not cfg.get("password"):
        cfg["password"] = getpass.getpass(
            f"SRC password for {cfg['user']} on {cfg['host']}: "
        )

    mailbox = connect(cfg)
    try:
        audit(mailbox, args.folder, Path(args.out), args.top)
    finally:
        mailbox.logout()


if __name__ == "__main__":
    main()
