# Раздел 1 — Архитектура библиотеки и CLI (Шаг 0, обобщение прототипа)

Документ проектирует переход от 4 отдельных stdlib-скриптов к переиспользуемой библиотеке + единому CLI, с заделом под другие бэкенды (Gmail API, POP3, mbox/Maildir, EWS) и под два будущих трека (агентский слой, GUI). Это проект, не реализация: код ниже — иллюстративные сигнатуры и структура.

## 0. Что реально делают 4 скрипта (инвентаризация функционала)

Чтобы не потерять поведение при рефакторинге, фиксирую фактический функционал (по чтению исходников):

| Скрипт | Что делает | Ключевые детали, которые нельзя потерять |
|---|---|---|
| `imap_migrate.py` | Копирует все папки SRC → DST | Дедуп по `Message-ID` (идемпотентность), сохранение флагов (кроме `\Recent`), `INTERNALDATE` через `APPEND`; `ONLY_FOLDERS` / `SKIP_FOLDERS` / `FOLDER_MAP`; трансляция разделителя папок (`/` → `.`); фильтр `COPY_AFTER` (SEARCH SINCE, строго новее даты); `DRY_RUN`; прогресс (писем/с, объём); Modified UTF-7 |
| `imap_audit.py` | Read-only CSV-отчёты по папке | 5 отчётов: `senders`, `domains`, `lists`, `subjects` (только count>1), `bulk_candidates`; эвристики bulk (`List-ID`, `List-Unsubscribe`, `Precedence`, `Auto-Submitted`, паттерны no-reply/newsletter в отправителе и теме); `normalize_subject` (срезает `Re:/Fwd:`, `[теги]`, цифры→`0000`); агрегаты по count/size/first_date/last_date; `argparse` + `getpass` |
| `imap_cleanup_archive.py` | Двухфазная чистка по UID | Фаза 1 — CSV-план; фаза 2 — удаление только по `--apply --confirm DELETE`; `UID STORE +FLAGS.SILENT \Deleted` пачками → `UID EXPUNGE` с **откатом** (`-FLAGS`) при неудаче; `compact_uid_set` (диапазоны `a:b`); правила: `--with-attachments`+возраст, `--min-size-mb`, пресет `archive-approved` (толстые отправители из audit CSV); исключения `--exclude-email/-file` со скоупами `to/recipients/participants/sender`; `--older-than-years`/`--older-than-date`; `--no-expunge` |
| `imap_size.py` | Размер ящика по папкам | `RFC822.SIZE` пачками по 500; вывод «папка N писем размер»; `utf7_decode` |

**Сквозные детали:** `imaplib._MAXLINE = 50_000_000`; функции `utf7_encode`/`utf7_decode` **продублированы** в файлах; `SRC`/`DST` — dict-константы с хардкод-кредами либо `getpass`; `IMAP4_SSL`; парсинг ответов регэкспами (`_LIST_RE`, `FLAGS (...)`, `RFC822.SIZE`); нет пакета/тестов/зависимостей.

Дублируемый код, который надо свести в один модуль: **UTF-7** (3 копии), `connect()`, `human()`/`human_size()`, `list_folders`/`_LIST_RE`, парсинг заголовков (`sender_from_header`, `parse_*_date`), `FETCH_BATCH`-циклы.

---

## 1. Структура пакета (src-layout)

**Имя пакета.** Прототип завязан на IMAP, но API проектируем backend-agnostic — имя не должно содержать `imap`. Предлагаю дистрибутив/импорт **`mailhop`** (переносим почту «прыжками» между ящиками; коротко, свободно читается, не намекает на протокол). CLI-команда — тоже `mailhop`. Имя `mailbox` брать нельзя — это модуль stdlib. Финальное имя зависит от занятости на PyPI (см. open questions).

**Принцип слоёв (важно для будущих GUI/agent/бэкендов):**

```
cli  ──► operations ──► backends(Protocol) ──► ImapBackend / (позже) GmailBackend, MboxBackend
             │                                        ▲
             └──► models, mailtext, utils ◄───────────┘
        config / credentials — сбоку, читаются в cli, передаются как объекты
```

- **`core`/`operations` не знают про Typer, rich, argparse, keyring** — библиотека импортируется с zero-deps (только stdlib), CLI-зависимости изолированы в `cli/`. Это сохраняет ценность прототипа («чистый stdlib») для встраивания и упрощает будущий GUI.
- UTF-7 — модуль **`backends/imap_utf7.py`** (Modified UTF-7 — это IMAP-специфика по RFC 3501, поэтому не в глобальном utils, а в scope бэкенда).

Разбивка на модули:

| Модуль | Ответственность |
|---|---|
| `mailhop/models.py` | dataclass-модели: `FolderInfo`, `MessageMeta`, `RawMessage`, `SearchQuery`, отчёты/планы/результаты |
| `mailhop/errors.py` | иерархия исключений |
| `mailhop/mailtext.py` | парсинг писем (backend-neutral): `sender_from_header`, `addresses_from_header`, `normalize_subject`, `bulk_reasons`, `parse_header_date` |
| `mailhop/utils.py` | `human_size`, `fmt_duration`, `parse_user_date`, `imap_date`, `cutoff_by_years`, `compact_uid_set` |
| `mailhop/progress.py` | `Progress`-протокол (callback), no-op по умолчанию; CLI подключает rich |
| `mailhop/config.py` | `Account`, `Config`, загрузка/сохранение TOML, профили |
| `mailhop/credentials.py` | цепочка получения пароля (env → keyring → stdin → getpass), интеграция `keyring` (опционально) |
| `mailhop/backends/base.py` | `MailboxBackend` / `FolderSession` (Protocol) + `BackendCapabilities` |
| `mailhop/backends/imap.py` | `ImapBackend`, `ImapFolderSession` (единственная реализация сейчас) |
| `mailhop/backends/imap_utf7.py` | единственная копия `utf7_encode`/`utf7_decode` |
| `mailhop/operations/migrate.py` | `migrate()` |
| `mailhop/operations/audit.py` | `audit()` |
| `mailhop/operations/cleanup.py` | `plan_cleanup()`, `apply_cleanup()` |
| `mailhop/operations/size.py` | `measure_size()` |
| `mailhop/cli/*` | Typer-приложение, по файлу на подкоманду |

---

## 2. Программный API

### 2.1. Абстракция бэкенда (Protocol, без переусложнения)

Абстракция выражена в **доменных терминах** (Folder, Message, флаги, `internal_date`), а не в IMAP-wire-терминах, чтобы позже mbox/Gmail мапились естественно. Для операций, которых бэкенд не умеет (POP3 без папок/флагов), — `BackendCapabilities` + `NotSupported`.

```python
# backends/base.py
from typing import Protocol, Iterator, Iterable, Mapping
from dataclasses import dataclass

@dataclass(frozen=True)
class BackendCapabilities:
    folders: bool          # многопапочность (IMAP да, POP3 нет)
    flags: bool            # \Seen/\Flagged/...
    internal_date: bool    # сохранение даты доставки при append
    uid_stable: bool       # стабильные UID для двухфазной чистки
    server_search: bool    # SEARCH на стороне сервера

class MailboxBackend(Protocol):
    """Подключение к одному ящику. Реализации: ImapBackend, (позже) GmailBackend, MboxBackend."""
    capabilities: BackendCapabilities
    def folders(self) -> list["FolderInfo"]: ...
    def open(self, folder: "FolderInfo | str", *, readonly: bool = True) -> "FolderSession": ...
    def create_folder(self, name: str) -> None: ...   # рекурсивно, backend сам кодирует имя
    def close(self) -> None: ...

class FolderSession(Protocol):
    """Открытая папка. UID/номера — непрозрачные str, интерпретирует backend."""
    info: "FolderInfo"
    def search(self, query: "SearchQuery") -> list[str]: ...
    def fetch_meta(self, uids: Iterable[str], *, want_headers: tuple[str, ...] = (),
                   want_bodystructure: bool = False) -> Iterator["MessageMeta"]: ...
    def fetch_raw(self, uid: str) -> "RawMessage": ...          # FLAGS+INTERNALDATE+BODY[]
    def append(self, msg: "RawMessage") -> None: ...            # с флагами и internal_date
    def add_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None: ...
    def remove_flags(self, uids: Iterable[str], flags: Iterable[str]) -> None: ...
    def expunge(self, uids: Iterable[str] | None = None) -> None: ...
```

`ImapBackend` инкапсулирует всё, что сейчас размазано по скриптам: `IMAP4_SSL`, `_MAXLINE`, UTF-7-кодирование имён, `_LIST_RE`, `FETCH_BATCH`, `compact_uid_set` для `UID EXPUNGE`, парсинг `FLAGS`/`RFC822.SIZE`.

### 2.2. Модели

```python
# models.py
@dataclass(frozen=True)
class FolderInfo:
    name: str          # Unicode-имя для человека («Отправленные»)
    raw: str           # backend-native id (для IMAP — Modified UTF-7)
    delimiter: str     # "/" | "." | ...
    selectable: bool

@dataclass(frozen=True)
class MessageMeta:
    uid: str
    size: int | None
    internal_date: datetime | None
    flags: frozenset[str]
    message_id: str | None
    headers: Mapping[str, str]     # запрошенное подмножество заголовков
    has_attachment: bool | None

@dataclass
class RawMessage:
    meta: MessageMeta
    content: bytes                 # полное RFC822-тело
```

### 2.3. Операции (backend-agnostic, с progress-callback)

```python
# operations/migrate.py
def migrate(src: MailboxBackend, dst: MailboxBackend, opts: MigrateOptions,
            *, progress: Progress = NULL_PROGRESS) -> MigrateResult:
    """Копирует папки src→dst. Идемпотентно: пропускает письма, чей Message-ID
    уже есть в целевой папке. Сохраняет флаги (кроме \\Recent) и internal_date.
    Учитывает only/skip/map-папки, since-фильтр, dry_run."""

# operations/audit.py
def audit(box: MailboxBackend, folder: str, opts: AuditOptions,
          *, progress: Progress = NULL_PROGRESS) -> AuditReport:
    """Read-only. Возвращает агрегаты senders/domains/lists/subjects/bulk.
    Writer'ы CSV/JSON — отдельно (report.to_csv(dir) / report.to_json())."""

# operations/cleanup.py  — двухфазность сохранена
def plan_cleanup(box: MailboxBackend, folder: str, opts: CleanupOptions,
                 *, progress: Progress = NULL_PROGRESS) -> CleanupPlan:
    """Только читает и формирует план (список UID + причины). Ничего не удаляет."""

def apply_cleanup(box: MailboxBackend, plan: CleanupPlan, *, expunge: bool = True,
                  progress: Progress = NULL_PROGRESS) -> CleanupResult:
    """Помечает \\Deleted пачками, затем EXPUNGE. При неудаче EXPUNGE — откат флагов
    (как в прототипе). Требует, чтобы вызывающий уже получил подтверждение."""

# operations/size.py
def measure_size(box: MailboxBackend, folders: list[str] | None = None,
                 *, progress: Progress = NULL_PROGRESS) -> SizeReport: ...
```

Разделение `plan_cleanup`/`apply_cleanup` вместо одного вызова с `--apply` делает опасную фазу явной на уровне API (важно и для GUI, и для агента).

### 2.4. Иерархия ошибок (`errors.py`)

```
MailhopError
├── ConfigError
├── CredentialError
├── BackendError
│   ├── ConnectionError        # сеть/таймаут (в прототипе — «запусти ещё раз»)
│   ├── AuthError
│   ├── FolderError            # SELECT/CREATE не удался
│   └── NotSupported           # бэкенд не умеет операцию (capability)
└── ExpungeFailed(OperationError)  # EXPUNGE не прошёл, флаги откачены
```

---

## 3. Конфигурация и передача кредов

**Модель.** TOML-файл с профилями (по умолчанию `~/.config/mailhop/config.toml`, XDG/`%APPDATA%`), плюс переопределение флагами CLI и env. Пароль в файле — не храним по умолчанию (только явный opt-in).

```toml
# config.toml
[profiles.old]
backend = "imap"
host = "imap.old-provider.com"
port = 993
user = "me@old.com"
# password НЕ здесь — берётся из keyring/env/prompt

[profiles.new]
backend = "imap"
host = "imap.new-provider.com"
user = "me@new.com"
```

**Цепочка получения пароля (первый непустой источник; порядок = приоритет):**

1. Явный аргумент CLI / `--password-stdin` (для CI/агента: пароль из stdin, не светится в `ps`/history).
2. Env-переменная: `MAILHOP_SRC_PASSWORD` / `MAILHOP_DST_PASSWORD` (или `MAILHOP_<PROFILE>_PASSWORD`).
3. **keyring** — системное хранилище (macOS Keychain, Windows Credential Locker, Linux Secret Service), `service="mailhop:<profile>"`, `username=user` ([keyring](https://pypi.org/project/keyring/), кроссплатформенно, [best practices](https://climbtheladder.com/10-python-keyring-best-practices/)). Опциональный extra, безопасное хранение «на будущее» для GUI.
4. Плейнтекст в конфиге — только если пользователь явно вписал (с предупреждением).
5. Интерактивный `getpass` (если TTY) — как в прототипе.

```python
# credentials.py
def resolve_password(account: Account, *, cli_password: str | None = None,
                     stdin: bool = False, use_keyring: bool = True,
                     interactive: bool = True) -> str: ...
```

**Безопасность:** пароль не кладём в долгоживущие объекты `Account`/`Config`; не логируем; `--password` в argv помечаем как небезопасный (совет использовать `--password-stdin`/keyring); поддержка XOAUTH2 (Gmail/O365) закладывается как альтернативный `credential` уже в модели, но реализация — позже.

Env лучше хардкода, но keyring лучше env (шифрование at-rest, не попадает в дампы окружения) — рекомендую keyring как основной путь для десктопа, env/stdin — для CI и агента.

---

## 4. CLI-обвязка

### 4.1. argparse vs Click vs Typer

| Критерий | argparse (stdlib) | Click 8.4 | **Typer 0.26** |
|---|---|---|---|
| Зависимости | нет (stdlib) | `click` | `click`(vendored)+`rich`+`shellingham` |
| Мин. Python | 3.х любой | 3.8+ | **3.10+** |
| Многоуровневые подкоманды | руками (`subparsers`), многословно | нативно, зрело | нативно, минимум кода |
| Type hints → парсинг | нет | частично | да (сигнатуры функций) |
| Автосправка/`--help` | базовая | хорошая | хорошая + rich-оформление |
| Shell-completion | нет | да | да (из коробки) |
| Зрелость/распространённость | максимум | ~38% CLI-проектов | растёт, стабилен |
| Размер standalone-бинарника | минимальный | малый | больше (тянет rich) |
| Boilerplate | высокий | средний | низкий |

Данные: [Typer release notes / PyPI](https://pypi.org/project/typer/) (0.26.8, июнь 2026, Python ≥3.10, Click vendored, deps rich/shellingham); [Click changes 8.4](https://click.palletsprojects.com/en/stable/changes/); [сравнение argparse/Click/Typer, 2025](https://codecut.ai/comparing-python-command-line-interface-tools-argparse-click-and-typer/); [dasroot 2025](https://dasroot.net/posts/2025/12/building-cli-tools-python-click-typer-argparse/).

**Рекомендация: Typer** для слоя CLI.

Обоснование: у нас дерево из 4+ подкоманд с вложенностью (`cleanup plan`/`cleanup apply`), много типизированных опций (даты, enum-скоупы, повторяемые `--exclude-*`) — type-hint-подход Typer убирает основной boilerplate и даёт единообразную справку + автодополнение «бесплатно». Ядро библиотеки остаётся zero-deps (Typer/rich живут только в `cli/`), поэтому «чистота stdlib» из прототипа сохраняется для встраивания и будущего GUI.

Компромиссы, которые надо принять осознанно: (1) Typer поднимает **минимальную Python до 3.10+** и тянет `rich` (крупнее standalone-бинарник). Если критично сохранить zero-deps CLI или поддержку 3.8/3.9 — берём **Click** (легче, зрелее, Python 3.8+) или даже argparse. Для агентского трека решает не фреймворк, а стабильный машинный вывод — поэтому глобальный флаг `--json` обязателен при любом выборе.

### 4.2. Дерево команд и маппинг старых сценариев

```
mailhop
  --config FILE  --profile NAME  --json  -v/--verbose  -q/--quiet      # глобальные

  migrate  --from PROFILE  --to PROFILE                                # imap_migrate.py
           --only-folder NAME (repeat)   # ONLY_FOLDERS
           --skip-folder NAME (repeat)   # SKIP_FOLDERS
           --map "SRC=DST"   (repeat)    # FOLDER_MAP
           --since DATE                  # COPY_AFTER (строго новее)
           --dry-run                     # DRY_RUN

  audit  FOLDER                                                        # imap_audit.py
         --out DIR  --top N  --format csv|json

  cleanup
    plan  FOLDER                                                       # фаза 1 (dry по природе)
          --older-than-years N | --older-than-date YYYY-MM-DD
          --with-attachments  --min-size-mb N
          --exclude-email X (repeat)  --exclude-file PATH (repeat)
          --exclude-scope to|recipients|participants|sender
          --preset archive-approved|none  --audit-senders PATH
          --out PLAN.csv
    apply PLAN.csv                                                     # фаза 2 (опасная)
          --confirm DELETE   --no-expunge

  size   --format table|json                                          # imap_size.py

  folders  [--profile NAME]                                           # утилита (list_folders)

  config
    set     --profile NAME --host ... --user ...                      # заменяет SRC/DST dict
    set-password --profile NAME     (в keyring, через stdin/getpass)
    list
    test    --profile NAME                                            # проверка логина
```

Примеры «было → стало»:

```bash
# было: правка констант + ./imap_migrate.py
mailhop migrate --from old --to new --skip-folder Spam --skip-folder Trash \
                --map "Sent=Отправленные" --since 2024-01-31 --dry-run

# было: ./imap_cleanup_archive.py --preset none --folder Sent --with-attachments \
#       --older-than-years 2 --exclude-file keep_sent.txt --exclude-scope to
mailhop cleanup plan Sent --with-attachments --older-than-years 2 \
                --exclude-file keep_sent.txt --exclude-scope to --out sent_plan.csv
mailhop cleanup apply sent_plan.csv --confirm DELETE
```

Разбиение `cleanup` на `plan`/`apply` (вместо `--apply` внутри одной команды) делает необратимую фазу отдельной командой с обязательным `--confirm DELETE` — безопаснее и понятнее и человеку, и агенту.

---

## 5. Зависимости, сборка, дистрибуция

### 5.1. Build-backend

| Критерий | setuptools | poetry-core | **hatchling** | uv_build |
|---|---|---|---|---|
| Конфиг | verbose | своя секция | лаконичный PEP 621 | zero-config |
| VCS-версия | плагин | плагин | `hatch-vcs` | ограниченно |
| Плагины/хуки | много, legacy | мало | богато | минимум |
| Скорость сборки | ок | ок | ок | очень быстро (10–35×) |
| Только pure-Python | нет | нет | нет | **да (ограничение)** |
| Распространённость downstream | максимум | высокая | высокая | растёт |
| Зрелость | максимум | высокая | высокая | stable с середины 2026 |

Данные: [Build backends в 2025 (uv_build vs Hatchling vs poetry-core)](https://medium.com/@dynamicy/python-build-backends-in-2025-what-to-use-and-why-uv-build-vs-hatchling-vs-poetry-core-94dd6b92248f); [uv build backend теперь stable](https://docs.astral.sh/uv/concepts/build-backend/) ([анонс](https://pydevtools.com/blog/uv-build-backend/)); [packaging best practices 2026](https://dasroot.net/posts/2026/01/python-packaging-best-practices-setuptools-poetry-hatch/).

**Рекомендация: build-backend = `hatchling`, dev-workflow/runner = `uv`.**

Обоснование: проект чистый Python → подошёл бы и молниеносный `uv_build`, но `hatchling` даёт максимально широкую совместимость с downstream-тулингом, зрелую систему плагинов (`hatch-vcs` для версии из git-тегов) и не привязывает формат сборки к одному вендору — при этом `uv` спокойно собирает hatchling-проект и остаётся быстрым фронтендом для env/lock/run/publish. `uv_build` — валидная более лёгкая альтернатива, если хочется zero-config и максимальной скорости и не нужны хуки/плагины.

```toml
# pyproject.toml (эскиз)
[build-system]
requires = ["hatchling", "hatch-vcs"]
build-backend = "hatchling.build"

[project]
name = "mailhop"
dynamic = ["version"]
requires-python = ">=3.11"
dependencies = []                      # ядро — zero-deps (stdlib)

[project.optional-dependencies]
cli = ["typer>=0.26"]                  # CLI-слой
keyring = ["keyring>=25"]
all = ["typer>=0.26", "keyring>=25"]

[project.scripts]
mailhop = "mailhop.cli.app:main"       # console_scripts entry point

[tool.hatch.version]
source = "vcs"
```

**Минимальная версия Python: 3.11.** Прототип был 3.8+ (stdlib), но Typer требует ≥3.10, а 3.10 в июле 2026 близка к концу поддержки → 3.11 даёт запас, современный синтаксис типов (`X | None`), широкую доступность. Если приоритет — максимальный охват и легковесность (Click/argparse вместо Typer), можно опустить до 3.9.

### 5.2. Standalone-бинарники

| Критерий | **PyInstaller** | Nuitka | PyApp |
|---|---|---|---|
| Подход | бандл байткода+libs | компиляция в C → нативный | Rust-лаунчер распаковывает проект |
| Кроссплатформенность | Win/mac/Linux из коробки | Win/mac/Linux | Win/mac/Linux |
| Скорость сборки | быстрая | медленная | средняя |
| Startup | обычный | лучший (нет init интерпретатора) | обычный |
| Размер | больше (~90+ MB) | меньше (~58 MB) | зависит |
| Сложность | низкая | средняя/высокая | требует Rust-тулчейн |

Данные: [PyInstaller vs Nuitka vs cx_Freeze, 2026](https://ahmedsyntax.com/2026-comparison-pyinstaller-vs-cx-freeze-vs-nui/); [эмпирика](https://x321.org/empirical-pyinstaller-vs-nuitka-vs-cx_freeze/); [PyApp](https://www.azalio.io/pyapp-an-easy-way-to-package-python-apps-as-executables/).

**Рекомендация: PyInstaller** (onefile) через matrix-сборку в GitHub Actions на трёх ОС — самый простой и mainstream путь для CLI. Nuitka держим в уме, если позже понадобится быстрый старт/меньший размер. Отдельно заложить в бюджет: подпись и нотаризация macOS, code-signing Windows (иначе SmartScreen/Gatekeeper) — нужны сертификаты.

---

## 6. Тестирование

IMAP-код тестируем послойно, большая часть — **без сети**:

1. **Unit (stdlib, без сервера)** — самый большой и дешёвый выигрыш; в прототипе уже много чистых функций: UTF-7 (encode↔decode round-trip), `normalize_subject`, `bulk_reasons`, `sender_from_header`, `parse_header_date`, `cutoff_by_years`, `compact_uid_set` (проверить диапазоны `a:b`), `resolve_password` (мокая env/keyring).
2. **Contract-тесты через `FakeBackend`** — in-memory реализация `MailboxBackend` (папки, письма, флаги как словари). Гоняем `migrate` (проверяем дедуп по Message-ID и идемпотентность повторного запуска, сохранение флагов/даты), `plan_cleanup`/`apply_cleanup` (откат при смоделированном сбое EXPUNGE), `audit`. Быстро, детерминированно, без Docker.
3. **Wire-level IMAP (опционально)** — два варианта: (а) поднять фейковый IMAP-сервер на сокете в потоке, как в stdlib [`test_imaplib.py`](https://github.com/python/cpython/blob/main/Lib/test/test_imaplib.py) (`SimpleIMAPHandler`), для проверки парсинга ответов `ImapBackend`; (б) интеграция против реального сервера в Docker — [GreenMail](https://greenmail-mail-test.github.io/greenmail/) (`greenmail/standalone`, IMAP 3143 / IMAPS 3993, in-memory SMTP+IMAP+POP3) или [dovecot/imaptest](https://github.com/dovecot/imaptest). Помечаем `@pytest.mark.integration`, по умолчанию skip, включаем флагом/в CI nightly.

**Рекомендация:** основной уровень — unit + `FakeBackend` (без внешних зависимостей, гоняются на каждом коммите); интеграция с GreenMail в Docker — опциональный слой в CI для регрессий именно `ImapBackend`. `imapclient` с его [`TestableIMAPClient`](https://imapclient.readthedocs.io/) не берём как зависимость (у нас свой тонкий бэкенд на `imaplib`), но его подход к мокам — ориентир.

Инструменты: `pytest`, `pytest-cov`; `unittest.mock` для подмены `imaplib.IMAP4_SSL` в редких случаях.

```
tests/
├── conftest.py
├── unit/            test_utf7.py, test_mailtext.py, test_cleanup_rules.py,
│                    test_uidset.py, test_credentials.py, test_utils.py
├── contract/        fake_backend.py, test_migrate.py, test_cleanup.py, test_audit.py
└── integration/     conftest.py (docker/greenmail fixture, opt-in), test_imap_backend.py
```

---

## 7. Рекомендованное дерево каталогов

```
mailhop/
├── pyproject.toml
├── README.md
├── LICENSE                       # MIT или Apache-2.0 (см. open questions)
├── CHANGELOG.md
├── .gitignore
├── .github/workflows/
│   ├── ci.yml                    # ruff + pytest matrix (3.11–3.14 × Win/mac/Linux)
│   └── release.yml               # build wheels (hatchling) + PyInstaller-бинарники, publish PyPI
├── docs/                         # позже: mkdocs; сюда же agent skill
├── src/
│   └── mailhop/
│       ├── __init__.py
│       ├── __main__.py           # python -m mailhop
│       ├── models.py
│       ├── errors.py
│       ├── mailtext.py
│       ├── utils.py
│       ├── progress.py
│       ├── config.py
│       ├── credentials.py
│       ├── backends/
│       │   ├── __init__.py
│       │   ├── base.py           # MailboxBackend / FolderSession / capabilities
│       │   ├── imap.py           # ImapBackend (единственная реализация сейчас)
│       │   └── imap_utf7.py      # единственная копия UTF-7 (устраняет дублирование)
│       ├── operations/
│       │   ├── __init__.py
│       │   ├── migrate.py
│       │   ├── audit.py
│       │   ├── cleanup.py
│       │   └── size.py
│       └── cli/
│           ├── __init__.py
│           ├── app.py            # Typer root + main(); глобальные опции, --json
│           ├── _common.py        # общие опции, вывод/сериализация
│           ├── migrate.py
│           ├── audit.py
│           ├── cleanup.py        # plan + apply
│           ├── size.py
│           └── config.py
├── tests/                        # см. раздел 6
└── packaging/
    └── pyinstaller/mailhop.spec
```

Такая структура прямо отвечает на исходные проблемы прототипа: UTF-7 и helpers сведены в один модуль каждый; креды вынесены из кода в `config`/`credentials`; 4 сценария стали подкомандами единого CLI поверх одного backend-agnostic ядра, готового к добавлению Gmail/POP3/mbox без переписывания операций.
