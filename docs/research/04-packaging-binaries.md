# Раздел 4. Кроссплатформенность и упаковка в бинарники

Дистрибуция принята как **PyPI-пакет + standalone-бинарники** под Windows / macOS / Linux (x86_64 и arm64). Ниже — выбор инструментов упаковки CLI, GUI-инсталляторов, схема подписи/нотаризации, эскиз CI-матрицы, увязка Python-бэкенда с sidecar-подходом и управление секретами. Данные сверены на состояние mid-2026.

Базовый факт, который определяет всю CI-стратегию: **ни PyInstaller, ни Nuitka не умеют кросс-компиляцию между ОС** — Windows-бинарник собирается только на Windows, macOS — на macOS, Linux — на Linux, потому что внутрь кладётся нативный интерпретатор/рантайм ([PyInstaller и Nuitka: кросс-компиляция не поддерживается](https://crushingcode.nisrulz.com/blog/cross-compilation-adventures/cross-compilation-adventures-python/)). Значит, единственный вменяемый путь — матрица GitHub Actions с нативными раннерами под каждую пару ОС×арх.

---

## 1. Упаковка CLI в один бинарник

Наш CLI — чистый stdlib (`imaplib`), без нативных зависимостей и без тяжёлого дерева пакетов. Это упрощает всё: любой упаковщик справится, разница — в размере, старте, ложных срабатываниях антивирусов и трудозатратах.

### Кандидаты и их суть

- **PyInstaller** — кладёт интерпретатор + байткод + зависимости в один self-extracting exe (`--onefile`) или в папку (`--onedir`). Самый зрелый и распространённый. Версия 6.x, активно развивается ([pythonguis: AV и PyInstaller](https://www.pythonguis.com/faq/problems-with-antivirus-software-and-pyinstaller/)).
- **Nuitka** — транслирует Python в C и компилирует нативным компилятором в настоящий бинарник. Режимы `--mode=standalone` / `--mode=onefile` / `--mode=app` (app = `.app` на macOS, onefile на остальных) ([Nuitka 2.5 release](https://nuitka.net/posts/nuitka-release-25.html)). Ядро — Apache-2.0; есть платный [Nuitka Commercial](https://nuitka.net/doc/commercial.html) для доп. функций (шифрование данных, embedding), но для нас он не нужен.
- **PyApp** ([ofek/pyapp](https://github.com/ofek/pyapp)) — Rust-обёртка, которая на **первом запуске** докачивает standalone-Python (через `uv`/pip) и ставит приложение. Бинарник крошечный, но нужен интернет на первом старте и Rust-toolchain для сборки. Идейный наследник заброшенного PyOxidizer.
- **shiv / PEX** — упаковывают код + зависимости в один zipapp, но **интерпретатор внутрь не кладут**: на целевой машине обязан быть совместимый Python ([shiv docs](https://shiv.readthedocs.io/), [сравнение PEX/PyOxidizer/PyInstaller](https://oriolrius.cat/2024/10/25/comparing-python-executable-packaging-tools-pex-pyoxidizer-and-pyinstaller/)). Для «пользователь без Python» — не подходят.
- **Briefcase** — про GUI-приложения и инсталляторы (см. §2), не про голый CLI-бинарник.
- **PyOxidizer** — **мёртв**. Последние релизы отсутствуют больше года, автор ещё в марте 2024 официально свернул развитие; проекты вроде Anki уже ищут замену ([Snyk: статус Inactive](https://snyk.io/advisor/python/pyoxidizer), [Anki #3081: PyOxidizer abandoned](https://github.com/ankitects/anki/issues/3081)). **Не использовать.**

### Про антивирусные ложные срабатывания на Windows

Это главный практический риск standalone-бинарников. PyInstaller страдает сильнее: его bootloader — один и тот же предсобранный бинарник у всех пользователей мира, антивирусы его «запомнили», плюс сжатие onefile похоже на упаковщики малвари ([issue #6754](https://github.com/pyinstaller/pyinstaller/issues/6754), [CodersLegacy: решения](https://coderslegacy.com/pyinstaller-exe-detected-as-virus-solutions/)). Nuitka даёт настоящий скомпилированный бинарник и ловит FP заметно реже ([DEV: переход с PyInstaller на Nuitka из-за FP](https://dev.to/weisshufer/from-pyinstaller-to-nuitka-convert-python-to-exe-without-false-positives-19jf)).

Важно: **радикальное лечение FP — не выбор упаковщика, а подпись бинарника** (Authenticode / Azure Artifact Signing, см. §3). Подписанный exe с накопленной репутацией перестаёт триггерить SmartScreen и большинство AV. Второй по эффективности приём для PyInstaller — самому пересобрать bootloader и/или использовать `--onedir` вместо `--onefile`.

### Сравнение

| Критерий | PyInstaller | Nuitka | PyApp | shiv / PEX |
|---|---|---|---|---|
| Интерпретатор внутри | Да | Да | Докачивает на 1-м запуске | **Нет** (нужен Python на машине) |
| Размер (наш stdlib-CLI) | ~8–15 МБ | ~10–20 МБ | ~КБ + загрузка рантайма | ~КБ (без Python) |
| Старт | Медленнее (распаковка onefile) | Быстрый (нативный) | Быстрый после бутстрапа | Средний |
| AV FP на Windows | Выше | **Ниже** | Низкий | Низкий |
| Нужен C/Rust-компилятор | Нет | Да (C) | Да (Rust) | Нет |
| Скорость сборки | Быстро | **Медленно** | Средне | Быстро |
| Зрелость / поддержка | Максимальная | Высокая | Молодой, активный | Нишевая |
| Оффлайн-первый-запуск | Да | Да | **Нет** | Да |
| Сложность | Низкая | Средняя | Средняя | Низкая |

### Рекомендация (CLI)

**Базовый упаковщик — PyInstaller `--onefile`.** Причины: зрелость, минимум трений в CI, оффлайн-старт, у нас нет нативных зависимостей — то есть все слабые места PyInstaller (старт, размер) на нашем крошечном приложении несущественны. Проблему AV FP закрываем подписью (§3), а не сменой инструмента.

**Nuitka — как альтернативная сборка**, если по факту пойдут жалобы на антивирусы Windows: её компилированный вывод даёт меньше FP. Можно выпускать оба варианта или переключиться на Nuitka для Windows-артефакта. Компромисс — заметно более медленная сборка и нужен C-компилятор на раннере.

**PyApp** держим в уме для будущего Homebrew/scoop-подобного канала (когда захочется авто-обновлений и микроскопического бинарника), но для «запустил и работает без интернета» он хуже.

**shiv/PEX и PyOxidizer — не берём** (первые требуют Python на машине, второй мёртв).

---

## 2. Упаковка GUI под каждую ОС

Форматы, которые ждут пользователи на каждой платформе:

| ОС | Ожидаемые форматы |
|---|---|
| macOS | `.app` внутри `.dmg` (или `.pkg`) |
| Windows | `.msi` или `.exe`-инсталлятор (NSIS/WiX) |
| Linux | AppImage (портативно), `.deb`/`.rpm` (нативные пакеты), Flatpak (стор Flathub) |

Инструмент упаковки зависит от выбранного GUI-стека (детально — в разделе про GUI, здесь только увязка):

- **Если GUI на Tauri** — у Tauri свой бандлер: на Windows `.exe` (NSIS) и `.msi` (WiX), на macOS `.app`/`.dmg`, на Linux AppImage/`.deb`/`.rpm` (Flatpak — вручную). Инсталляторы Tauri крошечные (~2.5 МБ против ~85 МБ у Electron), т.к. используется системный WebView ([Tauri vs Electron: размеры](https://www.gethopp.app/blog/tauri-vs-electron)). Замечание: на Windows Tauri официально даёт только `.exe`/`.msi`.
- **Если GUI на Electron** — `electron-builder`/Electron Forge собирают NSIS/`.msi`, `.dmg`, AppImage/`.deb`/`.rpm` из коробки, но артефакты тяжёлые (80–150 МБ, внутри Chromium).
- **Если GUI на Python-тулките (Toga/Qt/…)** — тогда естественен **Briefcase** от BeeWare: из одного проекта делает `.app`→`.dmg`/`.pkg` (macOS), `.msi`/zip (Windows), `.deb`/`.rpm`/AppImage/Flatpak (Linux) ([Briefcase platforms](https://briefcase.beeware.org/en/stable/reference/platforms/macOS/)), активно поддерживается (релизы 0.3.24–0.3.25, ноябрь 2025 — [release history](https://briefcase.beeware.org/en/v0.3.25/about/releases.html)).

Отдельно ценная фича Briefcase 0.3.24+: **упаковка «внешних» приложений** — можно собрать бинарник любым другим инструментом (тем же PyInstaller/Tauri), а Briefcase использовать только чтобы завернуть его в подписанный и нотаризованный `.dmg`/`.msi`/пакет ([External apps](https://briefcase.beeware.org/en/latest/how-to/building/external-apps/)). Это позволяет не тащить весь BeeWare-стек, а взять у него только болезненную часть — упаковку/подпись/нотаризацию.

**Ориентир:** финальный выбор форматов синхронизируем с разделом GUI. Практический минимум, который реально ставят пользователи: **macOS → `.dmg`**, **Windows → NSIS `.exe`** (легче и дружелюбнее MSI для одиночного приложения), **Linux → AppImage** (портативно, без прав root) + опционально Flathub позже.

---

## 3. Подпись и нотаризация

Без подписи ОС активно мешают запуску:

- **Windows:** SmartScreen показывает «Windows protected your PC», запуск — через «More info → Run anyway». Отпугивает неопытных пользователей, но технически запускается.
- **macOS:** Gatekeeper на Apple Silicon блокирует жёстко — «cannot be opened because it is from an unidentified developer» / «is damaged». Начиная с macOS 15 простой правый-клик-Open убрали, обход только через System Settings → Privacy & Security, что для обычного пользователя фактически стоп-фактор.
- **Linux:** культуры подписи бинарников нет; достаточно SHA-256 checksums и (желательно) GPG-подписи релиза. Flatpak/repo-подпись берёт на себя стор.

### macOS: codesign + notarytool

Цепочка обязательна и платная по входу:

1. **Apple Developer Program — $99/год** ([Apple: стоимость членства](https://developer.apple.com/support/compare-memberships/)). Без него нет сертификата **Developer ID Application**, а без него нельзя нотаризовать для распространения вне App Store.
2. `codesign` подписывает `.app`/`.dmg` сертификатом Developer ID Application, с включённым **Hardened Runtime** ([Apple: Developer ID](https://developer.apple.com/developer-id/)).
3. `xcrun notarytool submit --wait` отправляет ZIP/PKG/DMG на нотаризацию Apple ([Apple: notarizing before distribution](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)).
4. `xcrun stapler staple` пришивает тикет к артефакту, чтобы Gatekeeper пропускал офлайн.

Для аутентификации notarytool лучше **App Store Connect API key** (Issuer ID + Key ID + `.p8`), чем Apple ID + app-specific password — удобнее и надёжнее в CI.

### Windows: Authenticode / EV / Azure Artifact Signing

- Классический **OV-сертификат** (Authenticode) больше **не гасит SmartScreen мгновенно** — репутация набирается по числу установок. Раньше это делали EV-сертификаты, но модель сместилась.
- **Azure Trusted Signing → переименован в Azure Artifact Signing**, ~**$10/мес**, keyless (подпись через облако Microsoft, приватный ключ не хранится у вас), интеграция через OIDC в GitHub Actions ([Azure Artifact Signing](https://azure.microsoft.com/en-us/products/artifact-signing), [textslashplain: Authenticode в 2025](https://textslashplain.com/2025/03/12/authenticode-in-2025-azure-trusted-signing/), [Rick Strahl: настройка](https://weblog.west-wind.com/posts/2025/Jul/20/Fighting-through-Setting-up-Microsoft-Trusted-Signing)). Ограничение: доступ для организаций из US/CA/EU/UK; индивидуальные разработчики — пока US/CA. Требуется бизнес/самозанятость с верификацией.
- **SignPath Foundation — бесплатная подпись для OSS** ([signpath.org](https://signpath.org/), [условия для OSS](https://signpath.org/terms.html)). Даёт OV-подпись через управляемый пайплайн, приватный ключ не покидает их платформу. Требования: OSI-лицензия без коммерческого dual-licensing, отсутствие проприетарных компонентов, активная поддержка, подпись только своих сборок.

### Практический минимум для нашего open-source

- **macOS: подпись+нотаризация обязательны** (иначе на Apple Silicon приложение фактически не запустить). Закладываем **$99/год Apple Developer** — это неизбежная статья.
- **Windows: начать с [SignPath Foundation](https://signpath.io/solutions/open-source-community)** (бесплатно для OSS, снимает вопрос EV/AV). Если не подойдём под их условия или нужен свой пайплайн — **Azure Artifact Signing $10/мес**. Как временный старт — можно релизить неподписанным и честно описать в README обход SmartScreen.
- **Linux: подписи не нужно.** Публикуем `SHA256SUMS` + GPG-подпись файла сумм; при выходе на Flathub подпись обеспечивает стор.

---

## 4. CI-матрица сборки (GitHub Actions)

Раннеры на состояние mid-2026 (arm64 в public-репозиториях бесплатны и GA с августа 2025 — [changelog](https://github.blog/changelog/2025-08-07-arm64-hosted-runners-for-public-repositories-are-now-generally-available/)):

| ОС × арх | Метка раннера |
|---|---|
| Linux x86_64 | `ubuntu-24.04` |
| Linux arm64 | `ubuntu-24.04-arm` |
| Windows x86_64 | `windows-2022` / `windows-2025` |
| Windows arm64 | `windows-11-arm` |
| macOS arm64 (Apple Silicon) | `macos-14` / `macos-15` |
| macOS x86_64 (Intel) | `macos-13` |

Замечание: `macos-14`-образы начинают депрекейт — целиться в `macos-15`/новее для arm64, `macos-13` держать пока нужен Intel-бинарник.

### Эскиз workflow (CLI-бинарники PyInstaller)

```yaml
name: build-binaries
on:
  push:
    tags: ["v*"]

jobs:
  build:
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: ubuntu-24.04,     target: linux-x86_64 }
          - { os: ubuntu-24.04-arm, target: linux-arm64 }
          - { os: windows-2025,     target: windows-x86_64 }
          - { os: windows-11-arm,   target: windows-arm64 }
          - { os: macos-13,         target: macos-x86_64 }
          - { os: macos-15,         target: macos-arm64 }
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
          cache: pip
      - run: pip install pyinstaller .
      - run: pyinstaller --onefile --name imap-migrate src/imap_migrate/__main__.py
      - uses: actions/upload-artifact@v4
        with:
          name: imap-migrate-${{ matrix.target }}
          path: dist/*

  release:
    needs: build
    runs-on: ubuntu-24.04
    permissions: { contents: write }
    steps:
      - uses: actions/download-artifact@v4
      - run: sha256sum */* > SHA256SUMS   # чек-суммы всех артефактов
      - uses: softprops/action-gh-release@v2
        with:
          files: |
            **/imap-migrate*
            SHA256SUMS
```

Опоры: `cache: pip` в `setup-python` кэширует зависимости; `fail-fast: false`, чтобы падение одной платформы не рубило остальные; артефакты собираются `upload-artifact`, затем в отдельной release-job склеиваются в GitHub Release. Подпись/нотаризацию добавляем в соответствующие ветки матрицы (macos-* и windows-*), спрятав секреты в **GitHub Environment** с обязательным ревью на release (§6).

Для macOS-веток дополнительно: [`apple-actions/import-codesign-certs@v3`](https://github.com/Apple-Actions/import-codesign-certs) импортирует P12 во временный keychain, дальше `codesign` → `notarytool submit --wait` → `stapler staple`.

---

## 5. Совместимость Python-бэкенда с sidecar-подходом GUI

Если GUI делаем на **Tauri** (или Electron), тяжёлую логику оставляем на Python и дергаем её как **sidecar** — отдельный бинарник, который фронтенд запускает как процесс.

**Схема с Tauri 2** ([Tauri: Embedding External Binaries](https://v2.tauri.app/develop/sidecar/), [гайд: Python-sidecar с PyInstaller, апрель 2025](https://upskil.dev/blog/tauri_python_sidecar)):

1. Собираем Python-CLI через **PyInstaller `--onefile`** (тот же артефакт, что и в §1) под каждый target-triple.
2. Кладём в `src-tauri/binaries/` с суффиксом target-triple: `imap-core-x86_64-unknown-linux-gnu`, `imap-core-aarch64-apple-darwin`, `imap-core-x86_64-pc-windows-msvc.exe` и т.д.
3. Объявляем в `tauri.conf.json`: `"externalBin": ["binaries/imap-core"]`.
4. Из Rust/JS запускаем через `Command::sidecar("imap-core")` и общаемся по stdin/stdout (JSON-протокол) или через локальный HTTP, если Python выступает мини-сервером ([пример: Tauri v2 + Python API-сервер](https://github.com/dieharders/example-tauri-v2-python-server-sidecar)).

**Ключевые оговорки для sidecar:**
- Тот же запрет кросс-компиляции: каждый sidecar-бинарник собирается на своём нативном раннере той же матрицей (§4).
- **Подпись/нотаризация должны покрывать и вложенный бинарник.** На macOS embedded-исполняемый файл внутри `.app` подписывается тем же Developer ID с Hardened Runtime, а для встроенного интерпретатора нужны entitlements (`com.apple.security.cs.allow-jit` / `allow-unsigned-executable-memory` — по факту сборки). Иначе нотаризация отклонит пакет. На Windows вложенный exe тоже подписываем.
- Tauri не чинит `rpath` при упаковке sidecar — на Linux/macOS может потребоваться ручная правка путей ([DoltHub: Electron vs Tauri](https://www.dolthub.com/blog/2025-11-13-electron-vs-tauri/)).
- В Electron аналог — `extraResources` + `child_process.spawn`; тоже требует подписи вложенного бинарника.

Плюс подхода: Python-логика (та же кодовая база, что и CLI/PyPI-пакет) не переписывается под JS/Rust, а переиспользуется как есть.

---

## 6. Управление секретами при сборке

Общий принцип — **не хранить приватные ключи в репозитории; предпочитать keyless/OIDC; гейтить релизную подпись через GitHub Environments** (с required reviewers), чтобы форк или случайный workflow не получил доступ к секретам.

**macOS (Developer ID):**
- Секреты в GitHub Secrets: base64 от `.p12` (`APPLE_CERT_P12_BASE64`), пароль сертификата, и для нотаризации — App Store Connect API key (`ISSUER_ID`, `KEY_ID`, base64 от `.p8`). `import-codesign-certs@v3` разворачивает P12 во временный keychain ([пример workflow](https://federicoterzi.com/blog/automatic-code-signing-and-notarization-for-macos-apps-using-github-actions/)).

**Windows:**
- **Azure Artifact Signing — предпочтительно keyless через OIDC:** `azure/login` с federated credentials (managed identity), приватный ключ вообще не покидает Azure, в репозитории — только идентификаторы, не секреты ([Code Signing с Azure Trusted Signing на GitHub Actions](https://hendrik-erz.de/post/code-signing-with-azure-trusted-signing-on-github-actions)).
- **SignPath — API-токен в секрете:** сборка отправляется на серверы SignPath, где подписывается; приватный ключ на нашей стороне не хранится.
- Классический PFX (base64 + пароль в Secrets) — худший вариант, берём только если нет альтернатив.

**Общее:**
- Использовать **OIDC вместо долгоживущих ключей** везде, где бэкенд это поддерживает (PyPI Trusted Publishing, Azure).
- Публикацию на PyPI делать через **Trusted Publishing (OIDC)** — без API-токена в секретах.
- Release-job с доступом к подписи вынести в отдельный `environment: release` с ручным подтверждением.

---

## Итоговая таблица: что чем собираем и подписываем

| ОС / арх | CLI-бинарник | GUI-упаковка | Формат для пользователя | Подпись | Нотаризация | Раннер CI |
|---|---|---|---|---|---|---|
| **macOS arm64** | PyInstaller onefile (fallback Nuitka) | Tauri bundler / Briefcase | `.dmg` (`.app` внутри) | Developer ID Application (`codesign`, $99/год) | `notarytool` + `stapler` — **обязательно** | `macos-15` |
| **macOS x86_64** | то же | то же | `.dmg` | то же | то же | `macos-13` |
| **Windows x86_64** | PyInstaller onefile (fallback Nuitka при AV FP) | Tauri (NSIS/WiX) / electron-builder | NSIS `.exe` (или `.msi`) | SignPath (OSS, бесплатно) → иначе Azure Artifact Signing $10/мес | — | `windows-2025` |
| **Windows arm64** | то же | то же | NSIS `.exe` | то же | — | `windows-11-arm` |
| **Linux x86_64** | PyInstaller onefile | Tauri / Briefcase | AppImage (+ `.deb`/`.rpm`, позже Flatpak) | не требуется; GPG-подпись `SHA256SUMS` | — | `ubuntu-24.04` |
| **Linux arm64** | то же | то же | AppImage | то же | — | `ubuntu-24.04-arm` |
| **Все** | — | — | PyPI wheel + sdist | — (Trusted Publishing OIDC) | — | любой |

Сквозные решения: **PyOxidizer выкинут (мёртв); shiv/PEX не подходят (нужен Python на машине); базовый упаковщик — PyInstaller, Nuitka — резерв под антивирусы Windows; кросс-компиляции нет → нативная матрица раннеров; секреты — через OIDC/Environments, приватные ключи в репозитории не хранятся.**
