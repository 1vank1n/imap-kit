#!/usr/bin/env python3
"""
Готовит и применяет IMAP-чистку по правилам.

По умолчанию скрипт ничего не удаляет: он создаёт CSV-план с письмами,
которые попали под правила. Для реального удаления нужен явный запуск:

    ./imap_cleanup_archive.py --apply --confirm DELETE

Пример для Sent: удалить письма со вложениями старше 2 лет, кроме писем,
где в To есть адрес из keep_sent.txt:

    ./imap_cleanup_archive.py --preset none --folder Sent --with-attachments \
      --older-than-years 2 --exclude-file keep_sent.txt --exclude-scope to \
      --out sent_delete_plan.csv
"""

import argparse
import base64
import csv
import getpass
import imaplib
import re
from collections import Counter, defaultdict
from datetime import date, timezone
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

DEFAULT_FOLDER = "Archive"
FETCH_BATCH = 200
DELETE_BATCH = 200
FAT_SENDER_MIN_BYTES = 50 * 1024 * 1024

# Опциональный список явных рассылок/уведомлений для пресета archive-approved.
SAFE_BATCH_SENDERS = {
}

# Опциональный список отправителей, которых можно удалить из Archive целиком.
DELETE_ALL_SENDERS = {
}

# Опциональный список отправителей, которых можно удалить только старше заданного порога.
DELETE_OLD_SENDERS = {
}

# Свой адрес не удаляем по общему правилу "толстый отправитель старше 2 лет".
# Если его тоже нужно чистить, добавь явно в DELETE_ALL_SENDERS или DELETE_OLD_SENDERS.
PROTECTED_FROM_FAT_OLD_RULE = {SRC["user"].lower()} if SRC["user"] else set()

HEADER_FIELDS = "FROM TO CC BCC SUBJECT DATE MESSAGE-ID"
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


def cutoff_by_years(years, today=None):
    today = today or date.today()
    try:
        return today.replace(year=today.year - years)
    except ValueError:
        return today.replace(year=today.year - years, day=28)


def human(size):
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.2f} {unit}"
        size /= 1024


def connect(cfg):
    mailbox = imaplib.IMAP4_SSL(cfg["host"], cfg["port"])
    mailbox.login(cfg["user"], cfg["password"])
    return mailbox


def parse_header_date(value):
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.date()


def parse_internal_date(meta):
    parsed = imaplib.Internaldate2tuple(meta)
    if not parsed:
        return None
    return date(parsed.tm_year, parsed.tm_mon, parsed.tm_mday)


def addresses_from_header(value):
    return [
        address.lower().strip()
        for _name, address in getaddresses([value or ""])
        if address and "@" in address
    ]


def sender_from_header(value):
    parsed = getaddresses([value or ""])
    if not parsed:
        return "", ""
    name, address = parsed[0]
    return name.strip(), address.lower().strip()


def message_participants(headers):
    participants = set()
    for field in ("From", "To", "Cc", "Bcc"):
        participants.update(addresses_from_header(headers.get(field)))
    return sorted(participants)


def message_recipients(headers):
    recipients = set()
    for field in ("To", "Cc", "Bcc"):
        recipients.update(addresses_from_header(headers.get(field)))
    return sorted(recipients)


def message_to(headers):
    return sorted(set(addresses_from_header(headers.get("To"))))


def parse_email_values(values):
    emails = set()
    for value in values or []:
        for part in re.split(r"[\s,;]+", value):
            part = part.strip().lower()
            if part and not part.startswith("#"):
                emails.add(part)
    return emails


def load_email_files(paths):
    emails = set()
    for path in paths or []:
        with Path(path).open(encoding="utf-8") as file_obj:
            for line in file_obj:
                line = line.split("#", 1)[0].strip().lower()
                if line:
                    emails.update(parse_email_values([line]))
    return emails


def load_fat_senders(path, min_bytes):
    if not path:
        return set()

    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Не найден CSV с отправителями: {csv_path}")

    senders = set()
    with csv_path.open(newline="", encoding="utf-8") as file_obj:
        for row in csv.DictReader(file_obj):
            try:
                size = int(row["size_bytes"])
            except (KeyError, TypeError, ValueError):
                continue
            if size >= min_bytes:
                senders.add(row["key"].lower())
    return senders


def bodystructure_has_attachment(meta):
    # BODYSTRUCTURE обычно содержит ATTACHMENT для явных вложений. Многие
    # inline-файлы и старые письма маркируются через NAME/FILENAME.
    lower = meta.lower()
    return (
        b"attachment" in lower
        or b"filename" in lower
        or re.search(rb'[" ]name[" ]', lower) is not None
    )


def fetch_messages(mailbox, nums):
    query = (
        f"(UID RFC822.SIZE INTERNALDATE BODYSTRUCTURE "
        f"BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])"
    )

    for idx in range(0, len(nums), FETCH_BATCH):
        batch = nums[idx:idx + FETCH_BATCH]
        typ, resp = mailbox.fetch(b",".join(batch), query)
        if typ != "OK":
            continue

        for item in resp:
            if not isinstance(item, tuple) or len(item) != 2:
                continue

            meta, raw_headers = item
            uid_match = re.search(rb"\bUID\s+(\d+)", meta)
            size_match = re.search(rb"RFC822\.SIZE\s+(\d+)", meta)
            if not uid_match:
                continue

            message = BytesParser(policy=policy.default).parsebytes(raw_headers)
            yield {
                "uid": uid_match.group(1).decode("ascii"),
                "size": int(size_match.group(1)) if size_match else 0,
                "headers": message,
                "internal_date": parse_internal_date(meta),
                "has_attachment": bodystructure_has_attachment(meta),
            }


def archive_preset_reasons(sender, msg_date, cutoff, fat_senders):
    reasons = []

    if sender in SAFE_BATCH_SENDERS:
        reasons.append("archive_safe_batch")
    if sender in DELETE_ALL_SENDERS:
        reasons.append("archive_approved_sender_all")
    if sender in DELETE_OLD_SENDERS and msg_date and msg_date < cutoff:
        reasons.append(f"archive_approved_sender_older_than_{cutoff.isoformat()}")
    if (
        sender in fat_senders
        and sender not in PROTECTED_FROM_FAT_OLD_RULE
        and msg_date
        and msg_date < cutoff
    ):
        reasons.append(f"archive_fat_sender_50mb_plus_older_than_{cutoff.isoformat()}")

    return reasons


def generic_reasons(item, args, cutoff):
    reasons = []
    msg_date = item["date"]

    if args.with_attachments:
        if not item["has_attachment"]:
            return []
        if not msg_date:
            return []
        if msg_date >= cutoff:
            return []
        reasons.append(f"has_attachments_older_than_{cutoff.isoformat()}")

    if args.min_size_mb and item["size"] < args.min_size_mb * 1024 * 1024:
        return []

    return reasons


def match_reasons(item, args, cutoff, fat_senders):
    reasons = []
    if args.preset == "archive-approved":
        reasons.extend(
            archive_preset_reasons(item["sender"], item["date"], cutoff, fat_senders)
        )
    reasons.extend(generic_reasons(item, args, cutoff))
    return reasons


def is_excluded(item, exclude_emails, exclude_scope):
    if not exclude_emails:
        return False
    if exclude_scope == "sender":
        return item["sender"] in exclude_emails
    if exclude_scope == "to":
        return bool(set(item["to"]) & exclude_emails)
    if exclude_scope == "recipients":
        return bool(set(item["recipients"]) & exclude_emails)
    return bool(set(item["participants"]) & exclude_emails)


def scan_candidates(mailbox, folder, args, cutoff, fat_senders, exclude_emails):
    encoded_folder = utf7_encode(folder)
    typ, _ = mailbox.select(f'"{encoded_folder}"')
    if typ != "OK":
        raise RuntimeError(f"Не удалось открыть папку: {folder}")

    typ, data = mailbox.search(None, "ALL")
    nums = data[0].split() if typ == "OK" and data and data[0] else []

    candidates = []
    excluded_count = 0
    excluded_size = 0
    for scanned, raw_item in enumerate(fetch_messages(mailbox, nums), start=1):
        headers = raw_item["headers"]
        name, sender = sender_from_header(headers.get("From"))
        msg_date = parse_header_date(headers.get("Date")) or raw_item["internal_date"]
        participants = message_participants(headers)
        recipients = message_recipients(headers)
        to = message_to(headers)
        item = {
            "uid": raw_item["uid"],
            "sender": sender,
            "sender_name": name,
            "date": msg_date,
            "subject": str(headers.get("Subject") or "").replace("\r", " ").replace("\n", " "),
            "message_id": str(headers.get("Message-ID") or ""),
            "size": raw_item["size"],
            "has_attachment": raw_item["has_attachment"],
            "participants": participants,
            "recipients": recipients,
            "to": to,
        }

        reasons = match_reasons(item, args, cutoff, fat_senders)
        if reasons and is_excluded(item, exclude_emails, args.exclude_scope):
            excluded_count += 1
            excluded_size += item["size"]
            reasons = []

        if reasons:
            candidates.append({
                "uid": item["uid"],
                "sender": item["sender"],
                "sender_name": item["sender_name"],
                "date": item["date"].isoformat() if item["date"] else "",
                "subject": item["subject"],
                "message_id": item["message_id"],
                "size_bytes": item["size"],
                "size_human": human(item["size"]),
                "has_attachment": "yes" if item["has_attachment"] else "no",
                "participants": " ".join(item["participants"]),
                "recipients": " ".join(item["recipients"]),
                "to": " ".join(item["to"]),
                "reasons": "; ".join(reasons),
            })

        if scanned % 1000 == 0:
            print(f"Просканировано {scanned}/{len(nums)} писем...")

    stats = {
        "scanned_count": len(nums),
        "excluded_count": excluded_count,
        "excluded_size": excluded_size,
    }
    return candidates, stats


def write_plan(path, candidates):
    fieldnames = [
        "uid",
        "sender",
        "sender_name",
        "date",
        "subject",
        "message_id",
        "size_bytes",
        "size_human",
        "has_attachment",
        "to",
        "participants",
        "recipients",
        "reasons",
    ]
    with Path(path).open("w", newline="", encoding="utf-8") as file_obj:
        writer = csv.DictWriter(file_obj, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(candidates)


def print_summary(folder, candidates, stats, args, cutoff, fat_senders, exclude_emails):
    total_size = sum(row["size_bytes"] for row in candidates)
    by_sender = defaultdict(lambda: {"count": 0, "size": 0})
    by_reason = Counter()

    for row in candidates:
        by_sender[row["sender"]]["count"] += 1
        by_sender[row["sender"]]["size"] += row["size_bytes"]
        for reason in row["reasons"].split("; "):
            by_reason[reason] += 1

    print()
    print(f"Папка: {folder}")
    print(f"Пресет: {args.preset}")
    print(f"Просканировано писем: {stats['scanned_count']}")
    print(f"Порог возраста: раньше {cutoff.isoformat()}")
    print(f"Правило вложений: {'включено' if args.with_attachments else 'выключено'}")
    print(f"Минимальный размер: {args.min_size_mb:g} MB")
    print(f"Толстых отправителей из audit: {len(fat_senders)}")
    print(f"Исключений email: {len(exclude_emails)} ({args.exclude_scope})")
    print(
        "Не попали в план из-за исключений: "
        f"{stats['excluded_count']} писем, {human(stats['excluded_size'])}"
    )
    print(f"Кандидатов на удаление: {len(candidates)}")
    print(f"Кандидаты занимают: {human(total_size)}")
    print()
    print("По причинам:")
    for reason, count in by_reason.most_common():
        print(f"  {count:6}  {reason}")
    print()
    print("Топ отправителей в плане:")
    for sender, bucket in sorted(
        by_sender.items(),
        key=lambda item: item[1]["size"],
        reverse=True,
    )[:40]:
        print(f"  {human(bucket['size']):>10}  {bucket['count']:6}  {sender}")


def uid_chunks(uids):
    for idx in range(0, len(uids), DELETE_BATCH):
        yield uids[idx:idx + DELETE_BATCH]


def compact_uid_set(uids):
    nums = sorted({int(uid) for uid in uids})
    ranges = []
    start = prev = nums[0]

    for num in nums[1:]:
        if num == prev + 1:
            prev = num
            continue
        ranges.append(f"{start}:{prev}" if start != prev else str(start))
        start = prev = num

    ranges.append(f"{start}:{prev}" if start != prev else str(start))
    return ",".join(ranges).encode("ascii")


def delete_candidates(mailbox, candidates, expunge):
    uids = [row["uid"].encode("ascii") for row in candidates]
    deleted = 0

    if not uids:
        print("Кандидатов нет, удалять нечего.")
        return

    for batch in uid_chunks(uids):
        typ, _ = mailbox.uid("STORE", b",".join(batch), "+FLAGS.SILENT", r"(\Deleted)")
        if typ == "OK":
            deleted += len(batch)
        print(f"Помечено к удалению: {deleted}/{len(uids)}")

    if not expunge:
        print("EXPUNGE пропущен: письма только помечены флагом \\Deleted.")
        return

    uid_set = compact_uid_set(uids)
    typ, _ = mailbox.uid("EXPUNGE", uid_set)
    if typ != "OK":
        for rollback_batch in uid_chunks(uids):
            mailbox.uid("STORE", b",".join(rollback_batch), "-FLAGS.SILENT", r"(\Deleted)")
        raise RuntimeError(
            "Сервер не выполнил UID EXPUNGE. Флаги \\Deleted сняты обратно; "
            "письма не удалены окончательно."
        )
    print(f"Окончательно удалено: {len(uids)}/{len(uids)}")


def parse_args():
    parser = argparse.ArgumentParser(description="Безопасная IMAP-чистка с CSV-планом.")
    parser.add_argument("--folder", default=DEFAULT_FOLDER, help="IMAP-папка для чистки")
    parser.add_argument(
        "--preset",
        choices=["archive-approved", "none"],
        default="none",
        help="готовые правила: archive-approved или none",
    )
    parser.add_argument("--audit-senders", default="audit_archive/senders.csv")
    parser.add_argument("--out", default="delete_plan.csv", help="CSV-план удаления")
    parser.add_argument("--older-than-years", type=int, default=2)
    parser.add_argument(
        "--older-than-date",
        help="явная дата отсечки YYYY-MM-DD; вместо --older-than-years",
    )
    parser.add_argument(
        "--with-attachments",
        action="store_true",
        help="кандидаты: письма со вложениями старше порога",
    )
    parser.add_argument(
        "--min-size-mb",
        type=float,
        default=0,
        help="дополнительный минимальный размер письма в MB",
    )
    parser.add_argument(
        "--exclude-email",
        action="append",
        default=[],
        help="email-исключение; можно повторять или передавать через запятую",
    )
    parser.add_argument(
        "--exclude-file",
        action="append",
        default=[],
        help="файл с email-исключениями, по одному или через запятую",
    )
    parser.add_argument(
        "--exclude-scope",
        choices=["participants", "recipients", "to", "sender"],
        default="participants",
        help="to проверяет только To; recipients To/Cc/Bcc; participants From/To/Cc/Bcc; sender только From",
    )
    parser.add_argument("--apply", action="store_true", help="реально удалить письма")
    parser.add_argument("--confirm", default="", help="для удаления укажи DELETE")
    parser.add_argument(
        "--no-expunge",
        action="store_true",
        help="не делать UID EXPUNGE после STORE \\Deleted",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    cfg = SRC.copy()
    if not cfg.get("password"):
        cfg["password"] = getpass.getpass(
            f"SRC password for {cfg['user']} on {cfg['host']}: "
        )

    if args.older_than_date:
        cutoff = date.fromisoformat(args.older_than_date)
    else:
        cutoff = cutoff_by_years(args.older_than_years)

    fat_senders = set()
    if args.preset == "archive-approved":
        fat_senders = load_fat_senders(args.audit_senders, FAT_SENDER_MIN_BYTES)

    exclude_emails = parse_email_values(args.exclude_email)
    exclude_emails.update(load_email_files(args.exclude_file))

    mailbox = connect(cfg)
    try:
        candidates, stats = scan_candidates(
            mailbox,
            args.folder,
            args,
            cutoff,
            fat_senders,
            exclude_emails,
        )
        write_plan(args.out, candidates)
        print_summary(args.folder, candidates, stats, args, cutoff, fat_senders, exclude_emails)
        print()
        print(f"CSV-план записан: {args.out}")

        if not args.apply:
            print("Dry-run: ничего не удалено. Для удаления: --apply --confirm DELETE")
            return

        if args.confirm != "DELETE":
            raise SystemExit("Удаление отменено: нужен флаг --confirm DELETE")

        delete_candidates(mailbox, candidates, expunge=not args.no_expunge)
    finally:
        mailbox.logout()


if __name__ == "__main__":
    main()
