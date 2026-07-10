# Раздел 3 — Выбор GUI-стека (Трек 2)

Цель раздела — выбрать десктопный GUI-стек для инструмента миграции IMAP при жёстких вводных: **вся бизнес-логика уже на Python** (`imaplib`, только stdlib) и переписывать её на Rust/JS/Dart нельзя; обязательна кроссплатформенность **Windows / macOS / Linux**; итог — открытый проект с раздачей через PyPI и standalone-бинарники. У владельца есть опыт **Tauri + React + Rust**, а также, очевидно, Python.

Дальше: (1) как вообще стыкуется Python-ядро с GUI; (2) развёрнутое сравнение стеков; (3) явная рекомендация (основной + запасной); (4) отдельный разбор паттерна «Python как локальный сервис/sidecar»; (5) набросок архитектуры.

---

## 1. Ключевой вопрос: как GUI дотягивается до Python-ядра

Это важнее, чем выбор конкретного фреймворка кнопок. Есть четыре принципиально разных способа связать UI и Python-логику:

| Способ | Суть | Плюс | Минус |
|---|---|---|---|
| **Native (тот же процесс, Python-first)** | UI-фреймворк написан на/для Python, вызовы функций напрямую | нет сериализации, простой дебаг | UI ограничен возможностями фреймворка |
| **Embedded (Python внутри чужого процесса через FFI)** | Rust/Go-ядро встраивает интерпретатор Python (PyO3) | один процесс, малый оверхед, нативные API хоста | молодой тулинг, сложнее сборка |
| **Sidecar + IPC (stdio / JSON-RPC)** | GUI спавнит Python-бинарь, общение через stdin/stdout | простой, изолированный, кроссплатформенный | ручной протокол, стриминг прогресса неудобен |
| **Sidecar + REST-loopback (HTTP на 127.0.0.1)** | Python поднимает локальный HTTP/WS-сервер, фронт ходит `fetch`-ом | естественный стриминг (SSE/WS), фронт можно открыть и в браузере | порт/токен/безопасность, +вес FastAPI |

Для нашего сценария это критично: миграция IMAP — это **долгая операция с потоковым прогрессом** (папки, счётчики писем, лог, откаты). Значит нужен канал для стриминга событий (SSE/WebSocket/поток stdout), а не просто «запрос-ответ». Это сразу поднимает ценность вариантов, где Python — полноценный сервер или где есть удобный async-мост.

Ещё один плюс sidecar/REST: **тот же Python-core обслуживает и CLI (Трек 1), и агентский слой, и GUI** — три потребителя, одно ядро. Это ровно та переиспользуемая библиотека, к которой ведёт проект.

---

## 2. Кандидаты и как в них попадает Python

- **Tauri 2.x + React + Python-sidecar** — Rust-ядро рендерит системный WebView, React-фронт, Python едет отдельным бинарём (PyInstaller/Nuitka) и общается по loopback-HTTP или stdio. Официально поддержан через `externalBin` в `tauri.conf.json` ([Tauri: Embedding External Binaries](https://v2.tauri.app/develop/sidecar/), рабочий пример [dieharders/example-tauri-v2-python-server-sidecar](https://github.com/dieharders/example-tauri-v2-python-server-sidecar)).
- **pytauri** — та же Tauri, но Python **встроен внутрь** процесса Tauri через PyO3: Python становится «бэкендом» Tauri вместо Rust, фронт остаётся React/JS. Нет IPC-оверхеда, поддержка async (asyncio/anyio), можно собрать в wheel или в обычный Tauri-бинарь ([pytauri на GitHub](https://github.com/pytauri/pytauri), [build-standalone](https://pytauri.github.io/pytauri/0.4/usage/tutorial/build-standalone/)). Молодой (релиз 0.5, сентябрь 2025).
- **Flet** — пишешь на Python, UI рисует Flutter. Кроссплатформенно (десктоп/веб/мобайл), собственный `flet build`. Архитектурно это Flutter-клиент + Python-сервер (native-ish). До сих пор pre-1.0: актуальны 0.8x ([flet на GitHub](https://github.com/flet-dev/flet), [PyPI](https://pypi.org/project/flet/)).
- **BeeWare / Toga + Briefcase** — нативные виджеты на каждой ОС из чистого Python; Briefcase упаковывает под все платформы. Активно развивается, но Toga всё ещё «догоняет» по виджетам ([BeeWare, октябрь 2025](https://beeware.org/news/buzz/october-2025-status-update/)).
- **PySide6 / Qt for Python (+ опц. QML)** — официальный биндинг Qt6 от Qt Company, чистый Python, LGPLv3. Самый зрелый и функциональный тулкит; `pyside6-deploy` для сборки ([PySide6 на PyPI](https://pypi.org/project/PySide6/), [лицензирование](https://www.pythonguis.com/faq/licensing-differences-between-pyqt6-and-pyside6/)).
- **pywebview + любой JS-фронт** — тонкая обёртка над системным WebView (WebView2/WKWebView/WebKitGTK), фронт на HTML/JS, backend на Python в том же процессе через bridge. Актуальная ветка 6.x ([pywebview](https://github.com/r0x0r/pywebview/), [changelog](https://pywebview.idepy.com/en/CHANGELOG)).
- **Electron + Python-sidecar** — Chromium+Node внутри, Python отдельным процессом. Тот же паттерн, что Tauri-sidecar, но бандл в разы тяжелее.
- **Wails v3 (Go)** — ориентир: как Tauri, но ядро на Go. Для нас Python был бы отдельным процессом (sidecar), Go — лишняя технология в стеке. В 2025 v3 всё ещё идёт к бете ([Wails v3 roadmap](https://v3.wails.io/status/)).
- **Локальный web-UI (FastAPI + React в браузере)** — «GUI-lite»: не десктоп-обёртка вовсе, а Python поднимает FastAPI, пользователь открывает вкладку в браузере. Ноль сборки нативного бандла.

---

## 3. Сравнительная таблица

Оценки — под наш конкретный кейс (Python-ядро на stdlib, владелец знает React/Rust/Python, нужен стриминг прогресса). Таблица широкая — при необходимости прокрутите вбок.

| Стек | Кросс-платф. | Размер бандла | Стыковка с Python | Кривая обучения (владелец) | Зрелость/поддержка | Нативные API | UI: качество/нативность | Лицензия | Сборка + подпись |
|---|---|---|---|---|---|---|---|---|---|
| **Tauri 2 + React + Python-sidecar** | Win/mac/Linux | малый: ядро ~3–10 МБ + Python-sidecar ~15–30 МБ (у нас stdlib → компактно) ⇒ ~25–45 МБ | REST-loopback или stdio (2 процесса) | **низкая** (знает Tauri/React/Rust; Python не трогаем) | Tauri 2 стабилен с осени 2024, крупное коммьюнити | отличные (окно, tray, dialogs, keyring, автообновление) | web-UI, современный, «не совсем нативный» | MIT/Apache-2 (Tauri) | зрелый тулинг; **sidecar тоже надо подписывать/нотаризовать** (см. [#11992](https://github.com/tauri-apps/tauri/issues/11992)) |
| **pytauri (PyO3, Python-first Tauri)** | Win/mac/Linux | как Tauri-sidecar, но **один процесс** ⇒ ~25–45 МБ | **native/embedded** (PyO3, без IPC), async ок | низкая-средняя (React знаком; PyO3-нюансы) | молодой (0.5, сен 2025), один основной автор | через Tauri-плагины | web-UI, современный | Apache-2/MIT | wheel или Tauri-бинарь; подпись как у Tauri |
| **Flet (Flutter)** | Win/mac/Linux (+веб/мобайл) | средний: Flutter-рантайм ~40–90 МБ | native (Python-сервер + Flutter-клиент) | средняя (новый Python-API; React-скилл не переиспользуется) | **pre-1.0** (0.8x), активная разработка | ограниченные, растут | **красивый Material UI**, консистентный на всех ОС, «не системно-нативный» | Apache-2 | `flet build`; подпись — вручную per-OS |
| **BeeWare / Toga + Briefcase** | Win/mac/Linux (+моб) | малый-средний (нативные виджеты) | native (чистый Python) | средняя (новый API, свой mental model) | развивается, но **виджеты неполные**, самый «сырой» из зрелых | средние | **по-настоящему нативные** виджеты | BSD-3 | Briefcase собирает и умеет установщики/подпись |
| **PySide6 / Qt (+QML)** | Win/mac/Linux | средний-крупный: Qt-либы, PyInstaller ~40–80 МБ (тримится) | native (чистый Python) | **средняя-высокая** (Qt-модель, сигналы/слоты; не React) | **самый зрелый**, офиц. поддержка Qt Company | богатые (Qt) | нативно-выглядящий, промышленный | **LGPLv3** (закрытую часть можно, при dyn-link) | `pyside6-deploy`; подпись вручную; LGPL-обязательства ([деплой/LGPL](https://forum.qt.io/topic/154468/pyside6-deploy-and-lgpl)) |
| **pywebview + JS** | Win/mac/Linux | **самый малый** (нет своего браузера) ~15–35 МБ с Python | native (bridge в одном процессе) | низкая-средняя (любой JS-фронт; Rust не нужен) | зрелый, один maintainer, ветка 6.x | базовые (окно, меню, диалоги) | web-UI; зависит от системного WebView (WebKitGTK на Linux бывает капризен) | BSD-3 | PyInstaller + подпись вручную |
| **Electron + Python-sidecar** | Win/mac/Linux | **крупный**: ~150 МБ (Chromium) + Python ⇒ 180 МБ+ | REST/stdio (2 процесса) | средняя (React ок, но не Tauri; Node-тулинг) | очень зрелый, огромное коммьюнити | отличные | web-UI, современный | MIT | зрелый, но тяжёлый; всё равно per-OS подпись |
| **Wails v3 (Go) + Python-sidecar** | Win/mac/Linux | малый (как Tauri) + Python-sidecar | sidecar (2 процесса) | **высокая** (нужен Go — новая технология) | v3 в бете (2025) | хорошие | web-UI | MIT | как Tauri; +Go-тулчейн |
| **FastAPI + React в браузере (GUI-lite)** | любая (браузер) | нет нативного бандла (только Python) | REST-loopback (native для Python) | низкая (React + FastAPI) | обе части очень зрелые | **нет** (песочница браузера: ни tray, ни file-dialog, ни keyring) | web-UI во вкладке | MIT/Apache | тривиально (pip/бинарь), подписи нет | 

Общие данные по весу/памяти: Electron «hello world» ~150 МБ и 200–300 МБ RAM, аналог на Tauri ~5 МБ и 30–40 МБ RAM ([Tauri vs Electron 2026](https://www.pkgpulse.com/guides/electron-vs-tauri-2026), [gethopp](https://www.gethopp.app/blog/tauri-vs-electron)). PyInstaller-бандл с чисто-stdlib-логикой обычно 15–30 МБ; Nuitka даёт меньше и быстрее старт, но без кросс-компиляции (собирать на каждой ОС) ([Nuitka vs PyInstaller 2026](https://ahmedsyntax.com/2026-comparison-pyinstaller-vs-cx-freeze-vs-nui/)).

---

## 4. Рекомендация

### Основной вариант — **Tauri 2 (React-фронт) + Python-sidecar через loopback-HTTP (FastAPI)**

Почему именно он для этого проекта:

1. **Максимально переиспользует навыки владельца.** Tauri + React + Rust — ровно его стек. Python-ядро при этом не переписывается ни строчкой; оно оборачивается тонким FastAPI-слоем и упаковывается PyInstaller-ом как `externalBin`.
2. **Естественный стриминг прогресса.** Долгая миграция → сервер отдаёт события по **SSE/WebSocket**, React рисует прогресс папок, счётчики, живой лог, кнопку отмены. На stdio-JSON-RPC это делается, но грубее.
3. **Малый бандл и низкая память** против Electron: системный WebView вместо встроенного Chromium.
4. **Одно ядро на три фронта.** Тот же FastAPI/или прямой core обслуживает CLI (Трек 1) и агентский слой; GUI — просто ещё один клиент. Это и есть заявленная «переиспользуемая библиотека».
5. **Приятный побочный эффект — GUI-lite «бесплатно».** Пока не готова нативная обёртка, тот же FastAPI+React открывается в браузере. Это же даёт headless/remote-режим (запустить на сервере, зайти из браузера).
6. **Зрелый путь распространения:** Tauri умеет `.msi/.app/.AppImage`, автообновления, и хорошо ложится на PyPI (сам Python-пакет) + standalone-бинарники (Tauri-бандл).

Ключевые технические условия (иначе паттерн небезопасен/хрупок):

- Сервер биндить строго на `127.0.0.1` и на **случайный свободный порт** (portpicker), порт передавать во фронт из Rust; не вешать на `0.0.0.0`.
- Защитить эндпоинты **shared-секретом** (Rust генерит токен при старте, кладёт в env sidecar-а и в заголовок `Authorization` фронта) — иначе любой локальный процесс/страница достучится до API. Плагин `tauri-plugin-localhost` официально помечен как «considerable security risks» ([Tauri Localhost](https://v2.tauri.app/plugin/localhost/)), поэтому берём не его, а собственный sidecar с токеном.
- Помнить про **подпись самого sidecar-бинаря** на macOS: `externalBin` надо подписывать/нотаризовать вместе с приложением (известная боль, [#11992](https://github.com/tauri-apps/tauri/issues/11992)).

Вариация «на вырост»: **pytauri**. Он убирает второй процесс и loopback-сокет — Python встраивается прямо в Tauri через PyO3, фронт остаётся тем же React. Это архитектурно чище (нет порта/токена, нет IPC-оверхеда) и всё ещё «Python рулит логикой». Минус — молодость (0.5, по сути один мейнтейнер). Практичный план: **начать с sidecar-варианта** (проверенный, документированный), а pytauri держать как целевую эволюцию, если проект взлетит и pytauri дозреет. Оба варианта используют один и тот же React-фронт, так что переход недорогой.

### Запасной вариант — **PySide6 (чистый Python, без Rust/JS)**

Когда стоит выбрать его вместо основного:

- Если владелец/будущие контрибьюторы захотят **100% Python** без веб-стека и без второго процесса — весь код (ядро + UI) на одном языке, простой дебаг, никакой возни с портами/токенами/подписью sidecar-а.
- Самый **зрелый и функциональный** тулкит с официальной поддержкой Qt Company; для десктоп-only утилиты это надёжный дефолт ([обзор 2025/2026](https://www.pythonguis.com/faq/which-python-gui-library/)).
- LGPLv3 позволяет распространять и закрытые сборки при динамической линковке; для открытого проекта тем более без проблем (нужно приложить текст LGPL и дать заменяемость PySide6).

Цена: React-навык не переиспользуется (нужно освоить Qt-модель сигналов/слотов), бандл крупнее, UI «промышленно-нативный», а не модно-web.

### Кого не берём и почему (кратко)

- **Flet** — соблазнителен (красивый UI из чистого Python), но **pre-1.0** для проекта, который метит в стабильный опенсорс, — риск по API-стабильности; и React-скилл не в дело. Хороший «тёмный конь», если важен ещё и мобильный/веб-таргет.
- **BeeWare/Toga** — самые честные нативные виджеты, но набор виджетов ещё неполный; для утилиты с таблицами/деревом/прогрессом можно упереться в пробелы.
- **pywebview** — легчайший и простой, но на Linux зависит от капризного WebKitGTK и даёт меньше нативных возможностей, чем Tauri; разумен как ультра-лёгкий фолбэк.
- **Electron + Python** — тот же паттерн, что рекомендованный, но бандл 180 МБ+ и жирнее по RAM. Нет причин при доступной Tauri.
- **Wails (Go)** — тянет в стек Go как третий язык без выгоды: Python всё равно остался бы sidecar-ом. Только как ориентир.
- **FastAPI+React в браузере** — оставляем **как встроенный режим** рекомендованной архитектуры (GUI-lite / headless), но не как единственный десктоп-ответ: нет tray, системных диалогов, keyring, автообновления, ощущается «не приложением».

---

## 5. Паттерн «Python-библиотека как локальный сервис/sidecar» — насколько он оптимален

Отдельно, потому что это стержень рекомендации.

**Сильные стороны для нашего кейса:**
- **Разделение ответственности**: Python-ядро ничего не знает про UI; краш одного процесса не роняет другой ([sidecar-паттерн](https://aiechoes.substack.com/p/building-production-ready-desktop)).
- **Один backend — много фронтов**: CLI, агент, GUI, будущий веб — все ходят в один и тот же API/ядро.
- **Стриминг из коробки**: SSE/WebSocket идеально ложатся на «долгую операцию с прогрессом».
- **Кроссплатформенность бесплатно**: HTTP/stdio одинаковы на всех ОС.

**Слабые стороны / на что закладываться:**
- **Безопасность loopback**: обязательны `127.0.0.1` + случайный порт + токен (см. выше). Без этого — дыра.
- **Стартовая гонка**: фронту надо дождаться готовности sidecar-а (health-check с ретраями), корректно его убивать при закрытии окна.
- **Двойная упаковка и подпись**: Python-бинарь (PyInstaller/Nuitka) + нативный бандл; на macOS подписывать и вложенный sidecar.
- **+ вес FastAPI/uvicorn** в бандле (небольшой, но есть). Для совсем узкого API можно обойтись `http.server`/stdio-JSON-RPC и не тащить FastAPI.

**Вывод:** для инструмента миграции IMAP паттерн **оптимален** — плюсы (стриминг, единое ядро, изоляция, GUI-lite «на сдачу») прямо отвечают требованиям, а минусы (порт/токен/подпись) решаются стандартными приёмами. Если хочется убрать именно второй процесс и сокет — это ровно то, что делает **pytauri** (embedded PyO3), сохраняя тот же React-фронт; поэтому он логичная эволюция, а не альтернативная ветка.

**stdio vs HTTP-loopback:** если бы GUI сводился к «запрос → ответ», хватило бы stdio-JSON-RPC (проще, без порта, без токена). Но из-за потокового прогресса и желания иметь GUI-lite/headless — **HTTP + SSE/WS выигрывает**. Разумный компромисс: слой транспорта абстрагировать, чтобы ядро одинаково работало и через stdio (для CLI/агента), и через HTTP (для GUI).

---

## 6. Набросок архитектуры выбранного варианта

```
Один подписанный бандл на ОС: .app / .msi / .AppImage
┌───────────────────────────────────────────────────────────────────┐
│  Окно приложения (Tauri 2, системный WebView)                      │
│                                                                     │
│  ┌────────────────────────────┐     Tauri Rust- core               │
│  │ Frontend: React + Vite     │     • окно, меню, tray, диалоги    │
│  │  • формы кредов SRC/DST     │◄── native IPC ──► Rust commands    │
│  │  • дерево папок, чекбоксы   │     • spawn/kill Python-sidecar    │
│  │  • прогресс + живой лог      │     • генерит порт+токен, keyring  │
│  │  • таблицы CSV-отчётов       │     • автообновление               │
│  └─────────────┬──────────────┘                                     │
│                │  fetch (REST) + SSE/WebSocket                      │
│                │  → http://127.0.0.1:<random_port>                  │
│                │  Authorization: Bearer <token из Rust>             │
│                ▼                                                     │
│  ┌───────────────────────────────────────────────────────────────┐ │
│  │ Python sidecar  (PyInstaller/Nuitka, externalBin)             │ │
│  │  uvicorn/FastAPI, bind 127.0.0.1:<random_port>                │ │
│  │   REST:  /connect  /folders  /plan  /migrate/start  /cancel   │ │
│  │   SSE/WS: поток событий прогресса и лога                       │ │
│  │        │                                                       │ │
│  │        ▼                                                       │ │
│  │  imap_core  (imaplib, только stdlib) — БЕЗ ИЗМЕНЕНИЙ           │ │
│  │  = migrate / audit / cleanup / size                           │ │
│  └───────────────────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────────────────┘

Тот же imap_core параллельно обслуживает:
   • CLI (Трек 1)               ─ прямой вызов, без HTTP
   • Агентский слой (Трек «агент») ─ CLI или stdio-JSON-RPC
   • GUI-lite / headless        ─ тот же FastAPI, открыт в браузере

Эволюция без смены фронта:
   sidecar (2 процесса, loopback+токен)  ──►  pytauri (PyO3, 1 процесс, без сокета)
```

Мини-иллюстрация упаковки (для ориентира, не финальный код):

```jsonc
// src-tauri/tauri.conf.json (фрагмент)
"bundle": {
  "externalBin": ["binaries/imap-core"]   // PyInstaller-бинарь per-target
}
```
```
imap-core-x86_64-pc-windows-msvc.exe
imap-core-aarch64-apple-darwin
imap-core-x86_64-unknown-linux-gnu
```

---

## Источники

- [Tauri 2 — Embedding External Binaries (sidecar)](https://v2.tauri.app/develop/sidecar/) · [пример Tauri v2 + Python server sidecar](https://github.com/dieharders/example-tauri-v2-python-server-sidecar) · [Tauri Localhost plugin (риски)](https://v2.tauri.app/plugin/localhost/) · [подпись macOS + externalBin (#11992)](https://github.com/tauri-apps/tauri/issues/11992) · [подпись macOS/Windows на практике](https://dev.to/tomtomdu73/ship-your-tauri-v2-app-like-a-pro-code-signing-for-macos-and-windows-part-12-3o9n)
- [pytauri (PyO3-биндинг Tauri)](https://github.com/pytauri/pytauri) · [pytauri: build standalone](https://pytauri.github.io/pytauri/0.4/usage/tutorial/build-standalone/) · [pytauri на PyPI](https://pypi.org/project/pytauri/)
- [Flet](https://flet.dev/) · [Flet на GitHub](https://github.com/flet-dev/flet) · [Flet на PyPI](https://pypi.org/project/flet/)
- [BeeWare — статус, октябрь 2025](https://beeware.org/news/buzz/october-2025-status-update/) · [BeeWare 2025Q4 Roadmap](https://beeware.org/news/buzz/2025q4-roadmap/)
- [PySide6 на PyPI](https://pypi.org/project/PySide6/) · [PyQt6 vs PySide6 — лицензии](https://www.pythonguis.com/faq/licensing-differences-between-pyqt6-and-pyside6/) · [pyside6-deploy и LGPL](https://forum.qt.io/topic/154468/pyside6-deploy-and-lgpl) · [Какую GUI-библиотеку выбрать в 2026](https://www.pythonguis.com/faq/which-python-gui-library/)
- [pywebview](https://github.com/r0x0r/pywebview/) · [pywebview changelog](https://pywebview.idepy.com/en/CHANGELOG)
- [Tauri vs Electron 2026 (bundle/RAM)](https://www.pkgpulse.com/guides/electron-vs-tauri-2026) · [Tauri vs Electron — trade-offs](https://www.gethopp.app/blog/tauri-vs-electron)
- [Wails v3 — roadmap/статус](https://v3.wails.io/status/) · [Wails v3 — что нового](https://v3.wails.io/whats-new/)
- [PyInstaller vs Nuitka vs cx_Freeze 2026](https://ahmedsyntax.com/2026-comparison-pyinstaller-vs-cx-freeze-vs-nui/) · [Production desktop LLM apps: Tauri+FastAPI+PyInstaller (sidecar-паттерн)](https://aiechoes.substack.com/p/building-production-ready-desktop)
