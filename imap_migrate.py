#!/usr/bin/env python3
"""
Перенос почты между двумя IMAP-ящиками.

Копирует ВСЕ папки (включая Входящие и Отправленные) с исходного ящика
на целевой, сохраняя:
  - структуру папок (с трансляцией разделителя, напр. "/" -> ".");
  - флаги сообщений (прочитано / помечено / отвечено и т.д.);
  - оригинальную дату письма (INTERNALDATE).

Безопасен для повторного запуска: письма, уже присутствующие в целевой
папке, пропускаются (сравнение по заголовку Message-ID).

Зависимости: только стандартная библиотека Python 3.8+.
"""

import imaplib
import email          # noqa: F401 (используется неявно при отладке)
import base64
import re
import socket
import sys
import time
from datetime import datetime, timedelta

# ----------------------------- НАСТРОЙКИ -----------------------------------
SRC = {
    "host": "",
    "port": 993,
    "user": "",
    "password": "",
}

DST = {
    "host": "",
    "port": 993,
    "user": "",
    "password": "",
}

# Если список НЕ пуст — переносятся только эти папки исходного ящика
# (сравнение без учёта регистра). Пусто [] — переносятся ВСЕ папки.
ONLY_FOLDERS = []           # напр. ["INBOX", "Sent", "Отправленные"]

# Папки, которые пропускаем всегда (мусор/служебные).
SKIP_FOLDERS = ["Junk", "Spam", "Trash", "Корзина", "Спам"]

# Переименование папок source -> dest (когда имена отличаются).
FOLDER_MAP = {
    # "Sent": "Отправленные",
    # "[Gmail]/Sent Mail": "Отправленные",
    # "[Gmail]/All Mail": "Архив",
}

DRY_RUN = False             # True — только показать план, ничего не копировать

# Фильтр по дате исходных писем.
# COPY_AFTER = "2024-01-31" означает: копировать письма строго НОВЕЕ этой даты,
# т.е. IMAP SEARCH SINCE 01-Feb-2024. Пустая строка — без фильтра.
COPY_AFTER = ""

SOCKET_TIMEOUT = 300        # секунд ожидания IMAP-операции до ошибки
FETCH_BATCH = 500           # пачка для чтения Message-ID на целевом ящике
PROGRESS_EVERY = 50         # как часто печатать прогресс копирования
# ---------------------------------------------------------------------------

imaplib._MAXLINE = 50_000_000   # некоторые серверы шлют очень длинные строки
socket.setdefaulttimeout(SOCKET_TIMEOUT)


def log(msg, indent=0):
    prefix = " " * indent
    print(f"[{time.strftime('%H:%M:%S')}] {prefix}{msg}", flush=True)


def human_size(size):
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(size)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.2f} {unit}"
        size /= 1024


def fmt_duration(seconds):
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:d}:{s:02d}"


def progress_status(idx, total, copied, skipped, failed, seen_bytes, started):
    elapsed = max(time.time() - started, 0.001)
    rate = idx / elapsed
    pct = (idx / total * 100) if total else 100
    return (
        f"{idx}/{total} ({pct:.1f}%), "
        f"скопировано {copied}, дубли {skipped}, ошибки {failed}, "
        f"просмотрено {human_size(seen_bytes)}, "
        f"{rate:.2f} писем/с, прошло {fmt_duration(elapsed)}"
    )


def parse_user_date(value):
    value = value.strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d-%b-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError(
        f"Не понял дату {value!r}. Используйте формат 31.01.2024 или 2024-01-31."
    )


def imap_date(value):
    return value.strftime("%d-%b-%Y")


def search_criteria():
    if not COPY_AFTER:
        return ["ALL"], "ALL"

    after = parse_user_date(COPY_AFTER)
    since = after + timedelta(days=1)
    return ["SINCE", imap_date(since)], f"SINCE {imap_date(since)} (строго позже {COPY_AFTER})"


# ---------------- Modified UTF-7 (RFC 3501, имена IMAP-папок) ---------------
def _b64e(s):
    return base64.b64encode(s.encode("utf-16-be")).rstrip(b"=").replace(b"/", b",").decode("ascii")


def _b64d(s):
    s = s.replace(",", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4)).decode("utf-16-be")


def utf7_encode(s):
    out, buf = [], ""
    for c in s:
        if 0x20 <= ord(c) <= 0x7e:
            if buf:
                out.append("&" + _b64e(buf) + "-"); buf = ""
            out.append("&-" if c == "&" else c)
        else:
            buf += c
    if buf:
        out.append("&" + _b64e(buf) + "-")
    return "".join(out)


def utf7_decode(s):
    if isinstance(s, bytes):
        s = s.decode("ascii", "replace")
    out, i = [], 0
    while i < len(s):
        if s[i] == "&":
            j = s.find("-", i)
            if j == -1:
                j = len(s)
            chunk = s[i + 1:j]
            out.append("&" if chunk == "" else _b64d(chunk))
            i = j + 1
        else:
            out.append(s[i]); i += 1
    return "".join(out)


# ----------------------------- IMAP helpers --------------------------------
def connect(cfg):
    M = imaplib.IMAP4_SSL(cfg["host"], cfg["port"], timeout=SOCKET_TIMEOUT)
    M.login(cfg["user"], cfg["password"])
    return M


_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.*)')


def list_folders(M):
    """Возвращает [(raw_name, delim), ...] для всех выбираемых папок."""
    typ, data = M.list()
    folders, delim = [], "/"
    for line in data:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "surrogateescape")
        m = _LIST_RE.match(line)
        if not m:
            continue
        flags = m.group("flags")
        d = m.group("delim").strip('"')
        name = m.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1]
        if d and d != "NIL":
            delim = d
        if "\\Noselect" in flags or "\\NonExistent" in flags:
            continue
        folders.append((name, d if d != "NIL" else "/"))
    return folders, delim


def ensure_folder(M, name, delim):
    if name.upper() == "INBOX":
        return
    parts = name.split(delim) if delim else [name]
    cur = ""
    for p in parts:
        cur = p if not cur else cur + delim + p
        try:
            M.create(f'"{cur}"')
        except Exception:
            pass
    try:
        M.subscribe(f'"{name}"')
    except Exception:
        pass


def parse_flags(meta):
    m = re.search(r"FLAGS \(([^)]*)\)", meta)
    if not m:
        return ""
    flags = [f for f in m.group(1).split() if f.lower() != "\\recent"]
    return " ".join(flags)


def existing_message_ids(M, folder):
    """Множество Message-ID, уже лежащих в целевой папке (для дедупликации)."""
    ids = set()
    log(f"выбираю целевую папку для проверки дублей: «{utf7_decode(folder)}»", indent=4)
    typ, _ = M.select(f'"{folder}"', readonly=True)
    if typ != "OK":
        return ids
    log("ищу письма в целевой папке...", indent=4)
    typ, data = M.search(None, "ALL")
    if typ != "OK" or not data or not data[0]:
        return ids
    nums = data[0].split()
    if not nums:
        return ids
    started = time.time()
    log(f"читаю Message-ID в целевой папке: {len(nums)} писем", indent=4)
    for i in range(0, len(nums), FETCH_BATCH):
        chunk_end = min(i + FETCH_BATCH, len(nums))
        log(f"запрашиваю Message-ID {i + 1}-{chunk_end}/{len(nums)}", indent=4)
        typ, resp = M.fetch(b",".join(nums[i:i + FETCH_BATCH]),
                            "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
        if typ != "OK":
            continue
        for item in resp:
            if isinstance(item, tuple) and len(item) == 2 and item[1]:
                hdr = item[1].decode("utf-8", "replace")
                m = re.search(r"Message-ID:\s*(<[^>]+>)", hdr, re.I)
                if m:
                    ids.add(m.group(1).strip())
        elapsed = max(time.time() - started, 0.001)
        done = min(i + FETCH_BATCH, len(nums))
        log(
            f"Message-ID: {done}/{len(nums)} "
            f"({done / elapsed:.2f} писем/с, найдено {len(ids)})",
            indent=4,
        )
    return ids


def target_name(src_name, src_delim, dst_delim):
    decoded = utf7_decode(src_name)
    if decoded in FOLDER_MAP:
        return utf7_encode(FOLDER_MAP[decoded])
    if src_delim and dst_delim and src_delim != dst_delim:
        return dst_delim.join(src_name.split(src_delim))
    return src_name


# ------------------------------- Перенос -----------------------------------
def migrate_folder(src, dst, src_name, src_delim, dst_name, dst_delim):
    decoded = utf7_decode(src_name)
    log(f"открываю исходную папку «{decoded}»", indent=2)
    typ, _ = src.select(f'"{src_name}"', readonly=True)
    if typ != "OK":
        log(f"! не удалось открыть «{decoded}» — пропуск", indent=2)
        return 0, 0
    criteria, criteria_label = search_criteria()
    log(f"ищу письма в исходной папке: {criteria_label}", indent=2)
    typ, data = src.search(None, *criteria)
    nums = data[0].split() if (typ == "OK" and data and data[0]) else []
    log(f"«{decoded}» -> «{utf7_decode(dst_name)}»: {len(nums)} писем", indent=2)
    if DRY_RUN or not nums:
        return 0, 0

    log(f"проверяю/создаю целевую папку «{utf7_decode(dst_name)}»", indent=2)
    ensure_folder(dst, dst_name, dst_delim)
    existing = existing_message_ids(dst, dst_name)
    log(f"дублей в целевой папке по Message-ID: {len(existing)}", indent=2)

    copied = skipped = failed = 0
    seen_bytes = 0
    started = time.time()
    log("начинаю перенос писем...", indent=2)
    for idx, n in enumerate(nums, start=1):
        if idx == 1 or idx % PROGRESS_EVERY == 0:
            log(f"запрашиваю письмо {idx}/{len(nums)} из источника", indent=4)
        typ, msgdata = src.fetch(n, "(FLAGS INTERNALDATE BODY.PEEK[])")
        if typ != "OK" or not msgdata or not isinstance(msgdata[0], tuple):
            failed += 1
            if idx % PROGRESS_EVERY == 0 or idx == len(nums):
                log(progress_status(idx, len(nums), copied, skipped, failed,
                                    seen_bytes, started), indent=4)
            continue
        meta = msgdata[0][0].decode("utf-8", "replace")
        raw = msgdata[0][1]
        seen_bytes += len(raw)

        mid = re.search(r"^Message-ID:\s*(<[^>]+>)",
                        raw[:4096].decode("utf-8", "replace"), re.I | re.M)
        if mid and mid.group(1).strip() in existing:
            skipped += 1
        else:
            flags = parse_flags(meta)
            try:
                idate = imaplib.Internaldate2tuple(msgdata[0][0])
            except Exception:
                idate = None

            try:
                r = dst.append(f'"{dst_name}"', flags, idate, raw)
                if r[0] == "OK":
                    copied += 1
                else:
                    failed += 1
                    log(f"! append вернул {r}", indent=4)
            except Exception as e:
                failed += 1
                log(f"! ошибка письма {idx}/{len(nums)}: {e}", indent=4)
        if idx % PROGRESS_EVERY == 0 or idx == len(nums):
            log(progress_status(idx, len(nums), copied, skipped, failed,
                                seen_bytes, started), indent=4)
    log(f"скопировано {copied}, пропущено (дубли) {skipped}, ошибок {failed}", indent=2)
    return copied, skipped


def main():
    log(f"Подключение к источнику {SRC['host']} ...")
    src = connect(SRC)
    log(f"Подключение к приёмнику {DST['host']} ...")
    dst = connect(DST)

    log("читаю список папок источника...")
    src_folders, _ = list_folders(src)
    log(f"папок источника: {len(src_folders)}")
    log("читаю список папок приёмника...")
    _, dst_delim = list_folders(dst)
    log(f"разделитель папок приёмника: {dst_delim!r}")

    only = {f.lower() for f in ONLY_FOLDERS}
    skip = {f.lower() for f in SKIP_FOLDERS}
    if only:
        log(f"переносим только папки: {', '.join(ONLY_FOLDERS)}")

    total_copied = total_skipped = 0
    t0 = time.time()
    for raw_name, src_delim in src_folders:
        decoded = utf7_decode(raw_name)
        if only and decoded.lower() not in only:
            continue
        if not only and decoded.lower() in skip:
            log(f"(пропуск служебной папки «{decoded}»)", indent=2)
            continue
        dst_name = target_name(raw_name, src_delim, dst_delim)
        c, s = migrate_folder(src, dst, raw_name, src_delim, dst_name, dst_delim)
        total_copied += c
        total_skipped += s

    try:
        src.logout(); dst.logout()
    except Exception:
        pass

    log(
        f"Готово за {fmt_duration(time.time() - t0)}. "
        f"Скопировано {total_copied}, пропущено дублей {total_skipped}."
    )
    if DRY_RUN:
        log("Это был DRY_RUN — ничего не записано. Поставьте DRY_RUN = False.")


if __name__ == "__main__":
    try:
        main()
    except imaplib.IMAP4.error as e:
        print(f"IMAP ошибка: {e}", file=sys.stderr)
        sys.exit(1)
    except (OSError, TimeoutError, socket.timeout) as e:
        print(f"Сетевая ошибка/таймаут IMAP: {e}", file=sys.stderr)
        print("Можно запустить скрипт ещё раз: уже перенесённые письма будут пропущены.", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nПрервано пользователем.", file=sys.stderr)
        sys.exit(130)
