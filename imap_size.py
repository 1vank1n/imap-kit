#!/usr/bin/env python3
"""
Показывает примерный размер IMAP-ящика.

Пароль не хранится в файле: если SRC["password"] пустой, скрипт спросит его
интерактивно в консоли.
"""

import base64
import getpass
import imaplib
import re

SRC = {
    "host": "",
    "port": 993,
    "user": "",
    "password": "",
}

imaplib._MAXLINE = 50_000_000

_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.*)')


def _b64d(value):
    value = value.replace(",", "/")
    return base64.b64decode(value + "=" * (-len(value) % 4)).decode("utf-16-be")


def utf7_decode(value):
    out = []
    idx = 0
    while idx < len(value):
        if value[idx] == "&":
            end_idx = value.find("-", idx)
            if end_idx == -1:
                end_idx = len(value)
            chunk = value[idx + 1:end_idx]
            out.append("&" if chunk == "" else _b64d(chunk))
            idx = end_idx + 1
        else:
            out.append(value[idx])
            idx += 1
    return "".join(out)


def connect(cfg):
    mailbox = imaplib.IMAP4_SSL(cfg["host"], cfg["port"])
    mailbox.login(cfg["user"], cfg["password"])
    return mailbox


def list_folders(mailbox):
    typ, data = mailbox.list()
    if typ != "OK":
        return []

    folders = []
    for line in data:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "surrogateescape")

        match = _LIST_RE.match(line)
        if not match:
            continue

        flags = match.group("flags")
        name = match.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1]

        if "\\Noselect" not in flags and "\\NonExistent" not in flags:
            folders.append(name)

    return folders


def human(size):
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.2f} {unit}"
        size /= 1024


def folder_message_nums(mailbox):
    typ, data = mailbox.search(None, "ALL")
    if typ != "OK" or not data or not data[0]:
        return []
    return data[0].split()


def folder_size(mailbox, nums):
    size = 0
    for idx in range(0, len(nums), 500):
        typ, resp = mailbox.fetch(b",".join(nums[idx:idx + 500]), "(RFC822.SIZE)")
        if typ != "OK":
            continue

        for item in resp:
            line = item[0] if isinstance(item, tuple) else item
            if not isinstance(line, bytes):
                continue

            match = re.search(rb"RFC822\.SIZE\s+(\d+)", line)
            if match:
                size += int(match.group(1))

    return size


def main():
    cfg = SRC.copy()
    if not cfg.get("password"):
        cfg["password"] = getpass.getpass(
            f"SRC password for {cfg['user']} on {cfg['host']}: "
        )

    mailbox = connect(cfg)
    total_size = 0
    total_messages = 0

    try:
        for folder in list_folders(mailbox):
            typ, _ = mailbox.select(f'"{folder}"', readonly=True)
            if typ != "OK":
                continue

            nums = folder_message_nums(mailbox)
            size = folder_size(mailbox, nums)

            total_size += size
            total_messages += len(nums)
            print(f"{utf7_decode(folder):40} {len(nums):6} писем  {human(size)}")

        print("-" * 65)
        print(f"ИТОГО: {total_messages} писем, {human(total_size)}")
    finally:
        mailbox.logout()


if __name__ == "__main__":
    main()
