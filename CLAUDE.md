# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Обзор

Четыре независимых скрипта на Python 3.8+ (только стандартная библиотека,
`imaplib`) для работы с IMAP-ящиками. Нет пакета, зависимостей, тестов и git.
Все взаимодействие — через `IMAP4_SSL` на порт 993.

- `imap_migrate.py` — перенос всех папок между двумя ящиками (SRC → DST).
  Конфиг — константы в начале файла. Дедуп по `Message-ID`, идемпотентен.
- `imap_audit.py` — read-only, ничего не удаляет. Строит CSV-отчёты
  (senders/domains/lists/subjects/bulk_candidates) по папке. CLI + getpass.
- `imap_cleanup_archive.py` — двухфазная чистка: сначала CSV-план, удаление
  только по явному `--apply --confirm DELETE`. CLI + getpass.
- `imap_size.py` — размер ящика по папкам (RFC822.SIZE).

## Запуск

```bash
# аудит папки (безопасно, только чтение)
./imap_audit.py --folder Archive --out audit_archive --top 30

# план чистки (dry-run по умолчанию — только CSV, ничего не удаляет)
./imap_cleanup_archive.py --preset none --folder Sent --with-attachments \
  --older-than-years 2 --exclude-file keep_sent.txt --exclude-scope to \
  --out sent_delete_plan.csv

# реальное удаление — нужны ОБА флага
./imap_cleanup_archive.py ... --apply --confirm DELETE

# перенос ящика (config редактируется в самом файле imap_migrate.py)
./imap_migrate.py
```

## Ключевые моменты

- **Учётные данные.** `imap_migrate.py` держит `SRC`/`DST` (host/port/user/
  password) как константы в файле — пароль вписывается прямо туда. Остальные
  три скрипта: если `SRC["password"]` пуст, пароль спрашивается через
  `getpass`. Пустые значения по умолчанию — заполняются перед запуском.
- **`imap_migrate.py` конфигурируется только правкой констант** (ONLY_FOLDERS,
  SKIP_FOLDERS, FOLDER_MAP, DRY_RUN, COPY_AFTER), CLI-аргументов нет.
  `DRY_RUN = True` — показать план без записи.
- **Modified UTF-7 (RFC 3501)** — имена IMAP-папок. Функции `utf7_encode`/
  `utf7_decode`/`_b64e`/`_b64d` **продублированы** в каждом скрипте (общего
  модуля нет). Правки кодирования папок надо синхронизировать по файлам.
- **Идемпотентность переноса.** `imap_migrate.py` пропускает письма, уже
  лежащие в целевой папке (сравнение по `Message-ID`). Сеть/таймаут упали —
  можно перезапускать. Сохраняет флаги (кроме `\Recent`) и INTERNALDATE.
- **Безопасность удаления.** `imap_cleanup_archive.py` работает по UID:
  `STORE +FLAGS \Deleted` пачками, затем `UID EXPUNGE`. Если EXPUNGE не
  прошёл — флаги снимаются откатом (`-FLAGS \Deleted`), письма не теряются.
  `--no-expunge` — только пометить, не удалять окончательно.
- **`--exclude-scope`** в чистке: `to` (только To), `recipients` (To/Cc/Bcc),
  `participants` (From/To/Cc/Bcc), `sender` (только From). Для Sent важно
  использовать `to`, иначе исключения по своему адресу не сработают.
- `imaplib._MAXLINE = 50_000_000` во всех файлах — некоторые серверы шлют
  очень длинные строки; не убирать.
- Папки `Junk/Spam/Trash/Корзина/Спам` пропускаются при переносе (SKIP_FOLDERS).

## Общие детали реализации

- `_LIST_RE` парсит ответ `LIST` (флаги, разделитель, имя); `\Noselect` и
  `\NonExistent` папки отфильтровываются.
- `human()` / `human_size()` — форматирование байтов; `fmt_duration`/
  `progress_status` — прогресс в `imap_migrate.py`.
- Даты писем: `parsedate_to_datetime` из заголовка `Date`, фолбэк на
  INTERNALDATE; всё приводится к UTC naive.
- Определение вложений в чистке — эвристика по BODYSTRUCTURE
  (`bodystructure_has_attachment`: attachment/filename/name).
