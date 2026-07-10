# Библиотека

Ядро (`imap_kit.operations`, `imap_kit.backends`, модели) не тянет сторонних
зависимостей — его можно встраивать в свои скрипты.

## Подключение

```python
from imap_kit import ImapBackend

backend = ImapBackend.connect(
    host="imap.example.com", user="me@example.com", password=pw
)
try:
    for folder in backend.folders():
        print(folder.name)
finally:
    backend.close()
```

## Операции

```python
from imap_kit import ImapBackend
from imap_kit.operations import measure_size, migrate, plan_cleanup, apply_cleanup
from datetime import date

with ImapBackend.connect(host="h", user="u", password=pw) as src:
    report = measure_size(src)
    print(report.total_human)

# Перенос между ящиками (идемпотентно)
with ImapBackend.connect(host="h1", user="u1", password=p1) as a, \
     ImapBackend.connect(host="h2", user="u2", password=p2) as b:
    result = migrate(a, b, after=date(2024, 1, 31))
    print(result.total_copied, result.total_skipped)

# Двухфазная чистка
with ImapBackend.connect(host="h", user="u", password=pw) as mb:
    plan = plan_cleanup(mb, "Sent", with_attachments=True, older_than=date(2023, 1, 1))
    print(len(plan.candidates), "кандидатов")
    apply_cleanup(mb, plan, confirm=True, max_delete=1000)  # без confirm -> ConfirmationRequired
```

## Свой бэкенд

Операции работают через Protocol'ы `MailboxBackend` / `FolderSession`
(`imap_kit.backends.base`). Чтобы добавить Gmail API / POP3 / mbox, реализуйте
эти Protocol'ы — код операций менять не нужно.
