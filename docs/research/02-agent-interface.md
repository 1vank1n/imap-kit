# Раздел 2. Агентский интерфейс (Трек 1): CLI + Skill

## 2.0 Контекст и целевой сценарий

Владелец выбрал приоритет: **агент вызывает CLI**, а не MCP. Значит, «агентский интерфейс» — это, по сути, качественно спроектированный CLI поверх будущей библиотеки `imaplib`-операций плюс документация (`SKILL.md` / `CLAUDE.md`), которую агент читает, чтобы понять, какие операции есть и как их безопасно вызывать.

Целевой сценарий:

1. Пользователь открывает проект в Claude Code и в свободной форме описывает задачу («перенеси почту со старого ящика на новый», «проверь, что мусорит в Inbox, потом почисти»).
2. Пользователь даёт реквизиты подключения (безопасным способом — см. §2.3).
3. Агент читает `SKILL.md`, обнаруживает набор операций (через `describe`/`--help`), подбирает подкоманды и флаги, выполняет — с dry-run по умолчанию и явными подтверждениями для деструктивных шагов.

Ключевой принцип: **CLI — это контракт для двух аудиторий одновременно** — для человека (читаемый вывод, prompt-подтверждения) и для агента (стабильный JSON, стабильные exit codes, неинтерактивный режим). Хороший «agent-friendly» CLI одинаково удобен и человеку ([arcjet: Designing a CLI for AI agents](https://blog.arcjet.com/designing-a-cli-for-ai-agents/), [Speakeasy: Making your CLI agent-friendly](https://www.speakeasy.com/blog/engineering-agent-friendly-cli)).

Единый бинарник вместо четырёх скриптов:

```
imapmig <command> [flags]
  migrate    перенос папок SRC → DST (дедуп по Message-ID, флаги, INTERNALDATE)
  audit      read-only отчёты по папке (senders/domains/lists/subjects/bulk)
  size       размер ящика по папкам
  cleanup    двухфазная чистка (план → apply)
  export     выгрузка папки в mbox/Maildir (бэкап перед удалением)
  folders    список папок (модиф. UTF-7 ↔ Unicode)
  describe   машиночитаемый реестр операций (см. §2.5)
```

---

## 2.1 CLI, надёжно вызываемый агентом

### 2.1.1 Разделение потоков: stdout = данные, stderr = всё остальное

Железное правило agent-friendly CLI: **в stdout идут только данные (структурированный результат), в stderr — прогресс, логи, диагностика, человекочитаемые сообщения** ([Gibil: The --json Pattern](https://www.gibil.dev/blog/cli-json-pattern), [arcjet](https://blog.arcjet.com/designing-a-cli-for-ai-agents/)). Тогда агент (или пайп) может сделать `imapmig audit ... --json > report.json`, а прогресс-бар «5000/12000 писем» не портит JSON.

- Прогресс переноса/сканирования — только в stderr, и **автоматически подавляется**, когда stdout не TTY или задан `--quiet`.
- Никакого частичного/битого JSON в stdout при ошибке: если операция упала, stdout либо пуст, либо содержит валидный JSON-объект ошибки (при `--json`), а подробности — в stderr.

### 2.1.2 Форматы вывода

- `--format table` (default, для человека) — выравненные таблицы.
- `--format json` (алиас `--json`) — один стабильный JSON-объект с фиксированной схемой и полем `schema_version`.
- `--format ndjson` — по одному JSON-объекту на строку для стриминга больших списков (агенты хорошо это парсят построчно; [agentsurface: CLI Design](https://agentsurface.dev/docs/cli-design)).

Схема JSON — **стабильный контракт**: поля не переименовываются в минорных версиях, только добавляются; наличие `schema_version` даёт агенту способ проверить совместимость.

### 2.1.3 Стабильные exit codes

Exit code — это первый и самый дешёвый сигнал для агента: он всегда доступен, даже без парсинга вывода. Нужен **фиксированный, документированный словарь кодов** ([agentsurface](https://agentsurface.dev/docs/cli-design), [Justin Poehnelt: Rewrite your CLI for AI agents](https://justin.poehnelt.com/posts/rewrite-your-cli-for-ai-agents/)):

| Код | Значение | Пример |
|----|----------|--------|
| 0 | Успех | Операция выполнена (или dry-run прошёл) |
| 1 | Общая/неожиданная ошибка | Необработанное исключение |
| 2 | Ошибка использования (bad usage) | Неизвестный флаг, конфликт флагов |
| 3 | Ошибка валидации входных данных | Несуществующая папка, битый `--older-than-years` |
| 4 | Ошибка аутентификации/подключения | Неверный пароль, TLS, таймаут IMAP |
| 5 | **Требуется подтверждение** (guardrail) | Деструктив без `--apply`/`--confirm` |
| 6 | Превышен лимит безопасности | Кандидатов на удаление больше `--max-delete` |
| 7 | Частичный успех | Часть писем перенесена, часть упала |

Ключевой момент: код **5 «требуется подтверждение»** — это не ошибка, а нормальный ответ dry-run, по которому агент понимает «мне показали план, теперь нужно осознанно подтвердить». Отдельный код для auth (4) позволяет агенту не ретраить бессмысленно и сразу попросить у пользователя корректные креды.

### 2.1.4 Структурированные ошибки

При `--json` ошибка выводится как JSON-объект (в stderr, в stdout ничего), с машиночитаемым кодом, человеческим сообщением и подсказкой по исправлению ([Gibil](https://www.gibil.dev/blog/cli-json-pattern)):

```json
{"ok": false, "error": {"code": "AUTH_FAILED",
 "message": "IMAP LOGIN rejected for user@src",
 "hint": "Проверьте пароль/app-password; для Gmail нужен app password",
 "exit_code": 4}}
```

### 2.1.5 Детерминированность и идемпотентность

- **Идемпотентность** — уже сильная сторона прототипа (`migrate` дедупит по `Message-ID`, `cleanup` работает по UID). Это надо зафиксировать в контракте: повторный `migrate` не создаёт дублей, повторный `cleanup --apply` не падает на уже удалённых. Агенты часто ретраят — операции обязаны быть безопасны при повторе ([archit15singh: Designing CLI Tools for AI Agents](https://archit15singh.github.io/posts/2026-02-28-designing-cli-tools-for-ai-agents/)).
- **Детерминированность вывода**: стабильная сортировка строк отчётов (напр. по убыванию count, затем по ключу), фиксированные заголовки CSV/JSON — чтобы агент мог сравнивать прогоны и не видел «шум» от перестановок.
- **Явный dry-run для деструктива по умолчанию** (см. §2.7): `cleanup` без `--apply` только строит план и выходит с кодом 5.

### 2.1.6 Неинтерактивность

Агент не может отвечать на интерактивный `input()`/`getpass`. Правила:

- При `--json` или при stdin/stdout не-TTY CLI **никогда не показывает интерактивный prompt** — вместо этого падает с понятным кодом (5 «нужно подтверждение», 4 «нет кредов»).
- Подтверждение выражается флагами, не диалогом: `--apply --confirm DELETE` (уже есть в прототипе) и/или `--yes`.
- Пароль берётся из env/файла/stdin (§2.3), не из `getpass`, когда нет TTY.

---

## 2.2 Безопасная передача кредов агентом

Это самый чувствительный пункт: агент работает в среде, где **всё, что попало в argv, видно в `ps`, в `/proc/<pid>/cmdline` и часто в истории shell/транскрипте сессии**. Поэтому пароль/токен **никогда не передаётся аргументом командной строки** ([smallstep: How to Handle Secrets on the Command Line](https://smallstep.com/blog/command-line-secrets/), [GitGuardian: Secrets at the Command Line](https://blog.gitguardian.com/secrets-at-the-command-line/)).

### 2.2.1 Иерархия способов (от лучшего к худшему)

| Способ | Утечка в `ps`/argv | Утечка в транскрипт агента | Удобство для агента | Вердикт |
|--------|:---:|:---:|:---:|---------|
| `password_command` (шелл к keyring/`pass`/1Password) в конфиг-файле | нет | нет (в файле только команда) | высокое | **Рекомендуется** |
| Файл конфигурации `0600` с секретом | нет (в argv только путь) | зависит | высокое | Хорошо |
| Пароль через **stdin** (`--password-stdin`) | нет | риск, если агент печатает то, что пишет в stdin | среднее | Хорошо |
| Env-переменная (`IMAPMIG_SRC_PASSWORD`) | нет (но наследуется дочерними процессами) | риск, если агент печатает `export ...` | высокое | Приемлемо |
| Пароль в аргументе `--password ...` | **да** | **да** | — | **Запрещено** |
| Хардкод в исходнике/конфиге в git | — | — | — | **Запрещено** |

Обоснование иерархии: env-переменные безопаснее argv (их не видно в `ps`), но они копируются в дочерние процессы и легко утекают, если их «эхнуть»; stdin существует только в памяти на время пайпа и не светится в листинге процессов; файл в argv показывает лишь путь, а не секрет ([smallstep](https://smallstep.com/blog/command-line-secrets/)). Лучший вариант — вообще не хранить секрет самим приложением, а вытягивать его из системного хранилища по команде — паттерн git credential helper ([git-scm: Credential helpers](https://git-scm.com/doc/credential-helpers)).

### 2.2.2 Конкретный дизайн

**Конфиг-файл** (TOML), путь через `--config` или `IMAPMIG_CONFIG`; при секрете внутри — требовать права `0600` и предупреждать иначе:

```toml
[src]
host = "imap.old.example"
port = 993
user = "me@old.example"
# один из трёх, по приоритету:
password_command = "security find-generic-password -s imapmig-src -w"  # keychain
# password_env = "IMAPMIG_SRC_PASSWORD"
# password_file = "~/.secrets/src.pass"
```

`password_command` — кроссплатформенный мост к нативным хранилищам: macOS Keychain (`security`), Linux Secret Service/`pass`/`libsecret`, Windows Credential Manager. Приложение само секрет не хранит.

**Через stdin** (паттерн `docker login --password-stdin`):

```
printf '%s' "$PASS" | imapmig migrate --src-password-stdin ...
```

### 2.2.3 Как это делает именно агент, не утекая

- Агент **не печатает пароль в чат/план/транскрипт**. В диалоге он оперирует ссылками на секрет («возьму пароль из Keychain по ключу imapmig-src»), а не самим значением.
- Предпочтительный путь для Claude Code: пользователь один раз кладёт пароль в системный keychain, а агент прописывает в конфиг `password_command`. Тогда секрет **никогда не проходит через контекст модели**.
- Если пароль всё же надо ввести разово — только через stdin-пайп из переменной окружения, установленной пользователем, а не литералом в команде агента.
- **Редакция в логах**: CLI по умолчанию маскирует пароли/токены в любом своём выводе и в verbose-режиме (например, `password_command`-вывод никогда не логируется).
- В `.gitignore` — конфиги с секретами; в репозиторий кладётся только `config.example.toml`.

Отдельно стоит инструктировать агента в `SKILL.md`: «никогда не передавай пароль как аргумент; никогда не эхай его; предпочитай `password_command`».

---

## 2.3 Документация как инструмент агента: `SKILL.md`

### 2.3.1 Что такое Agent Skill и почему он тут уместен

Skill — это папка с файлом `SKILL.md`: YAML-фронтматтер (когда применять) + markdown-тело (как применять). Тело **загружается в контекст только когда навык реально нужен** (progressive disclosure), поэтому большой справочный материал почти ничего не стоит, пока не понадобится ([Claude Code Docs: Skills](https://code.claude.com/docs/en/skills), [Anthropic Engineering: Equipping agents with Agent Skills](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills)). Формат — открытый стандарт [agentskills.io](https://agentskills.io), работающий и вне Claude Code.

Для нашего проекта Skill — идеальный носитель «рецептов»: он объясняет агенту доступные подкоманды, безопасные дефолты и типовые многошаговые процедуры (аудит → план → подтверждение → чистка), не заставляя агента угадывать.

### 2.3.2 Ключевые поля фронтматтера

Из официальной [Frontmatter reference](https://code.claude.com/docs/en/skills):

| Поле | Обяз. | Назначение |
|------|:---:|-----------|
| `name` | нет | Отображаемое имя (по умолчанию = имя папки) |
| `description` | рекоменд. | Что делает и **когда применять**; по нему Claude решает, грузить ли навык. Вместе с `when_to_use` обрезается на 1536 символов — ключевой кейс ставить первым |
| `when_to_use` | нет | Триггер-фразы/примеры запросов |
| `disable-model-invocation` | нет | `true` → навык только вручную (`/name`), Claude сам не запускает. Полезно для деструктивных workflow |
| `allowed-tools` | нет | Инструменты без запроса разрешения, пока навык активен |
| `disallowed-tools` | нет | Инструменты, убранные из пула (например, запретить авто-подтверждения в фоновом цикле) |
| `context: fork` | нет | Запуск навыка изолированным сабагентом со своим контекстом |

Размещение (в порядке приоритета: enterprise → personal → project):

| Уровень | Путь | Область |
|---------|------|---------|
| Personal | `~/.claude/skills/<name>/SKILL.md` | Все проекты пользователя |
| Project | `.claude/skills/<name>/SKILL.md` | Только этот репозиторий |

Так как проект открытый и на GitHub, навык кладётся в репозиторий — `.claude/skills/imapmig/` — и едет вместе с кодом.

### 2.3.3 Раскладка папки навыка

```
.claude/skills/imapmig/
├── SKILL.md              # точка входа: обзор операций, безопасные дефолты, ссылки на рецепты
├── recipes/
│   ├── migrate-mailbox.md    # перенос ящика целиком
│   ├── audit-before-cleanup.md
│   └── clean-sent-safely.md
└── reference/
    └── exit-codes.md         # словарь кодов и JSON-схемы (грузится по требованию)
```

`SKILL.md` держат коротким; тяжёлые детали выносят в `recipes/` и `reference/` и **ссылаются** на них из тела — Claude подгрузит нужный файл только когда дойдёт до задачи ([Skills docs](https://code.claude.com/docs/en/skills)).

### 2.3.4 Пример `SKILL.md`

```markdown
---
name: imapmig
description: Перенос, аудит и безопасная чистка IMAP-ящиков через CLI imapmig.
  Использовать, когда пользователь просит перенести почту между ящиками,
  проанализировать папку перед чисткой или удалить письма по правилам.
when_to_use: "перенеси почту", "мигрируй ящик", "почисти Inbox/Sent",
  "что мусорит в почте", "сколько весит ящик"
allowed-tools: Bash Read
---

# Работа с IMAP через imapmig

Все операции — через один бинарник `imapmig`. Для машинного разбора всегда
добавляй `--json`. Данные идут в stdout, прогресс — в stderr.

## Безопасность (обязательно)
- НИКОГДА не передавай пароль аргументом (`--password ...`) — виден в `ps`.
- Предпочитай `password_command` в config.toml (macOS Keychain / pass / Windows).
- Никогда не печатай пароль в ответ пользователю.

## Обнаружение операций
Полный машиночитаемый реестр: `imapmig describe --json`.
Справка по подкоманде: `imapmig <cmd> --help`.

## Деструктивные операции
`cleanup` по умолчанию НИЧЕГО не удаляет — строит план и выходит с кодом 5.
Реальное удаление только после показа плана пользователю и явного:
`imapmig cleanup ... --apply --confirm DELETE --max-delete N`.
Перед удалением предложи `imapmig export` (бэкап папки в mbox).

## Рецепты
- Перенос ящика: recipes/migrate-mailbox.md
- Аудит перед чисткой: recipes/audit-before-cleanup.md
- Безопасная чистка Sent: recipes/clean-sent-safely.md

## Коды возврата
0 ок · 3 валидация · 4 auth · 5 нужно подтверждение · 6 превышен лимит.
Детали: reference/exit-codes.md
```

### 2.3.5 Набор рецептов (содержание файлов `recipes/`)

- **Перенос ящика** (`migrate-mailbox.md`): (1) проверить связь и объём — `imapmig size --json`; (2) сухой прогон `migrate --dry-run` — показать сколько папок/писем будет создано; (3) `migrate --apply` с прогрессом в stderr; идемпотентен, можно ретраить; (4) сверка `size` src vs dst.
- **Аудит перед чисткой** (`audit-before-cleanup.md`): `audit --folder Inbox --json` → показать топ отправителей/доменов/рассылок/bulk-кандидатов → обсудить с пользователем правила → только потом `cleanup`.
- **Безопасная чистка Sent** (`clean-sent-safely.md`): опасный кейс. Сначала `export --folder Sent` (бэкап). Затем план `cleanup --folder Sent --with-attachments --older-than-years 2 --exclude-file keep_sent.txt --exclude-scope to` (без `--apply` → CSV/JSON план, код 5). Показать пользователю сводку (сколько, какие). Удаление только с `--apply --confirm DELETE --max-delete N` и подтверждением пользователя.

### 2.3.6 `SKILL.md` vs `CLAUDE.md`

- `CLAUDE.md` — **факты и всегда-в-контексте конвенции проекта** (структура, стиль, «пароли не хардкодить»). Грузится всегда, поэтому там только короткое.
- `SKILL.md` — **процедуры**, грузятся по требованию. Многошаговые рецепты и справочники — сюда. Официальная рекомендация: когда раздел `CLAUDE.md` разросся из факта в процедуру — переносить в навык ([Skills docs](https://code.claude.com/docs/en/skills)).

Практично держать оба: в `CLAUDE.md` — 3-4 строки правил безопасности + ссылка на навык; всё остальное в `SKILL.md`.

---

## 2.4 Реестр операций (discoverability)

Агент не должен угадывать возможности — он должен их **обнаруживать**. Три уровня самодокументирования ([Justin Poehnelt](https://justin.poehnelt.com/posts/rewrite-your-cli-for-ai-agents/), [agentsurface](https://agentsurface.dev/docs/cli-design)):

1. **`--help` на каждой подкоманде** — человекочитаемо, всегда есть.
2. **`imapmig describe --json` (алиас `--list-operations`)** — машиночитаемый каталог операций: имя, описание, аргументы (тип, обязательность, дефолт), уровень опасности, требуется ли `--apply`/`--confirm`, коды возврата. Это даёт агенту «интроспекцию» без парсинга текста `--help`.
3. **`schema_version`** в каждом JSON-выводе — контракт совместимости.

Пример фрагмента `describe --json`:

```json
{"schema_version": "1.0", "operations": [
  {"name": "cleanup", "summary": "Двухфазная чистка по правилам",
   "destructive": true, "dry_run_default": true,
   "requires": ["--apply", "--confirm DELETE"],
   "safety": {"max_delete_flag": "--max-delete", "backup_hint": "imapmig export"},
   "args": [
     {"name": "--folder", "type": "string", "required": true},
     {"name": "--older-than-years", "type": "int", "required": false, "default": null},
     {"name": "--with-attachments", "type": "bool", "default": false}],
   "exit_codes": {"0":"ok","3":"validation","4":"auth","5":"confirm_required","6":"limit_exceeded"}}
]}
```

По этому JSON агент может сам построить безопасный вызов и заранее знать, что операция деструктивна и требует подтверждения (поле `destructive`/`requires`), даже не читая `SKILL.md`.

---

## 2.5 Будущее (кратко): MCP-сервер поверх той же библиотеки

Поскольку операции живут в переиспользуемой библиотеке, поверх неё позже можно поднять MCP-сервер, экспонирующий те же операции как MCP-tools. Официальный [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`pip install mcp`) с декораторным API (FastMCP: `@mcp.tool()` авто-генерирует схему и валидацию из сигнатуры функции) делает это тонкой обёрткой.

Статус SDK (на июль 2026): стабильная линия — **v1.x** (`mcp` на [PyPI](https://pypi.org/project/mcp/)); **v2 — pre-release**, в v2 `FastMCP` переименован в `MCPServer`, стабильный релиз v2 нацелен на 2026-07-27 вместе с релизом спецификации ([releases](https://github.com/modelcontextprotocol/python-sdk/releases)). Для продакшна сейчас — v1.x.

| Критерий | CLI + Skill | MCP-сервер |
|----------|-------------|------------|
| Работает в Claude Code сегодня | да, из коробки | да, но нужна настройка сервера |
| Работает вне агента (человек, cron, CI) | да | нет (нужен MCP-клиент) |
| Обнаружение операций | `describe --json`, `--help` | нативно (список tools/schema) |
| Стриминг прогресса | stderr | progress notifications |
| Стоимость поддержки | низкая | средняя (транспорт, сессии, авторизация) |
| Кроссплатформенный standalone-бинарник | да | сложнее |

**Оценка**: CLI покрывает целевой сценарий полностью и без лишних зависимостей, а заодно годится для людей, cron и CI. MCP — приятный «второй фасад» для более глубокой интеграции (стриминг прогресса как notifications, нативная интроспекция tools), но это дополнение, а не замена. **Рекомендация**: делать CLI первичным контрактом; MCP-сервер отложить и реализовать как тонкую обёртку над той же библиотекой, когда появится спрос; ориентироваться на стабильную линию SDK. Это соответствует решению владельца («MCP — будущая опция, кратко»).

---

## 2.6 Guardrails: как не дать агенту случайно удалить письма

Деструктив — единственная по-настоящему опасная зона. Защита строится слоями, чтобы ни одна одиночная ошибка агента не приводила к потере писем.

1. **Dry-run по умолчанию, apply — только явно.** `cleanup`/`migrate --delete` без `--apply` строят план (CSV/JSON) и выходят с кодом 5. Это уже заложено в прототипе — фиксируем как незыблемый контракт.
2. **Двухфазность план → подтверждение.** Реальное удаление требует `--apply --confirm DELETE` (магическое слово, а не просто `-y`) — уже есть. Агент обязан сначала показать пользователю сводку плана.
3. **Жёсткий лимит `--max-delete N`.** Если кандидатов больше N — операция **прерывается до любых изменений** с кодом 6. Защищает от «правило зацепило пол-ящика». Разумно иметь и консервативный дефолт (например, отказ при удалении >X% папки без явного `--force`).
4. **Бэкап/экспорт перед удалением.** Команда `imapmig export --folder Sent` выгружает папку в `mbox`/`Maildir` до чистки. `SKILL.md` предписывает агенту предлагать экспорт перед `--apply`.
5. **UID EXPUNGE, а не EXPUNGE, с откатом.** Удалять помеченные по UID пачками и откатывать при сбое (уже реализовано) — не задевает письма, помеченные `Deleted` другой сессией.
6. **Allowlist/denylist папок.** Критичные папки (например `Inbox`, `Archive`) нельзя чистить без явного указания; `--folder` обязателен, дефолтной «удали всё» не существует.
7. **Append-only журнал операций.** Каждый `--apply` пишет JSONL-запись (что, сколько, какие UID/Message-ID, время) в аудит-лог — постфактум-восстановимость и трассируемость действий агента.
8. **Неинтерактивность = безопасность.** При `--json`/не-TTY CLI не «додумывает» подтверждение, а падает с кодом 5. Агент физически не может «случайно нажать yes».
9. **Guardrails на уровне навыка.** В `SKILL.md`: деструктивные рецепты требуют показать план и получить явное согласие пользователя; при желании — `disable-model-invocation: true` на отдельном навыке «удаление», чтобы Claude не запускал его автономно, только по прямой команде `/`-вызовом.

Итог: чтобы письма реально удалились, должны совпасть **пять** независимых условий — `--apply`, `--confirm DELETE`, `--folder` явно, лимит не превышен, план показан пользователю. Ни одно из них агент не может обойти молча.

---

## 2.7 Сводные рекомендации

- Единый бинарник `imapmig` с подкомандами-глаголами; stdout=данные, stderr=прогресс; `--json`/`--ndjson`; фиксированный словарь exit codes с отдельным кодом 5 «нужно подтверждение».
- Креды: `password_command` (мост к системному keychain) как основной путь, stdin/файл `0600` как альтернативы; **никогда** argv; редакция в логах; агент не печатает секрет.
- `SKILL.md` в `.claude/skills/imapmig/` с рецептами (перенос / аудит перед чисткой / безопасная чистка Sent) и `reference/`; короткий `CLAUDE.md` с правилами безопасности.
- `describe --json` как реестр операций для интроспекции агентом.
- MCP — отложенная тонкая обёртка над той же библиотекой на стабильной линии SDK.
- Guardrails слоями: dry-run по умолчанию, `--apply --confirm DELETE`, `--max-delete`, экспорт-бэкап, allowlist папок, аудит-журнал.

---

## Источники

- [Claude Code Docs — Extend Claude with skills](https://code.claude.com/docs/en/skills)
- [Anthropic Engineering — Equipping agents with Agent Skills](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills)
- [Agent Skills open standard — agentskills.io](https://agentskills.io)
- [arcjet — Designing a CLI for AI agents](https://blog.arcjet.com/designing-a-cli-for-ai-agents/)
- [Speakeasy — Making your CLI agent-friendly](https://www.speakeasy.com/blog/engineering-agent-friendly-cli)
- [Gibil — Designing CLIs for AI Agents: the --json pattern](https://www.gibil.dev/blog/cli-json-pattern)
- [Justin Poehnelt — You Need to Rewrite Your CLI for AI Agents](https://justin.poehnelt.com/posts/rewrite-your-cli-for-ai-agents/)
- [agentsurface — CLI Design](https://agentsurface.dev/docs/cli-design)
- [archit15singh — Designing CLI Tools for AI Agents](https://archit15singh.github.io/posts/2026-02-28-designing-cli-tools-for-ai-agents/)
- [smallstep — How to Handle Secrets on the Command Line](https://smallstep.com/blog/command-line-secrets/)
- [GitGuardian — Secrets at the Command Line](https://blog.gitguardian.com/secrets-at-the-command-line/)
- [git-scm — Credential helpers](https://git-scm.com/doc/credential-helpers)
- [MCP Python SDK — GitHub](https://github.com/modelcontextprotocol/python-sdk) · [PyPI](https://pypi.org/project/mcp/) · [Releases](https://github.com/modelcontextprotocol/python-sdk/releases)
