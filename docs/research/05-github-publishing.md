# Раздел 5 — Оформление и публикация на GitHub (открытый проект)

Проект работает с почтовыми учётными данными и умеет **удалять письма**, а отчёты `imap_audit` содержат адреса реальных людей. Поэтому оформление репозитория здесь — не косметика: `SECURITY.md`, `.gitignore` для CSV и запрет коммита кредов идут в один ряд с CI и PyPI. Ниже — актуальные (2025–2026) практики и явные рекомендации под этот проект.

---

## 1. Структура репозитория (src-layout)

**Рекомендация: src-layout.** Он гарантирует, что тесты идут против *установленного* пакета, а не против файлов в рабочей директории — это ловит ошибки упаковки (забытый модуль, неверный `package-data`), которые при flat-layout не видны до жалобы пользователя ([packaging.python.org: src vs flat](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/), [pyOpenSci](https://www.pyopensci.org/python-package-guide/package-structure-code/python-package-structure.html)). Hatchling и uv_build автоопределяют `src/` без конфигурации ([RealPython](https://realpython.com/ref/best-practices/project-layout/)).

Здесь src-layout решает и вашу конкретную боль: `utf7_encode/decode` и конфиг-словари сейчас **продублированы в 4 файлах** — в пакете они становятся одним модулем (`utf7.py`, `config.py`), а 4 скрипта превращаются в подкоманды.

```
imap-migrate/
├── src/
│   └── imap_migrate/
│       ├── __init__.py
│       ├── __main__.py            # python -m imap_migrate
│       ├── cli.py                 # единый вход, подкоманды migrate/audit/cleanup/size
│       ├── config.py              # креды из env/keyring/файла — НЕ константы в коде
│       ├── utf7.py                # общий modified UTF-7 (был в каждом скрипте)
│       ├── imap_client.py         # _MAXLINE, коннект, обёртки
│       ├── backends/              # задел под Gmail API / POP3 / mbox / EWS
│       │   ├── base.py            # Protocol/ABC Backend
│       │   └── imap.py
│       └── commands/
│           ├── migrate.py
│           ├── audit.py
│           ├── cleanup.py
│           └── size.py
├── tests/
│   ├── conftest.py
│   ├── test_utf7.py               # чистый unit — легко, детерминировано
│   └── test_imap_backend.py       # против GreenMail/Dovecot в Docker
├── docs/                          # mkdocs
│   ├── index.md
│   ├── quickstart.md
│   ├── cli/{migrate,audit,cleanup,size}.md
│   └── security.md
├── examples/
│   └── migrate.env.example        # шаблон конфигурации, без реальных кредов
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                 # lint + type + tests (матрица)
│   │   ├── release-please.yml     # PR релиза + тег
│   │   └── release.yml            # по тегу: PyPI + бинарники в Release
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.yml
│   │   ├── feature_request.yml
│   │   └── config.yml
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── dependabot.yml
├── pyproject.toml
├── README.md
├── LICENSE
├── CHANGELOG.md                   # генерируется автоматически
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── .gitignore
├── .editorconfig
├── .pre-commit-config.yaml
└── mkdocs.yml
```

**Про имя.** Дистрибутив на PyPI и репозиторий стоит назвать нейтральнее (`mailmigrate` / `mbxmover`), т.к. по принятым решениям позже будут бэкенды помимо IMAP. Но это отдельный вопрос — вынес в open questions.

---

## 2. Лицензия: MIT vs Apache-2.0 vs BSD-3

| Критерий | MIT | Apache-2.0 | BSD-3-Clause |
|---|---|---|---|
| Тип | permissive | permissive | permissive |
| Явный патентный грант | нет | **да** (contributor → user) | нет (лишь «по implication», объём неясен) |
| Защита от патентного троллинга контрибьютора | нет | **да** (patent retaliation) | нет |
| Требование NOTICE / список изменений | нет | да (NOTICE, значимые правки) | нет |
| Защита имени/бренда | нет | да (нет права на trademark) | да (пункт 3: имя не для рекламы) |
| Объём/читаемость | ~170 слов, тривиально | длиннее, «юридический» | короткий |
| Совместимость с GPLv3 | да | да | да |
| Узнаваемость у контрибьюторов | максимальная | очень высокая | высокая |

Источники: [FOSSA: BSD-3](https://fossa.com/blog/open-source-software-licenses-101-bsd-3-clause-license/), [сравнение лицензий 2026](https://dev.to/juanisidoro/open-source-licenses-which-one-should-you-pick-mit-gpl-apache-agpl-and-more-2026-guide-p90), [credativ](https://www.credativ.de/en/blog/credativ-inside/understanding-open-source-licenses-gpl-mit-apache-compared/).

**Рекомендация: Apache-2.0.** Обоснование под проект:

- **Явный патентный грант + patent retaliation.** Для утилиты, которую будут встраивать в корпоративные миграционные пайплайны, это снимает главный юридический риск permissive-лицензий: контрибьютор не сможет потом предъявить патент на внесённый код. MIT об этом молчит, BSD-3 даёт грант лишь «по подразумеванию» с неясным объёмом.
- **Корпоративное принятие.** Многие компании имеют политику «Apache-2.0 разрешён по умолчанию, MIT/BSD — на ревью юриста именно из-за отсутствия patent-clause». Для инструмента, который админы тащат в организации, это расширяет аудиторию.
- **Задел под бинарники и вендоринг.** NOTICE-механика чище описывает атрибуцию при распространении standalone-бинарников.

Компромисс: единственный минус — многословность и требование хранить NOTICE. Для one-file утилиты это несущественно. Если приоритет — «максимально просто и как у всех», берите **MIT**; функционально для почтовой утилиты риск-разница мала, но при равных усилиях Apache-2.0 строго доминирует MIT по защите. BSD-3 не имеет причин побеждать ни одну из двух в этом кейсе.

---

## 3. README — каркас разделов

Идеальный README для CLI-утилиты (порядок = порядок чтения новым пользователем):

```markdown
# imap-migrate
Одна строка: перенос / аудит / чистка IMAP-ящиков. Только stdlib-совместимо, кроссплатформенно.

[badges: PyPI version | Python versions | CI | codecov | License Apache-2.0 | docs]

## Возможности
- migrate — перенос всех папок SRC→DST, дедуп по Message-ID, идемпотентно, флаги+INTERNALDATE
- audit — read-only CSV-отчёты (senders/domains/lists/subjects/bulk)
- cleanup — двухфазная чистка (план → --apply --confirm DELETE)
- size — размер ящика по папкам

## Установка
- pip / pipx / uv tool install
- Готовые бинарники (Releases): Windows .exe, macOS, Linux — без Python

## Быстрый старт (Quickstart)
Минимальный рабочий пример: настройка кредов через env + одна команда migrate --dry-run.

## Использование (примеры CLI)
Копипастимые команды на каждую подкоманду, обязательно с --dry-run первым.

## ⚠️ Безопасность и удаление данных
- креды: env / keyring / файл вне git — НИКОГДА в командной строке (попадает в history/ps)
- app-password вместо основного, где возможно (Gmail/Yandex/…)
- cleanup удаляет письма: сначала план, удаление только с --apply --confirm DELETE
- CSV-отчёты содержат адреса → не коммитить, см. .gitignore
- ссылка на SECURITY.md

## Как это работает (кратко)
дедуп, идемпотентность, UID-based expunge с откатом — 3-4 предложения.

## Документация
ссылка на mkdocs-сайт.

## Вклад / Лицензия / Благодарности
ссылки на CONTRIBUTING, CODE_OF_CONDUCT, Apache-2.0.
```

Принципы 2025: badges вверху, quickstart выше подробностей, «безопасность» — отдельный видимый блок (для этого проекта критично, не прятать в docs). Бинарники в установке наравне с pip.

---

## 4. Обязательные файлы

| Файл | Назначение | Рекомендация для проекта |
|---|---|---|
| `LICENSE` | текст лицензии | Apache-2.0 (+ опц. `NOTICE`) |
| `README.md` | точка входа | каркас из §3 |
| `CONTRIBUTING.md` | как собрать, стиль, Conventional Commits, как гонять тесты против Docker-IMAP | обязательно описать локальный dev-setup (`uv sync`, `pre-commit install`) |
| `CODE_OF_CONDUCT.md` | нормы общения | [Contributor Covenant 2.1](https://www.contributor-covenant.org/) — стандарт де-факто |
| `SECURITY.md` | как репортить уязвимости | **особый вес**, см. ниже |
| `CHANGELOG.md` | история версий | генерируется release-please (Keep a Changelog) |
| `.gitignore` | мусор + **секреты + CSV** | Python-шаблон + `*.csv`, `*.env`, `.env*`, `keep_sent.txt`-подобные |
| `.editorconfig` | единый стиль отступов/EOL | базовый (utf-8, LF, 4 пробела, trim trailing ws) |

**`SECURITY.md` — минимум для этого проекта:**

- Включить **GitHub Private Vulnerability Reporting** (Settings → Security) — приватный инбокс + возможность выпускать GitHub Security Advisory ([GitHub Docs](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability)).
- Указать: контакт/канал, ожидаемый срок ответа (напр. ack ≤72ч), поддерживаемые версии, политику координированного раскрытия ([GitHub blog: CVD](https://github.blog/security/vulnerability-research/coordinated-vulnerability-disclosure-cvd-open-source-projects/)).
- Специфика инструмента, которую стоит явно проговорить в SECURITY.md/README: **никогда не передавать пароль позиционным аргументом** (утечка в shell history и `ps`); рекомендация app-password; предупреждение, что CSV-отчёты — это персональные данные (адреса) и их нельзя коммитить/шарить.

**`.gitignore` — критичные строки (сверх стандартного Python-шаблона):**

```gitignore
# секреты
.env
.env.*
*.env
secrets.*
# отчёты аудита содержат email-адреса — не коммитить
*.csv
audit_*/
reports/
```

---

## 5. CI/CD на GitHub Actions

Стек 2025–2026 консолидировался: **Ruff** (линт + формат, заменяет flake8/black/isort), **mypy** (типы), **pytest** (тесты), всё запускается ещё и в pre-commit ([Ruff integrations](https://docs.astral.sh/ruff/integrations/), [ruff-pre-commit](https://github.com/astral-sh/ruff-pre-commit)).

**`ci.yml` — линт/типы отдельно (быстро, 1 раз), тесты матрицей:**

```yaml
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: astral-sh/setup-uv@v6
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run mypy src

  test:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest, macos-latest]
        python: ["3.10", "3.11", "3.12", "3.13", "3.14"]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v5
      - uses: astral-sh/setup-uv@v6
        with:
          python-version: ${{ matrix.python }}
      - run: uv run pytest --cov
```

Замечания:
- **Матрица ОС × Python** — по требованию кроссплатформенности (Windows/macOS/Linux). Диапазон 3.10–3.14: Python 3.9 достиг EOL в октябре 2025, 3.14 — текущий stable. `requires-python = ">=3.10"`.
- **Порядок в pre-commit:** `ruff --fix` строго перед `ruff format` ([README ruff-pre-commit](https://github.com/astral-sh/ruff-pre-commit/blob/main/README.md)).
- **Тип-чекер.** mypy — безопасный дефолт. Как быстрый локальный вариант можно поглядывать на **Astral `ty`** (в бете, стабилизация в 2026, в 10–60× быстрее mypy), но для CI пока держать mypy: `ty` ещё догоняет спецификацию typing ([Astral: ty](https://astral.sh/blog/ty), [docs.astral.sh/ty](https://docs.astral.sh/ty/)). Плагины mypy проекту не нужны (нет Django/Pydantic), так что переход на `ty` позже будет дешёвым.

**Сборка бинарников** (см. §ниже) и **авто-релиз** — отдельными workflow, триггер по тегу `v*`.

---

## 6. Публикация в PyPI (Trusted Publishing, OIDC)

**Рекомендация: Trusted Publishing через OIDC — без токенов и секретов.** PyPI обменивает короткоживущий OIDC-токен GitHub на 15-минутный API-токен; никаких `PYPI_API_TOKEN` в secrets ([PyPI: Trusted Publishers](https://docs.pypi.org/trusted-publishers/), [packaging.python.org](https://packaging.python.org/en/latest/guides/publishing-package-distribution-releases-using-github-actions-ci-cd-workflows/)).

Настройка:
1. На PyPI (и заранее на **TestPyPI**) в проекте добавить Trusted Publisher: репозиторий + имя workflow + GitHub Environment (напр. `pypi`).
2. Workflow с `permissions: id-token: write`, публикация через [`pypa/gh-action-pypi-publish`](https://github.com/pypa/gh-action-pypi-publish) или `uv publish`.
3. Сборка sdist+wheel отдельным job'ом, публикация — отдельным (атомарность, можно проверить артефакты до заливки).
4. **PEP 740 attestations** генерируются автоматически при Trusted Publishing (Sigstore) — включены по умолчанию.

```yaml
# release.yml (фрагмент), триггер: push tag v*
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: astral-sh/setup-uv@v6
      - run: uv build            # sdist + wheel в dist/
      - uses: actions/upload-artifact@v4
        with: { name: dist, path: dist/ }

  publish:
    needs: build
    runs-on: ubuntu-latest
    environment: pypi
    permissions:
      id-token: write            # ОБЯЗАТЕЛЬНО для OIDC
    steps:
      - uses: actions/download-artifact@v4
        with: { name: dist, path: dist/ }
      - uses: pypa/gh-action-pypi-publish@release/v1
```

**Build backend.** Дефолт — **Hatchling** (зрелый, автоопределяет src-layout). Актуальная альтернатива 2026 — **`uv_build`** (production-stable с июня 2026, 10–35× быстрее setuptools/flit, тоже автоопределяет src/flat) ([uv build backend](https://byteiota.com/uv-build-backend-stable-python-packaging/), [uv docs: packaging](https://docs.astral.sh/uv/guides/package/)). Т.к. проект и так тяготеет к `uv` для dev/CI, `uv_build` — разумный выбор ради единого инструмента; Hatchling — если хочется backend, независимый от установщика.

⚠️ Подводный камень `uv publish`: без `id-token: write` он молча падает в **неаутентифицированную** заливку, которую PyPI отклоняет — легко потерять время.

**TestPyPI** — обязательный прогон перед первым реальным релизом: отдельный Trusted Publisher, публикация на тег-preview (`v*rc*`) или ручной `workflow_dispatch`.

---

## 7. Версионирование и релизы

- **SemVer** + **Conventional Commits** (`feat:`, `fix:`, `feat!:`/`BREAKING CHANGE`).
- **Рекомендация: `release-please`** (Google) для автоматизации ([googleapis/release-please](https://github.com/googleapis/release-please)). Он парсит Conventional Commits, ведёт «Release PR», который держит в актуальном состоянии `CHANGELOG.md` и bump версии; **merge этого PR = тег `vX.Y.Z`**, который дальше триггерит §6 (PyPI) и §8 (бинарники). Ноль ручных фрагментов, ноль ручного changelog.

| Критерий | release-please | towncrier |
|---|---|---|
| Источник changelog | сообщения коммитов | отдельные news-фрагменты на каждый PR |
| Ручная работа на PR | нет | да (файл-фрагмент) |
| Bump версии + тег | автоматически (merge Release PR) | нет (только changelog) |
| Контроль формулировок для юзера | средний (зависит от commit-дисциплины) | высокий (пишешь текст осознанно) |
| Порог входа | низкий | средний |

Источники: [release-please-action](https://github.com/googleapis/release-please-action), [towncrier @ Lincoln Loop](https://lincolnloop.com/blog/automate-your-changelogs-with-towncrier/).

Для утилиты с 1–2 мейнтейнерами `release-please` даёт максимум автоматизации при минимуме дисциплины. `towncrier` оправдан, когда важен вылизанный человеческий changelog и вас несколько контрибьюторов, готовых писать фрагменты — сейчас избыточно.

- **GitHub Releases** формирует release-please; в тот же релиз job из §8 доливает бинарники как assets (`gh release upload`).

---

## 8. Standalone-бинарники (кроссплатформенно)

По принятому решению нужны бинарники под все 3 ОС. Т.к. кросс-компиляции у Python-упаковщиков нет — **строим на матрице раннеров** (каждая ОС собирает свой бинарник) ([sparxeng](https://sparxeng.com/blog/software/python-standalone-executable-generators-pyinstaller-nuitka-cx-freeze)).

| Критерий | PyInstaller | Nuitka |
|---|---|---|
| Подход | бандл интерпретатора + зависимостей | транспиляция в C → нативный бинарник |
| Скорость сборки | быстро | медленно (компиляция) |
| Размер (пример CLI) | ~94 MB | ~58 MB |
| Рантайм-скорость | базовая | выше (компилирован) |
| Простота/надёжность кроссплатформенно | максимальная, промышленный дефолт | сложнее (тулчейн C) |

Источники: [x321.org empirical](https://x321.org/empirical-pyinstaller-vs-nuitka-vs-cx_freeze/), [AhmedSyntax 2026](https://ahmedsyntax.com/2026-comparison-pyinstaller-vs-cx-freeze-vs-nui/).

**Рекомендация: PyInstaller** (`--onefile`). Это CLI без тяжёлых вычислений — рантайм-выигрыш Nuitka нерелевантен, а простота и предсказуемость кроссплатформенной сборки важнее. Матрица: `ubuntu-latest`, `windows-latest`, `macos-latest` (Apple Silicon) + при необходимости `macos-13` (Intel x86_64).

⚠️ Реалии подписи (вынести в open questions/док): без code-signing Windows покажет **SmartScreen**, а macOS — Gatekeeper («приложение от неустановленного разработчика»). Для v0.1 допустимо выпускать неподписанные бинарники с инструкцией в README; Apple-notarization и Windows-cert — платные и на потом.

---

## 9. Документация

| Критерий | MkDocs + Material | Sphinx | Read the Docs (хостинг) |
|---|---|---|---|
| Формат | Markdown | reStructuredText (+ MyST для MD) | хостит любой из двух |
| Автодок из docstrings | через плагины (mkdocstrings) | нативный autodoc (сильнее) | — |
| Вид «из коробки» | отличный | требует темы | — |
| Порог входа | низкий | выше | низкий |
| Идеален для | приложения, CLI, гайды | библиотеки с большим API-reference | публикация обоих |

Источники: [Sphinx vs MkDocs 2026](https://docsio.co/blog/sphinx-vs-mkdocs), [pythonsnacks](https://www.pythonsnacks.com/p/python-documentation-generator).

**Рекомендация: MkDocs + Material.** Проект — это прежде всего **CLI-инструмент и гайды по безопасной миграции/чистке**, а не библиотека с обширным публичным API. Markdown-first + отличная тема из коробки + быстрый `mkdocs serve` = минимум трения. Публиковать через **GitHub Pages** (workflow на push в main) — RTD не обязателен, но остаётся опцией.

⚠️ Замечание 2026: ядро MkDocs замедлилось в развитии, у Material for MkDocs появились community-форки (напр. MaterialX) — при выборе плагинов проверяйте, на какой форк они таргетятся ([gautamkhorana](https://gautamkhorana.com/static-site-generators/compare/mkdocs-vs-sphinx/)). Для базового набора (Material + mkdocstrings) риск невелик.

Если позже API станет публичным и большим (бэкенды как библиотека) — можно добавить autodoc через `mkdocstrings`, не переезжая на Sphinx.

---

## 10. Прочее: pre-commit, Dependabot, безопасность

- **pre-commit** (`.pre-commit-config.yaml`): `ruff` (check `--fix`) → `ruff-format` → mypy → базовые хуки (`end-of-file-fixer`, `trailing-whitespace`, `check-added-large-files`, `check-yaml`). Плюс **`detect-private-key` / `gitleaks`** — критично для проекта с кредами. В CONTRIBUTING: `pre-commit install` обязательным шагом. Ту же конфигурацию дёргать в CI.
- **Dependabot** (`.github/dependabot.yml`): экосистемы `github-actions` (обновление pinned-версий экшенов) и `pip`/`uv` (dev-зависимости). Рантайм-зависимостей у проекта почти нет (stdlib) — основная польза в обновлении экшенов.
- **Секреты и приватность (сводно):**
  - креды **не** в коде (сейчас — константы в начале файлов) → env/keyring/файл вне git;
  - `.gitignore` для `*.env`, `*.csv`, отчётов (§4);
  - `gitleaks`/`detect-private-key` в pre-commit и CI;
  - GitHub **Private Vulnerability Reporting** включён;
  - можно добавить [OpenSSF Scorecard](https://github.com/ossf/scorecard) и **Dependency Review Action** позже — приятный сигнал доверия, но не для v0.1.
- **Бейджи README:** PyPI version, поддерживаемые Python, CI status, coverage, License, docs (, позже — OpenSSF Best Practices).

---

## Чек-лист: минимум для первого публичного релиза v0.1

Оформление и лицензия:
- [ ] Рефакторинг 4 скриптов в `src/imap_migrate/` (общий `utf7.py`, `config.py`, единый `cli.py`), креды убраны из кода
- [ ] `LICENSE` — Apache-2.0
- [ ] `README.md` по каркасу (badges, quickstart, установка pip+бинарники, блок «Безопасность»)
- [ ] `SECURITY.md` + включён Private Vulnerability Reporting
- [ ] `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1)
- [ ] `.gitignore` (Python + `*.env` + `*.csv`), `.editorconfig`

Качество и CI:
- [ ] `pyproject.toml` (build backend Hatchling или uv_build), `requires-python = ">=3.10"`
- [ ] Ruff (check+format) настроен, `.pre-commit-config.yaml` с `gitleaks`/`detect-private-key`
- [ ] mypy проходит на `src`
- [ ] Хотя бы unit-тесты `utf7` (+ по возможности IMAP против GreenMail/Dovecot)
- [ ] `ci.yml`: lint/type + матрица ОС×Python (3.10–3.14), зелёный

Релиз и публикация:
- [ ] Trusted Publisher настроен на **TestPyPI** и **PyPI** (Environment `pypi`)
- [ ] Прогон публикации на TestPyPI успешен
- [ ] `release.yml`: build (sdist+wheel) → publish с `id-token: write`
- [ ] Сборка бинарников PyInstaller на 3 ОС, доливка в GitHub Release; в README — про неподписанность (SmartScreen/Gatekeeper)
- [ ] `release-please.yml` подключён, Conventional Commits в CONTRIBUTING, `CHANGELOG.md` генерируется
- [ ] Docs (MkDocs Material) собираются и публикуются на GitHub Pages
- [ ] Dependabot (`github-actions` + pip/uv)
- [ ] Тег `v0.1.0` → PyPI-релиз + GitHub Release с бинарниками
