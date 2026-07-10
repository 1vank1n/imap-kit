# imap-kit

Инструментарий для работы с IMAP-ящиками: перенос, аудит, безопасная чистка и
оценка размера — из командной строки или как Python-библиотека.

## Установка

```bash
pip install imap-kit          # библиотека + CLI (Python ≥ 3.14)
pipx install imap-kit         # изолированно как приложение
```

Либо скачайте standalone-бинарник со страницы
[Releases](https://github.com/lukyanets/imap-kit/releases) (Linux/macOS/Windows,
Python не требуется).

## Возможности

| Команда | Что делает |
|---------|-----------|
| `size` | Размер ящика по папкам |
| `audit` | Read-only CSV-отчёты по папке (отправители, домены, рассылки) |
| `migrate` | Перенос всех папок между ящиками (идемпотентно) |
| `cleanup plan` / `cleanup apply` | Двухфазная чистка: план → удаление по подтверждению |

## Быстрый старт

```bash
imap-kit config init                       # создать пример конфига
imap-kit size --account personal
imap-kit audit --account personal --folder Archive --out audit
```

Дальше — [Использование](usage.md) и [Безопасность](security.md).
