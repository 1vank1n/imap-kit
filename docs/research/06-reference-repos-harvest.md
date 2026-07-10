# Раздел 6 — Разбор референс-репозиториев (идеи для imap-kit)

Результат многоагентного разбора двух проектов, которые указал владелец. Цель — перенять идеи (особенно backup / import / compare), не копируя код. Операции backup/import/compare — additive сверх Этапа 0.

## https://github.com/jcallico/imap-migration-tools (v1.1.0, коммит 3e728e6, 2026-02-15)

- **Лицензия:** MIT. Copyright (c) 2026 jcallico (Javier Callico) + Nathan Moinvaziri. Полностью совместима с нашей MIT — идеи и подходы можно перенимать свободно. В README есть явный disclaimer «as-is, протестировано на ОДНОЙ большой миграции, без гарантий». Дословно код не копируем (и по нашему же правилу, и чтобы не тащить их стиль/баги) — переносим только идеи и архитектурные решения с собственной реализацией.
- **Активность:** Живой, но небольшой проект. Последний коммит 2026-02-15, версия 1.1.0, опубликован на PyPI (pipx/pip). CI (GitHub Actions) гоняет линт (ruff), тесты на Python 3.9-3.13, bandit, mypy. Есть mock IMAP-сервер и заметное тестовое покрытие (test/ по каждой операции + core/auth/providers/utils). Два автора. Зрелость средняя: код рабочий и структурированный, но с оговоркой авторов о боевой проверке лишь на одном кейсе.

Набор из 5 CLI-скриптов на stdlib imaplib для миграции/бэкапа IMAP: migrate (перенос ящик-в-ящик с дедупом по Message-ID, многопоточность, сохранение дат/флагов, Gmail-режим с ярлыками, инкрементальный кэш, sync-удаление), backup (выгрузка в локальные .eml, реплика иерархии папок, инкрементально по UID, сайдкар-манифесты ярлыков/флагов), restore=import (загрузка .eml обратно, дедуп по Message-ID, восстановление флагов и Gmail-ярлыков, persistent resume-кэш), compare (сравнение количеств писем по папкам между двумя endpoint'ами, каждый из которых IMAP ИЛИ локальный бэкап), count (подсчёт по папкам). Архитектура почти изоморфна нашей: плоские скрипты с main()/argparse = наш слой cli+operations; utils/imap_common.py + core/imap_session.py + providers/ + auth/ = наш слой backends. Ядро на stdlib, OAuth2 (google/microsoft) — опциональные зависимости. Реализованы также кросс-фичи: COMPRESS=DEFLATE, retry с backoff, thread-local соединения, XOAUTH2, авто-refresh токенов.

### Фичи, которые стоит перенять

#### [high] backup: формат .eml + реплика иерархии папок
- **Что:** Выгрузка каждого письма в отдельный файл .eml (сырые RFC822-байты, RFC 5322), иерархия IMAP-папок = вложенные каталоги на диске. Имя файла {UID}_{sanitized_subject[:100]}.eml.
- **Как устроено:** backup_folder(): SELECT readonly -> uid SEARCH ALL -> uid FETCH (RFC822) в батчах через ThreadPoolExecutor -> запись байтов в файл. Subject берётся из уже скачанных байтов (parse_message_id_and_subject_from_bytes) и санитизируется (sanitize_filename: замена <>:"/\|?* и control-chars на _, обрезка). Папка 'Parent/Child' раскладывается через folder_name.replace('/', os.sep).
- **Как ляжет на imap-kit:** operation backup(src, dest_path, folder=None, format='eml', incremental=True). .eml как дефолтный формат — универсально (Thunderbird/Apple Mail). НО не привязывать идентичность файла к серверному UID и не терять метаданные: параллельно с .eml писать per-message сайдкар (uid, internaldate, flags, message-id) — см. отдельную фичу. Имя файла лучше строить от Message-ID/хэша, а не UID+subject.

#### [high] backup: сайдкар-манифесты меток и флагов (labels_manifest.json / flags_manifest.json)
- **Что:** Ключевая идея, как сохранить в плоском .eml то, чего в .eml нет: Gmail-ярлыки и IMAP-флаги. Сохраняются в JSON рядом с бэкапом, ключ = Message-ID.
- **Как устроено:** build_labels_manifest(): сканирует [Gmail]/All Mail за флагами, затем каждую label-папку (is_label_folder исключает All Mail/Spam/Trash/Drafts) через FETCH (FLAGS BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]), собирает {msg_id: {labels:[...], flags:[...]}}. build_flags_manifest() — то же без ярлыков для не-Gmail. Флаги нормализуются к белому списку PRESERVABLE_FLAGS (\Seen \Flagged \Answered \Draft; \Recent/\Deleted исключены). Запись json.dump indent=2 ensure_ascii=False.
- **Как ляжет на imap-kit:** Обобщить в понятие 'metadata sidecar' для нашей операции backup. Но вместо манифеста по Message-ID (ненадёжный ключ) хранить per-message метаданные в JSON Lines рядом с каждым .eml или в одном index.jsonl с полями uid/uidvalidity/internaldate/flags/labels/message-id. Это делает restore/import lossless без Gmail-специфики.

#### [high] backup: инкрементальность по UID + режимы --gmail-mode/--manifest-only/--dest-delete
- **Что:** Повторный запуск скачивает только новое; отдельные режимы для Gmail, для двухфазной подготовки больших ящиков и для sync-зеркала.
- **Как устроено:** get_existing_uids() читает локальную папку и достаёт префиксы {UID}_ из имён .eml -> множество уже скачанных UID, фильтрует список серверных UID. --gmail-mode: бэкапит только [Gmail]/All Mail (нет дублей) + строит манифест ярлыков. --manifest-only: строит манифест без скачивания (staging для 100k+ ящиков — сначала быстро проверить). --dest-delete: удаляет локальные .eml, которых нет на сервере (delete_orphan_local_files по разнице UID-множеств).
- **Как ляжет на imap-kit:** Инкрементальность — обязательная фича backup. НО не полагаться на голый UID: хранить и сверять UIDVALIDITY на папку (иначе при renumber сервером тихо пропустим/задублируем). Режим 'план + --apply --confirm' из нашего cleanup применить к --dest-delete (деструктив). --manifest-only переносим как двухфазный режим 'scan then fetch'.

#### [high] import/restore: APPEND с сохранением даты + дедуп по Message-ID
- **Что:** Загрузка .eml на сервер с сохранением INTERNALDATE и пропуском уже существующих писем.
- **Как устроено:** parse_eml_file() парсит заголовки (BytesParser policy=compat32, headersonly), берёт Date -> parsedate_to_datetime -> формат IMAP '"%d-%b-%Y %H:%M:%S %z"'. append_email() нормализует флаги в '(\Seen ...)' и вызывает imaplib append(folder, flags, date_str, raw). Дедуп: pre_filter_eml_files() сверяет Message-ID письма с предзагруженным множеством Message-ID папки назначения (get_message_ids_in_folder = uid SEARCH ALL + FETCH HEADER MESSAGE-ID).
- **Как ляжет на imap-kit:** operation import_(src_path, dest, folder=None, dedup='message-id'). Взять формат INTERNALDATE и предзагрузку множества Message-ID папки (дешевле, чем per-message SEARCH). ВАЖНО: не выводить INTERNALDATE только из Date-заголовка (теряется при отсутствии/битом Date) — брать из нашего сайдкара, Date как fallback. Дедуп по Message-ID дополнить fallback на хэш тела для писем без/с дублирующимся Message-ID.

#### [high] import/restore: persistent resume-кэш (restore_cache.py)
- **Что:** Ускорение повторных запусков: на диске хранится, какие Message-ID уже обработаны для пары (dest host+user, папка). Даёт мгновенный skip на следующих прогонах.
- **Как устроено:** JSON {version, dest:{host,user}, folders:{name:{message_ids:[...], source_state:{uid_validity,last_uid}}}, _meta}. Запись throttled (>=50 обновлений ИЛИ >=2с), атомарно tmp+os.replace. In-memory set _ids_set для O(1) поиска (не сериализуется). record_progress() пишет только при успешном APPEND/ALREADY_EXISTS (провал -> не помечаем, повторим). Есть и watermark источника set_source_data(uid_validity,last_uid).
- **Как ляжет на imap-kit:** Вынести как общий примитив incrementality для нашего operations-слоя (migrate/backup/import). Наш вариант: кэш с UIDVALIDITY-watermark на папку + множество обработанных ключей, атомарная запись, троттлинг. Пригодится и для migrate (у нас уже есть дедуп, но нет persistent resume между запусками).

#### [medium] import/restore: восстановление Gmail-ярлыков через папки + resolve_target
- **Что:** Gmail моделирует ярлык как папку; восстановление раскладывает письмо во все его ярлыки.
- **Как устроено:** resolve_target(labels): выбирает первичную label-папку (пропуская All Mail/Spam/Trash), туда APPEND один раз, остальные ярлыки -> дополнительные APPEND того же письма в каждую label-папку; письмо без ярлыков -> 'Restored/Unlabeled'. label_to_folder/folder_to_label маппят системные (Sent Mail/Starred/Drafts/Important) к [Gmail]/*.
- **Как ляжет на imap-kit:** Перенести как Gmail-специфичную стратегию import (флаг --apply-labels/--gmail-mode). Спрятать за provider-слоем (у нас backends/providers). ЯВНО документировать минус: многократный APPEND одного письма = умножение трафика/хранилища; это цена Gmail-модели, не общий подход.

#### [high] compare: сравнение endpoint'ов, каждый = IMAP или локальный бэкап
- **Что:** Верификация миграции: таблица Folder | Source | Dest | Diff + TOTAL. Любая сторона может быть IMAP-аккаунтом ИЛИ локальной папкой .eml — 4 комбинации (IMAP<->IMAP, IMAP<->local, local<->IMAP).
- **Как устроено:** Двухфазный argparse: сначала определяет, локальна ли сторона (--src-path/--dest-path), затем делает IMAP-аргументы условно-обязательными. get_email_count(): SELECT readonly -> число из ответа SELECT (data[0]). Локально: get_local_email_count = подсчёт .eml. Итерирует папки источника (list_selectable_folders или list_local_folders), печатает выравненную таблицу. Сравниваются ТОЛЬКО количества.
- **Как ляжет на imap-kit:** operation compare(a, b) с полиморфными endpoint'ами (imap|backup) — очень удобно, берём. НО их compare слаб: только счётчики, не говорит КАКИЕ письма различаются. Наш compare сделать двухуровневым: (1) быстрый count-diff (их подход); (2) diff множеств Message-ID по папке -> only_in_a / only_in_b (через FETCH HEADER MESSAGE-ID). Уровень 2 — настоящий аудит, напрямую кормит migrate/import. Вывод в JSON/CSV в духе нашего read-only аудита.

#### [medium] backend: COMPRESS=DEFLATE (RFC 4978) на чистом stdlib
- **Что:** Прозрачное сжатие всего IMAP-трафика после логина — заметно ускоряет большие ящики.
- **Как устроено:** imap_compress.enable_compression(conn): проверяет CAPABILITY, шлёт conn._simple_command('COMPRESS','DEFLATE'), затем подменяет conn.sock на _CompressedSocket (zlib compressobj/decompressobj с -MAX_WBITS, raw deflate), аккуратно дренируя read-ahead буфер imaplib. Повторяет паттерн STARTTLS из imaplib.
- **Как ляжет на imap-kit:** Отличный кандидат в наш ImapBackend как опция enable_compression(). Zero-deps (только zlib). Аккуратно с версиями imaplib (они трогают _file/_readbuf) — покрыть тестами на нашем Python 3.14.

#### [medium] backend: ConnectionProxy — retry транзиентных ошибок с backoff
- **Что:** Прозрачная устойчивость к 'Server Busy'/'THROTTLED'/'UNAVAILABLE' (актуально для Gmail/M365).
- **Как устроено:** imap_retry.ConnectionProxy оборачивает imaplib через __getattr__: для методов из RETRYABLE_METHODS (uid/select/search/fetch/append/store/list/create/expunge/noop) при (typ,data) с транзиентным паттерном в data повторяет с экспонентой 5/10/20с. Обычным атрибутам делегирует напрямую.
- **Как ляжет на imap-kit:** Прозрачный proxy-паттерн идеально ложится на наш backends(Protocol)->ImapBackend: обернуть реальное соединение. Список retryable-методов и паттернов вынести в конфиг. Zero-deps.

#### [medium] backend: OAuth2 XOAUTH2 (Google + Microsoft) как опциональная зависимость
- **Что:** Аутентификация XOAUTH2 с авто-детектом провайдера по хосту и авто-refresh токена.
- **Как устроено:** Провайдер детектится по подстроке хоста (outlook/office365/microsoft -> MS; gmail/google -> Google). Google — installed-app flow (google-auth-oauthlib, браузер). Microsoft — device-code flow (msal), tenant auto-discovery по домену e-mail. Строка XOAUTH2: 'user=..\x01auth=Bearer ..\x01\x01' -> conn.authenticate. Зависимости google-auth-oauthlib/msal ставятся только при использовании OAuth.
- **Как ляжет на imap-kit:** Держать OAuth в extra (pip install imap-kit[oauth]), ядро остаётся zero-deps — совпадает с нашей политикой. Провайдер-детект и XOAUTH2 перенести в backends/auth. Device-code flow для MS особенно удобен (без redirect).

#### [medium] backend: thread-local соединения + ensure_folder_session + safe_print
- **Что:** Инфраструктура параллельных операций: своё соединение на поток, проактивный re-SELECT и refresh токена между батчами, потокобезопасный вывод.
- **Как устроено:** core/imap_session.py: build_imap_conf() -> conf-dict; get_thread_connection(thread_local, key, conf) кэширует/обновляет соединение в потоке; ensure_folder_session() гарантирует живое соединение + выбранную папку (проактивный refresh перед истечением токена). safe_print — печать под локом с коротким именем потока.
- **Как ляжет на imap-kit:** Наш backend должен быть thread-safe-friendly: conf-объект + фабрика per-thread соединений. Паттерн ensure_folder_session (реконнект+reselect с ретраем) полезен для всех долгих операций (backup/import/migrate).

#### [low] provider: детект Trash и системных папок
- **Что:** Корректное 'настоящее' удаление в Gmail и пропуск непереносимых папок Exchange.
- **Как устроено:** detect_trash_folder(): по SPECIAL-USE флагам \Trash/\Bin, затем по кандидатам ([Gmail]/Trash, Trash, Deleted Items, Bin). Используется, чтобы при --src-delete КОПИРОВАТЬ письмо в Trash и потом помечать удалённым (иначе Gmail просто 'архивирует'). provider_exchange.is_special_folder() пропускает Calendar/Contacts/Conversation History/Suggested Contacts.
- **Как ляжет на imap-kit:** Вынести в providers-слой. Trash-детект нужен нашим migrate(--src-delete) и cleanup. Список skip-папок Exchange — в provider Exchange.

### Заметки по API/эргономике

Эргономика CLI (удачное): единый набор флагов по всем скриптам (--src-host/-user/-pass, --dest-host/-user/-pass, --workers, --batch); каждый флаг дублируется env-переменной (SRC_IMAP_*, DEST_*, MAX_WORKERS...) с приоритетом CLI над env; mutually_exclusive_group для 'пароль XOR oauth2-client-id'; required вычисляется динамически (required=not bool(env_default)) — если задано в env, флаг не обязателен. Двухфазный парсинг в compare (сначала узнать, локальна ли сторона, потом сделать IMAP-аргументы условно обязательными) — аккуратное решение для полиморфных endpoint'ов, стоит повторить в нашем compare/count. Позиционный необязательный аргумент folder (nargs='?') для 'сделать одну папку'. --version через imap_common.get_version(). Понятный 'Configuration Summary' перед запуском.

Слабые/спорные места API: единый скрипт = одна операция (нет общего entrypoint) — у нас лучше (Typer, imap-kit <operation>). Флаги-синонимы с argparse.SUPPRESS (--dest-client-id vs --dest-oauth2-client-id) — следствие эволюции, у нас с нуля можно один канон. Деструктивные --dest-delete/--src-delete без обязательного подтверждения (только warning в README) — у нас безопаснее двухфазный --apply --confirm. Логика 'incremental по умолчанию, --full-restore для legacy' — хорошая, но флаг называется невнятно.

Технические детали, которые точно берём как есть: формат INTERNALDATE '\"%d-%b-%Y %H:%M:%S %z\"'; FETCH BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)] для дешёвой сборки Message-ID; предзагрузка множества Message-ID папки вместо per-message SEARCH; батч-фетч (200 для заголовков, 500 в get_uid_to_message_id_map); атомарная запись кэша tmp+os.replace с полем version.

### Берём

- operation backup: экспорт в .eml с репликой иерархии папок; инкрементальность (но по UID+UIDVALIDITY, не по голому UID); двухфазный режим 'scan manifest -> fetch' для больших ящиков; per-message metadata sidecar (uid, uidvalidity, internaldate, flags, labels, message-id) вместо их манифеста по Message-ID — для lossless restore.
- operation import: APPEND с INTERNALDATE (из нашего сайдкара, Date как fallback), дедуп по Message-ID с предзагрузкой множества по папке + fallback body-hash; persistent resume-кэш обработанных ключей; восстановление флагов; Gmail-ярлыки-как-папки за provider-слоем.
- operation compare: полиморфные endpoint'ы (imap|backup, любая сторона) + ДВА уровня: (1) count-diff по папкам как у них; (2) наш апгрейд — diff множеств Message-ID -> only_in_a/only_in_b, вывод JSON/CSV.
- Общий примитив incrementality в operations-слой: persistent-кэш с UIDVALIDITY-watermark на папку + множество обработанных ключей, атомарная throttled-запись (переиспользовать для migrate/backup/import).
- Backend-фичи в ImapBackend: COMPRESS=DEFLATE (opt-in), ConnectionProxy-retry с backoff на транзиентных ошибках, thread-local соединения + ensure_folder_session (reconnect+reselect).
- OAuth2 XOAUTH2 (Google installed-app, Microsoft device-code, авто-детект провайдера по хосту) как extra-зависимость imap-kit[oauth]; ядро остаётся zero-deps.
- providers-слой: detect_trash_folder (для migrate --src-delete/cleanup, 'настоящее' удаление в Gmail) и skip системных папок Exchange.
- CLI-эргономика: env-переменная на каждый флаг с приоритетом CLI; mutually-exclusive пароль/oauth; понятный Configuration Summary; позиционный необязательный folder; безопасный INTERNALDATE-формат.

### Осторожно / не берём

- Лицензия MIT (совместима), но дословно код НЕ копируем — только идеи с собственной реализацией (и по нашему правилу, и из-за их disclaimer 'as-is, протестировано на одной миграции').
- Backup-инкрементальность у них по голому серверному UID без проверки UIDVALIDITY — при renumber/пересоздании папки сервером тихо пропустит или задублирует письма. Мы ОБЯЗАНЫ хранить и сверять UIDVALIDITY на папку.
- Restore выводит INTERNALDATE только из заголовка Date -> теряется истинный INTERNALDATE и падает при отсутствии/битом Date. Нужно сохранять INTERNALDATE в сайдкаре на этапе backup.
- Их compare — только сравнение КОЛИЧЕСТВ, не контента: не показывает, какие письма различаются. Не считать это полноценной верификацией; добавлять diff по Message-ID.
- Дедуп исключительно по Message-ID: письма без Message-ID или с дублирующимся Message-ID обрабатываются неверно. Нужен fallback на хэш тела/заголовков.
- Имя файла {UID}_{subject}.eml привязывает идентичность к серверному UID и теряет часть subject при санитизации — хрупко при кросс-серверной сверке. Имена строить от Message-ID/хэша + метаданные в сайдкаре.
- Gmail-restore ярлыков делает по одному APPEND полного письма в КАЖДУЮ label-папку -> кратное умножение трафика и хранилища. Это Gmail-специфика, документировать как таковую, не тащить в общий import.
- Деструктивные --dest-delete/--src-delete у них без обязательного подтверждения (лишь warning в README). У нас держать за двухфазным --apply --confirm DELETE.
- COMPRESS-обёртка лезет во внутренности imaplib (_file/_readbuf/_simple_command) — хрупко к версии Python; на нашем 3.14 покрыть тестами перед включением по умолчанию.
- Много глобального состояния и правки global MAX_WORKERS/BATCH_SIZE в main() — не переносить; у нас параметры операции идут явно через API.

## https://github.com/ikvk/imap_tools

- **Лицензия:** Apache-2.0 (LICENSE + заголовок в __init__.py, setup.py license='Apache-2.0'). Это НЕ MIT. Для нас: (1) использовать как зависимость и заимствовать ИДЕИ — можно; (2) копировать исходники в наш MIT-код нельзя без сохранения их copyright/NOTICE и патентного гранта Apache-2.0 — это размывает нашу «MIT»-историю и противоречит цели zero-deps ядра. Вывод: только чистая реализация «по мотивам» (clean-room), код дословно не тянуть.
- **Активность:** Живой и зрелый. 831 звезда. Последний релиз v1.13.0 (2026-05-12), последний коммит 2026-05-13 (около 2 месяцев назад к 2026-07-10). Zero-deps (только stdlib imaplib/email), ships py.typed (типизирован), поддержка Python 3.6+ с version-guard'ами. Автор Vladimir Kaukin, есть зеркало на gitflic.

imap_tools — зрелая обёртка над imaplib для работы с почтой по IMAP4, без внешних зависимостей. Даёт высокоуровневый MailBox (login/xoauth2/logout, context manager), UID-центричные операции (fetch/copy/move/delete/flag/append), менеджер папок (list/create/rename/delete/status с UIDVALIDITY), IDLE и человекочитаемый query-builder для SEARCH (AND/OR/NOT + kwargs). Парсинг письма (MailMessage/MailAttachment) построен на stdlib email с ленивыми cached_property и защитным декодированием MIME под реальные особенности gmail/yandex/mail.ru/exchange/zimbra. Ключевая ценность для нас — не сами операции миграции (их в либе нет), а эргономика API и набор «боевых» примитивов и граблей: типизированные ошибки, UID-first, chunks для больших наборов, PEEK/headers_only, UTF-7 имён папок, capability-detection для MOVE, append с INTERNALDATE и флагами. backup/import/compare как готовых операций тут нет — есть только строительные блоки под них.

### Фичи, которые стоит перенять

#### [high] Слоистое разделение MailBox / MailMessage / Query / Folder / Idle
- **Что:** Чёткая изоляция: соединение+команды (MailBox), парсинг письма (MailMessage/MailAttachment), DSL поиска (query.py), операции с папками (folder.py), IDLE (idle.py)
- **Как устроено:** Отдельные модули; MailBox агрегирует folder_manager и idle_manager через классы-атрибуты (folder_manager_class и т.п.), что позволяет подменять реализации
- **Как ляжет на imap-kit:** 1:1 ложится на наш слой: их MailBox = наш ImapBackend, MailMessage/MailAttachment = наши модели, query.py = общий модуль imap_kit.search, folder-логика = методы backend. Подменяемые *_class — готовый механизм для Protocol/DI

#### [high] Централизованная проверка статуса + типизированная иерархия ошибок
- **Что:** Каждый вызов imaplib проверяется на ожидаемый статус ('OK'/'BYE') и кидает конкретное исключение
- **Как устроено:** check_command_status(result, Exc, expected) + базовый ImapToolsError и подклассы на каждую команду (MailboxFetchError, MailboxLoginError...), несущие command_result и expected
- **Как ляжет на imap-kit:** Обязательно перенять: raw imaplib возвращает (typ, data), которые легко забыть проверить. Сделать _check(result, Exc) и иерархию от базового ImapKitError в ImapBackend; operations ловят типы, а не парсят строки

#### [high] UID-first для всех мутаций
- **Что:** delete/copy/move/flag/fetch работают через client.uid(...), а не по sequence numbers; numbers() и uids() разделены
- **Как устроено:** clean_uids() валидирует набор (регэксп '2,4:7,9,12:*'), команды идут как UID STORE/COPY/MOVE
- **Как ляжет на imap-kit:** Наша cleanup уже по UID — закрепить как инвариант backend. UID стабилен, номера смещаются после expunge. Перенять clean_uids-валидацию и разделение numbers/uids

#### [high] chunks для больших наборов + бамп _MAXLINE
- **Что:** Разбиение UID-набора на порции, чтобы IMAP-команда не была слишком длинной; и увеличение лимита строки ответа
- **Как устроено:** chunked_crop(seq, chunks) в copy/move/delete/flag; imaplib._MAXLINE = 20Mb, чтобы SEARCH мог вернуть ~2M номеров
- **Как ляжет на imap-kit:** Перенять оба для migrate/cleanup на больших ящиках: параметр chunks в мутациях и осознанный бамп _MAXLINE (у нас — локально в backend, не как import-side-effect)

#### [high] Capability-detection MOVE с client-side fallback
- **Что:** Серверный MOVE если поддерживается, иначе COPY+STORE\Deleted+EXPUNGE
- **Как устроено:** if 'MOVE' in self.client.capabilities: ... else copy()+delete()
- **Как ляжет на imap-kit:** Перенять паттерн проверки capabilities (MOVE, UIDPLUS, X-GM-EXT-1) в ImapBackend; migrate/cleanup должны ветвиться по возможностям сервера. Осторожно: fallback НЕ атомарный

#### [high] PEEK / mark_seen / headers_only / readonly SELECT
- **Что:** Контроль флага \Seen при fetch и режим только-заголовки; readonly-выбор папки
- **Как устроено:** BODY.PEEK[] vs BODY[] по mark_seen; HEADER вместо тела по headers_only; folder.set(folder, readonly=True) → EXAMINE-семантика
- **Как ляжет на imap-kit:** Критично для read-only операций (audit/compare/size): выбирать папку readonly и fetch с PEEK+headers_only, чтобы не трогать флаги и не тянуть тела. Огромный выигрыш производительности для audit/size

#### [high] append с сохранением INTERNALDATE и флагов
- **Что:** Загрузка письма на сервер с датой и флагами
- **Как устроено:** client.append(folder, '(флаги)', dt, message_bytes); dt с системной tzinfo, поддержка bytes и MailMessage
- **Как ляжет на imap-kit:** Ядро для migrate/import: append(raw_bytes, flag_set, internaldate). ВАЖНО улучшить их подход — они берут dt из Date-заголовка; для верности переносить серверный INTERNALDATE источника, а не Date

#### [high] Query-builder AND/OR/NOT + kwargs
- **Что:** Человекочитаемый DSL: A(seen=False, date_gte=date(...)) → IMAP-критерии (UNSEEN SINCE 1-Mar-2000)
- **Как устроено:** LogicOperator(UserString) + ParamConverter: маппинг kwargs→токены, quote/escape значений, locale-независимое форматирование дат (свои SHORT_MONTH_NAMES), prefix-нотация OR/NOT, sequence значений → join по OR, charset для не-ASCII
- **Как ляжет на imap-kit:** Перенять урезанный вариант в imap_kit.search для фильтров cleanup/audit/compare (по дате/размеру/флагу/from/subject/header). Обязательно взять: locale-независимые даты, экранирование значений, charset-аргумент

#### [high] folder.status() и UIDVALIDITY
- **Что:** Дешёвый STATUS: MESSAGES/RECENT/UIDNEXT/UIDVALIDITY/UNSEEN без выборки писем
- **Как устроено:** STATUS folder (опции) → dict; парсинг ответа в pairs_to_dict
- **Как ляжет на imap-kit:** Перенять для size/audit (счётчики) и compare (быстрое сравнение количеств). ГЛАВНОЕ: на базе UIDVALIDITY построить нашу защиту двухфазной cleanup — фиксировать UIDVALIDITY в плане и перепроверять при --apply; изменилось → abort (в самой либе этой защиты НЕТ)

#### [high] IMAP modified UTF-7 для имён папок
- **Что:** Корректное кодирование/декодирование не-ASCII имён папок (кириллица и т.п.)
- **Как устроено:** imap_utf7.py (utf7_encode/utf7_decode); encode_folder оборачивает имя в quote(utf7)
- **Как ляжет на imap-kit:** Обязательно перенять: imaplib сам НЕ кодирует modified UTF-7 — русские папки в migrate/backup сломаются. Нужен свой encode/decode для create/select/list/rename

#### [medium] Модель письма: ленивый парсинг на stdlib email
- **Что:** MailMessage/MailAttachment с уже разобранными subject/from_/to/date/flags/uid/size/text/html/attachments
- **Как устроено:** email.message_from_bytes + cached_property на каждое поле; LazyHeaders (Mapping, ключи в lower, значения по требованию); from_bytes() как альт-конструктор
- **Как ляжет на imap-kit:** Перенять форму модели и ленивость. from_bytes + append(bytes) дают round-trip .eml/mbox ↔ сервер — фундамент backup/import

#### [medium] Защитное декодирование MIME (боевые edge-кейсы)
- **Что:** Устойчивый разбор заголовков и вложений под разные сервера
- **Как устроено:** decode_value (неизвестные кодировки, errors='ignore'), parse_email_date (fallback-регэксп, sentinel 1900-01-01), восстановление не-ASCII имени вложения (RFC2231/unknown-8bit), UID_PATTERN сканирует несколько частей ответа (UID у gmail/yandex в одном месте, у mail.ru/exchange во флагах)
- **Как ляжет на imap-kit:** Перенять ПОДХОД (реализовать заново): наши audit/compare парсят чужие письма, нужна такая же дефолт-устойчивость. Особенно — извлечение UID из разных мест ответа и robust-парсинг даты

#### [medium] Идемпотентный no-op на пустом наборе
- **Что:** delete/copy/move/flag на пустом uid_list ничего не делают и возвращают None
- **Как устроено:** clean_uids → если пусто, return None до отправки команды
- **Как ляжет на imap-kit:** Перенять как защиту от случайного 'применить ко всем' в cleanup/migrate

#### [medium] Context manager + fluent login + xoauth2
- **Что:** with MailBox(...).login(user,pwd) as mb: ...; login()/xoauth2()/login_utf8() возвращают self
- **Как устроено:** __enter__/__exit__ → logout; xoauth2 через client.authenticate('XOAUTH2', ...)
- **Как ляжет на imap-kit:** Перенять context manager и XOAUTH2 в ImapBackend (Gmail/O365 без OAuth не пустят). login возвращает self — удобно для CLI-инициализации

#### [medium] Генераторный streaming-fetch + bulk-режим
- **Что:** fetch ленивый генератор MailMessage; bulk управляет «по одному письму на команду» vs «пачкой»
- **Как устроено:** _fetch_by_one (низкая память, медленно) vs _fetch_in_bulk (быстро, память/риск server error на большой пачке); reverse/limit(slice) для пагинации
- **Как ляжет на imap-kit:** Перенять для migrate/backup, чтобы не грузить весь ящик в память; bulk как настраиваемый компромисс память/скорость

### Заметки по API/эргономике

Удачное: (1) UID-first + разделение numbers()/uids() — правильный инвариант. (2) Query-builder как UserString — критерии композятся простой конкатенацией строк, при этом типобезопасны на входе; kwargs после logic-классов (A(NOT(...), text='a')) — читаемо. (3) check_command_status + типизированные ошибки превращают немой imaplib в нормальный API. (4) PEEK/headers_only/readonly/status — ровно те ручки, что нужны read-only операциям. (5) Подменяемые *_class-атрибуты = дешёвая инъекция реализаций (готово под наш Protocol). (6) Context manager + fluent login. Неудачное/эргономические спорные места: (1) flag() и delete() делают EXPUNGE после КАЖДОГО STORE — установка флага неожиданно триггерит expunge; для нас expunge должен быть явным/двухфазным. (2) Взрыв классов соединения (MailBox/MailBoxUnencrypted/MailBoxStartTls) — нам чище один ImapBackend с enum режима (ssl/starttls/plain) + фабрика; их template-метод _get_mailbox_client при этом хорош. (3) Глобальные монкипатчи на импорте (imaplib._MAXLINE, imaplib.Commands для IDLE) — побочка модуля; у нас делать локально и осознанно. (4) size = len(bytes(self.obj)) пересериализует письмо и НЕ равен размеру на проводе — для операции size брать RFC822.SIZE с сервера. (5) Куча version-guard'ов PYTHON_VERSION_MINOR<9/<12 — нам при таргете 3.14 не нужны, ssl_context/timeout сразу keyword-only. (6) Широкие except Exception в парсинге дат — для парсинга ок, но слой operations должен ошибки поднимать, а не глотать.

### Берём

- Иерархия типизированных ошибок ImapKitError + helper _check(result, Exc, expected) в ImapBackend — обернуть все вызовы imaplib
- UID-first инвариант + clean_uids-валидация набора; разделить numbers/uids
- Параметр chunks в мутациях (copy/move/delete/flag) и локальный бамп imaplib._MAXLINE для больших SEARCH
- Capability-detection (MOVE, UIDPLUS, X-GM-EXT-1) в backend; migrate/cleanup ветвятся по возможностям
- PEEK + headers_only + readonly SELECT для audit/compare/size (не трогать флаги, не тянуть тела)
- append(raw_bytes, flag_set, internaldate) для migrate/import; INTERNALDATE брать серверный у источника, а не из Date
- Урезанный query-builder (AND/OR/NOT + kwargs) в imap_kit.search: locale-независимые даты, экранирование, charset — для фильтров cleanup/audit/compare
- folder.status()/UIDVALIDITY; поверх UIDVALIDITY построить нашу защиту двухфазной cleanup (зафиксировать в плане, перепроверить на --apply, иначе abort)
- Свой modified UTF-7 encode/decode имён папок (imaplib не кодирует сам)
- Форма модели письма: stdlib email + ленивые cached_property + LazyHeaders + from_bytes(); raw RFC822 bytes как источник истины для backup/import
- Защитный подход к декодированию (реализовать заново): устойчивый парсинг даты, восстановление не-ASCII имён вложений, извлечение UID из разных частей ответа
- Идемпотентный no-op на пустом uid_list; context manager + XOAUTH2 в backend; генераторный streaming-fetch с bulk-режимом; ship py.typed

### Осторожно / не берём

- Лицензия Apache-2.0 ≠ MIT: код дословно не копировать в наш MIT-репозиторий (иначе тянем их copyright/NOTICE и патентный грант). Только clean-room по идеям, либо использовать как внешнюю зависимость — но это ломает цель zero-deps ядра
- backup/import/compare как ГОТОВЫХ операций в либе НЕТ — есть только примитивы (fetch raw bytes, append, status, folder ops). Эти операции — наш net-new слой поверх backend
- Не копировать поведение expunge-после-каждого-STORE во flag()/delete(); наш expunge — явный и двухфазный (cleanup: plan → --apply --confirm)
- Client-side MOVE-fallback (COPY+DELETE) НЕ атомарен — возможны дубли/потери при сбое; у нас migrate спасает дедуп по Message-ID, но факт неатомарности учесть
- В самой либе НЕТ защиты по UIDVALIDITY для мутаций — её надо добавлять нам (иначе UID из старого плана могут указывать не на те письма)
- Не тащить их version-guard-код (PYTHON_VERSION_MINOR<9/<12) — при таргете 3.14 это мусор
- size через пересериализацию письма недостоверен — для операции size использовать RFC822.SIZE с сервера
- Глобальные монкипатчи imaplib на импорте — у нас только локально и осознанно, не как побочка импорта core
