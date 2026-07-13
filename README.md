# imap-kit

Инструментарий для работы с IMAP-ящиками: перенос, аудит, безопасная чистка и
оценка размера — из командной строки или как Python-библиотека.

> Статус: ранняя разработка (0.x). Развивается из рабочего прототипа из 4
> скриптов (см. [`prototype/`](prototype/)). Исследование по продукту и стеку —
> в [`docs/research/`](docs/research/).

## Возможности

- **migrate** — перенос всех папок между двумя IMAP-ящиками с дедупликацией по
  `Message-ID`, сохранением флагов и даты доставки (`INTERNALDATE`).
  Идемпотентно: повторный запуск пропускает уже перенесённое.
- **audit** — read-only CSV-отчёты по папке (отправители, домены, рассылки,
  повторяющиеся темы, кандидаты на чистку).
- **backup** / **import** — экспорт папок в локальные `.eml` + JSONL-сайдкар и
  обратная загрузка в ящик (дедуп по `Message-ID`, сохранение флагов и даты).
- **compare** — сверка двух ящиков по папкам (что есть только на одной стороне).
- **cleanup** — двухфазная чистка: сначала план (CSV), удаление только по явному
  подтверждению. Работает по UID с откатом при сбое.
- **size** — размер ящика по папкам.

## Установка

```bash
# как библиотека + CLI (после публикации на PyPI)
pip install imap-kit
pipx install imap-kit          # изолированно как приложение

# либо запуск из исходников
uv run imap-kit --help
```

Требуется Python ≥ 3.14. Либо скачайте standalone-бинарник (Python не нужен) со
страницы [Releases](https://github.com/1vank1n/imap-kit/releases) —
Linux/macOS/Windows.

## Быстрый старт

```bash
# оценка размера ящика (пароль спросят интерактивно)
imap-kit size --host imap.example.com --user me@example.com

# аудит папки перед чисткой (ничего не удаляет)
imap-kit audit --host imap.example.com --user me@example.com \
  --folder Archive --out audit_archive

# план чистки: письма со вложениями старше 2 лет (dry-run по умолчанию)
imap-kit cleanup plan --folder Sent --with-attachments --older-than-years 2 \
  --exclude-file keep.txt --exclude-scope to --out plan.csv

# реальное удаление — только с явным подтверждением
imap-kit cleanup apply --plan plan.csv --confirm DELETE
```

## Безопасность учётных данных

Пароль **никогда не передаётся аргументом командной строки**. Порядок поиска
секрета: переменная окружения → keyring → stdin → интерактивный ввод. Подробнее
— в [SECURITY.md](SECURITY.md).

## Как библиотека

```python
from imap_kit import ImapBackend
from imap_kit.operations import measure_size

with ImapBackend.connect(host="imap.example.com", user="me@example.com", password=pw) as mb:
    report = measure_size(mb)
    print(report.total_human)
```

## Разработка

См. [CONTRIBUTING.md](CONTRIBUTING.md).

## Лицензия

[MIT](LICENSE).
