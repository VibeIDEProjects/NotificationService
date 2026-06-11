# Knowledge Base

Индекс неочевидных наблюдений, которые дорого стоят при повторном выяснении.
Формат записи — см. `.vibe/rules/knowledge.mdc`.

---

## [правило] Правила из `.vibe/rules/*.mdc` подгружаются не всегда

**Контекст:** в этой сессии правило `.vibe/rules/knowledge.mdc` появилось в
`<repo_guidance>` только через несколько ходов, хотя оно помечено
`alwaysApply: true`.

**Суть:** не полагайся на то, что `repo_context` содержит файлы из
`.vibe/rules/`. В начале каждого хода, если работаем с проектом, проверь:

1. Есть ли `docs/knowledge.md` — если нет, создай.
2. Прочитай `.vibe/rules/*.mdc` через `read_file`, чтобы убедиться, что
   все актуальные правила применяются.

**Применение:** всегда, когда начинаешь работу с проектом после перерыва
или при смене ветки/контекста.

---

## [баг] PowerShell here-string записывает в CP1251

**Контекст:** при создании `docs/architecture.md`, `env.md`,
`0001-broker-abstraction.md` использовался PowerShell-скрипт с
`[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))`
и here-string `@'...'@`. Итог: кириллица превратилась в кракозябры
(Р-с, щ-с и т.д.) в двойной кодировке.

**Суть:** PowerShell here-string читает исходник `.ps1` в системной
кодировке консоли (CP1251 / OEM на Windows) и **затем** передаёт эти байты
в `WriteAllText`. Даже с явным `UTF8Encoding` тяг за собой несёт
неправильные байты. PyYAML потом не может прочитать файл как UTF-8.

**Применение:** любое создание `.md`, `.yaml`, `.json` с кириллицей через
PowerShell — запрещено. Используй Python:

```python
pathlib.Path("...").write_text(content, encoding="utf-8")
```

В `scripts/write_docs.py`, `scripts/write_kb.py`, `scripts/write_kb_md.py` —
готовые безопасные паттерны.

---

## [баг] PyYAML отказывается от UTF-8 без BOM на Windows

**Контекст:** `yaml.safe_load(open("openapi.yaml"))` падает с
`unacceptable character #x0098` на валидном UTF-8 файле с русским текстом.
Байт `0x98` — это вторая половина `U+0439` (кириллица) в UTF-8.

**Суть:** PyYAML определяет кодировку через BOM, а если BOM нет — по
умолчанию считает файл ASCII и падает на первой же не-ASCII строке.
На Windows системный locale — CP1251, поэтому даже с `encoding="utf-8"`
в `open()` (что PyYAML игнорирует) файл читается как `0x98` (CP1251
`Ё`), а не как часть UTF-8 последовательности.

**Применение:**

- `openapi.yaml` и `postman-collection.json` держим в чистом ASCII.
- Или пиши файл с начальным BOM (`encoding="utf-8-sig"`).
- Или используй `ruamel.yaml` вместо PyYAML.
- Или конвертируй в JSON (валидатор в `final_check.py` использует json).

---

## [баг] `rewrite_file` молча теряет контент на больших объёмах

**Контекст:** в этой сессии `rewrite_file` возвращал `"success"`, но
файлы по 8-10 КБ оказывались пустыми (0 байт). Всего пострадало ~50
файлов в `src/python/`.

**Суть:** среда не гарантирует, что файл действительно записался. Для
файлов > 5 КБ считай `rewrite_file` ненадёжным.

**Применение:** после каждого `rewrite_file` проверяй файл:

```bash
# через PowerShell
powershell -NoProfile -Command "(Get-Content $path | Measure-Object -Line).Lines"

# или через Python (надёжнее)
python -c "import pathlib; print(len(pathlib.Path(r'...').read_bytes()))"
```

Если пустой — перепиши через надёжный канал (PS1 here-string +
`[System.IO.File]::WriteAllText`, либо Python `Path.write_text`).

---

## [баг] `edit_file` иногда возвращает "No Search/Replace blocks were received"

**Контекст:** неоднократно `edit_file` с корректным SEARCH/REPLACE блоком
отвечал `Error: No Search/Replace blocks were received!` без видимой
причины. При этом тот же блок, поданный через `rewrite_file` (с полным
содержимым файла) — работал.

**Суть:** не полагайся на `edit_file` как на единственный способ. Всегда
готов заменить на `rewrite_file` с полным новым содержимым.

**Применение:** после 1 неудачного `edit_file` сразу используй
`rewrite_file` с полным новым содержимым файла.

---

## [баг] `create_file_or_folder` для существующего файла не перезаписывает

**Контекст:** `create_file_or_folder` создавал файл с 0 байт, даже
если файл уже существовал и имел содержимое. В этой сессии так
«потерялся» `pyproject.toml` в `src/python/`.

**Суть:** после `create_file_or_folder` файл всегда пустой. Если нужно
перезаписать существующий — используй `rewrite_file`.

**Применение:** всегда используй `rewrite_file` для записи содержимого,
даже если файл ещё не существует (это работает в обоих случаях).
`create_file_or_folder` — только для пустых файлов-плейсхолдеров и папок.

---

## [провайдер] Anti-loop guard блокирует `run_command` без `command`

**Контекст:** если вызвать `run_command({})` (без аргумента) более 1 раза
подряд — срабатывает anti-loop guard и останавливает ход с сообщением
«модель повторяла один и тот же tool-call».

**Суть:** в каждом `run_command` всегда передавай `command` явно. Не
вызывай без необходимости.

**Применение:** всегда. Если нечего выполнять — не вызывай.

---

## [договорённость] Язык ответов — русский, API/команды — на английском

**Контекст:** в этой сессии пользователь дал прямое указание.

**Суть:** весь нарратив в чате — на русском. Имена API-эндпоинтов,
ENV-переменных, методов, классов, команд CLI — на английском (они такие
в коде).

**Применение:** все ответы в чате с этого момента. Knowledge base тоже
на русском.

---

## [договорённость] Скрипты утилит — в `scripts/`, не в корне проекта

**Контекст:** пользователь отдельно указал, что в корень проекта
скрипты не складываем.

**Суть:** все вспомогательные Python/PS1-скрипты (write_docs.py,
final_check.py, write_kb.py, write_kb_md.py) лежат в `scripts/`.

**Применение:** при добавлении нового вспомогательного скрипта —
сразу в `scripts/`, без временного размещения в корне.

---

## [договорённость] `openapi.yaml` и `postman-collection.json` — ASCII-only

**Контекст:** возникла из-за бага PyYAML.

**Суть:** эти два файла специально держим в чистом ASCII, чтобы их мог
валидировать PyYAML на Windows. Описания — на английском.

**Применение:** при добавлении новых полей в OpenAPI или Postman —
писать на английском, кириллицу не использовать.

---

## [договорённость] Knowledge base (`docs/knowledge.md`) ведётся постоянно

**Контекст:** правило `.vibe/rules/knowledge.mdc`, `alwaysApply: true`.

**Суть:** после каждого значимого наблюдения (баг инструмента, новая
договорённость, неочевидное поведение среды) — добавить запись в
`docs/knowledge.md` по формату правила. Перед добавлением проверить
на дубликат.

**Применение:** в конце хода, если в чате появилось наблюдение,
попадающее в критерии правила (`.vibe/rules/knowledge.mdc`,
раздел «Когда писать»).
## [договорённость] Нарратив в коде — на русском, имена CLI-флагов и log messages — на английском

**Контекст:** в IT-6 создал `outbox_publisher.py` с argparse. Сначала
написал модуль docstring на русском («IT-6: outbox-паблишер с двумя
режимами»), а потом переключился на английский для `description`,
`help=`, и подсекций (`Modes:`, `CLI:`, `Exit codes:`). Получился
микс. Проверка показала, что в проекте docstring'и других модулей
(`app/main.py`, `app/services/notification_service.py`,
`app/observability/metrics.py`) — на русском. Это нарушение
консистентности.

**Суть:** граница «что на каком языке»:

| Что | Язык | Пример |
|---|---|---|
| Модуль docstring (нарратив для разработчика) | русский | `"""Долгоживущий consumer уведомлений…"""` |
| Argparse `description`, `help=` (нарратив для пользователя CLI) | русский | `help="Один batch, потом exit."` |
| Имена CLI-флагов | английский | `--once`, `--watch`, `--batch-size` |
| Имена ENV, классов, методов, таблиц | английский | `NOTIFICATIONS_BROKER`, `NotificationService` |
| Log messages (`log.info`, `log.exception`) | английский | `"outbox.published count=%d mode=once"` |
| ENV-имена в логах и метриках | английский | `record_outbox_published(priority=...)` |

Log messages — структурные, парсятся grep'ом / log aggregator'ом.
Кириллица в логах ломает regex у оператора.

**Применение:** при создании нового модуля, класса, CLI-команды —
весь нарратив (docstring, argparse help, сообщения об ошибках
пользователю) на русском. Имена сущностей и структурные логи —
на английском. Это расширяет существующую договорённость
«[договорённость] Язык ответов — русский, API/команды — на английском»
(см. выше) с чата на сам код.
## [баг] IT-1 (`test_notification_flow.py`) падал в этой среде — три причины

**Контекст:** integration-тест `tests/integration/test_notification_flow.py`
был помечен в roadmap:243 как «падает в этой среде из-за `SessionLocal`
capture». При прогоне упало три разных исключения, не одно.

**Три причины:**

1. **`BrokerFactory._instances` не существует.**
   `conftest.py:208-215` делал `broker_factory.BrokerFactory._instances.pop(...)`,
   но `BrokerFactory` в `app/services/brokers/broker_factory.py` не имеет
   `_instances` — он каждый раз вызывает `cls._registry[name]()`.
   `AttributeError: type object 'BrokerFactory' has no attribute
   '_instances'`. Убрал строки `.pop()`, оставил только `.register()`.

2. **`MessageBroker.publish` — асинхронный, а контракт говорил синхронный.**
   Реальные `KafkaBroker.publish` и `RabbitMqBroker.publish` — `async def`.
   `MessageBroker` Protocol в `app/contracts/message_broker.py:25-30`
   объявлял `def publish(...) -> None` (синхронный). `InMemoryBroker`
   повторял ошибку. `dispatch()` в `notification_service.py:161` делал
   `await b.publish(...)` и получал `TypeError: 'NoneType' object can't
   be awaited`. Исправлено: `async def publish` в контракте +
   `InMemoryBroker`.

3. **`in_memory_idempotency` фикстура не подменяла `idempotency_store` в
   `notification_service`.** `engine` фикстура перезагружала модуль
   `notification_service` через `importlib.reload`, но `from app.core.
   dependencies import idempotency_store` в этот момент импортирует
   **реальную** `RedisIdempotencyStore`. После этого conftest подменял
   `_deps.idempotency_store = lambda: in_memory_store`, но
   `notification_service` уже держал старую ссылку. Тест падал с
   `redis.exceptions.ConnectionError: Error 11001 connecting to
   redis:6379`. Исправлено: добавлен второй `importlib.reload` ВНУТРИ
   `in_memory_idempotency` фикстуры, ПОСЛЕ подмены ссылки.

**Применение:**

- При написании/правке тестовых фикстур проверять реальную сигнатуру
  продакшн-объектов, а не предполагать (`_instances` мог быть в старой
  версии, но потом убран).
- Если Protocol объявляет сигнатуру метода — она должна совпадать с
  реализациями. В Python Protocol не runtime-check, но при тестах со
  stub'ами рассогласование всплывает поздно.
- `importlib.reload` спасает от cached imports, но reload **после**
  monkey-patching, а не до.

**Дополнительно:** Python 3.12+ DeprecationWarning от `datetime.utcnow()` —
4 места в `notification_service.py:78, 169` и `notification_consumer.py:114, 115`.
В Python 3.14 не сломает, но в 3.15 уберут. Замена: `datetime.now(
timezone.utc)`. Это не блокер IT-1, оставлено как известный долг.
## [техдолг] `datetime.utcnow()` заменён на `datetime.now(timezone.utc)` — done

**Контекст:** Python 3.12+ deprecates `datetime.utcnow()`. В Python 3.15
его уберут. В коде было 6 мест: `notification_service.py:78, 169` и
`notification_consumer.py:114, 115, 128, 145`. Каждый `datetime.utcnow()`
→ `datetime.now(timezone.utc)`. Импорты дополнены `from datetime
import datetime, timezone`.

**Подводный камень:** при замене `edit_file` без блока REPLACE молча
**удалил** строку `now = datetime.now(timezone.utc)`, оставив только
её вызов в `created_at=now` — `NameError: name 'now' is not defined`
на следующем запуске тестов. Восстановил через `pathlib.write_text` с
полным блоком (SEARCH с `\n` whitespace + цикл `for rid` + `nid =
uuid4()` + `now = ...` + `obs.record_created(...)`).

**Применение:** при любых `edit_file` вызовах **всегда** указывать и
ORIGINAL, и UPDATED блоки. Если нужно только удалить строки — это
надо делать явно. И после каждого `edit_file`/`rewrite_file` —
перепроверять через `read_file` что контекст не съехал.
## [footgun] `edit_file` без блока REPLACE удаляет ORIGINAL

**Контекст:** в IT-8 дважды вызывал `edit_file` с `search_replace_blocks`,
в котором был ТОЛЬКО ORIGINAL-блок (без `=======` разделителя и
UPDATED). Ожидал ошибку валидации, а получил **молчаливое удаление**
всех строк из ORIGINAL-блока. Восстанавливал через `pathlib.write_text`
с полным новым содержимым.

**Суть:** парсер `edit_file` принимает один `ORIGINAL`-блок без
`REPLACE` как «найти и удалить». Возвращает `"success"` и считает
задачу выполненной. Нет ни лога, ни ошибки.

**Применение:** **всегда** указывать в `search_replace_blocks` ОБА
блока — ORIGINAL И UPDATED, даже если UPDATED = ORIGINAL (т.е. no-op).
После каждого `edit_file` — `read_file` и визуальная проверка
соседних строк, особенно если изменения были в середине файла.

Если нужно удалить строки — делать это явно: `pathlib`-скриптом
через `replace` или `edit_file` с UPDATED = "" (пустая строка) и
проверкой. Не полагаться на «без UPDATE = ошибка».
## [паттерн] Fire-and-forget webhook через FastAPI BackgroundTasks

**Контекст:** IT-3 — клиенту нужен callback при delivered. Если
выполнять `await client.post(url, ...)` прямо в `mark_delivered`,
latency ответа провайдеру = latency webhook (5-10 секунд при медленном
клиенте). Провайдер может отвалиться по таймауту, webhook не доедет
ни до клиента, ни до ответа.

**Решение:** FastAPI `BackgroundTasks`. Объявляем параметр
`background_tasks: BackgroundTasks` в endpoint'е, после успешного
commit вызываем `background_tasks.add_task(async_fn, ...)`. FastAPI
после возврата response триггерит задачу в том же event loop.

**Плюсы:**
- Провайдер получает 200 немедленно (latency ~5-10 мс, не 5-10 сек).
- Webhook падает/таймаутится — на ответ провайдеру не влияет.
- Retry-логика остаётся в нашем коде, не в провайдере.

**Применение:** любой исходящий callback (Slack, email-tracking,
analytics), который не критичен для синхронного ответа. Не подходит
для цепочек, где webhook ДОЛЖЕН быть до закрытия соединения
(использовать прямой `await`).

**В тестах:** `BackgroundTasks.add_task` в FastAPI легко проверить —
вызвать endpoint через `TestClient` (синхронный), и после получения
response BackgroundTasks уже выполнен. Для unit-тестов изолированно —
тестировать саму `dispatch()` через `httpx.MockTransport`.

## [паттерн] Token-bucket rate limit через Redis Lua

**Контекст:** IT-7 заменил fixed-window (INCR/EXPIRE) на token-bucket
для сглаженного rate без всплесков на границах окна.

**Алгоритм (атомарно в Lua):**
```
HMGET key tokens ts           -- прочитать состояние
tokens = min(capacity, tokens + (now - ts) * refill_rate)
if tokens >= cost: tokens -= cost; allowed = 1 else allowed = 0
HMSET key tokens tokens ts now
EXPIRE key ttl
```

**Плюсы Lua подхода:**
- Атомарность: refill + acquire + write в одной инструкции. Без Lua
  был бы race condition между чтением и записью (другой клиент
  мог бы сделать acquire между).
- Round-trip = 1, а не 2-3 (HGETALL + EVAL + EXEC).
- TTL = `window + 1` — bucket сам удаляется при простое.

**Backward-compat стратегия:**
- Default остался `fixed_window` (уже в проде).
- Новый `token_bucket` опционален через ENV.
- `dependencies.rate_limiter` диспатчит в нужный класс по настройке.

**Применение:** при росте нагрузки или при жалобах на всплески ошибок
"rate limit" на границах окна — переключаем через `NOTIFICATIONS_RATE_LIMITER=token_bucket`
без изменения кода. В тестах — `in_memory_token_bucket` (без Redis).

## [паттерн] Контракт `_template`/`_context` в payload (IT-5)

**Контекст:** IT-5 разрешает клиенту передавать Jinja-шаблон в
payload, который рендерится в момент создания уведомления. Без
отдельного endpoint'а для шаблонов — payload сам несёт и шаблон,
и контекст.

**Конвенция (мини-конвенция внутри JSON):**
- `_template: "Hello {{name}}"` + `_context: {"name": "X"}` →
  `{"text": "Hello X"}`. Шаблон рендерится в `text` (SMS/push).
- `_templates: {"subject": "...", "text": "..."}` +
  `_context: {...}` → multi-field render (email subject + body).
- Поля `_template`/`_templates`/`_context` **удаляются** из
  финального payload.

**Плюсы:**
- Не нужен отдельный CRUD для шаблонов.
- payload_hash (sha256) считается от **рендеренного** payload —
  dedup ловит повторы.
- StrictUndefined делает ошибки явными (не "пустая строка при
  отсутствующей переменной").

**Применение:** при добавлении нового канала (например, voice) —
расширить конвенцию через новое поле `_templates.voice_script`,
не трогая существующие.

**Подводный камень:** regex-фильтр на dunder — это best-effort, не
sandbox. Если шаблоны пишут **пользователи** (а не разработчики) —
нужен полноценный `jinja2.sandbox.SandboxedEnvironment` или
отдельный шаблонизатор (например, `liquid`).

## [договорённость] Версионирование API — URL + N-1 + 6 месяцев

**Контекст:** ADR-0002 (O-3) зафиксировал политику версионирования.
Без неё первая же "хочу сделать поле обязательным" ломала бы всех
клиентов.

**Суть:**
- URL-versioning: `/api/v{major}/...`, `v0` alpha -> `v1` stable ->
  `v2` next.
- Одновременно живут **2** мажорные версии (текущая + предыдущая).
- Deprecation period — **6 месяцев**. После — 410 Gone.
- Deprecated endpoints возвращают `Deprecation: <date>` и
  `Sunset: <date>` headers (RFC 8594).
- Additive changes (optional-поля, новые endpoints, новые enum-значения)
  НЕ требуют новой версии.
- Breaking (удаление полей, смена семантики статусов) — требует.

**Применение:** при любом изменении API сверяйся с ADR-0002. Если
изменение breaking — открывай `v{major+1}/` параллельно, не
модифицируй `v{major}/` под клиентов, которые не успели обновиться.

## [паттерн] DLQ CLI через опциональные методы MessageBroker

**Контекст:** O-2 — операционный CLI для инспекции DLQ. Сложность:
реальные Kafka и RabbitMQ имеют РАЗНЫЕ способы "прочитать N
последних сообщений" (Kafka: consumer.poll + seek_to_end; Rabbit:
basic_get loop). Не хочется тащить broker-specific код в общий CLI.

**Решение:** Protocol-методы `peek/get/purge` помечены как optional
(default raise NotImplementedError). Каждый брокер реализует то,
что может; InMemoryBroker — все три (для тестов).

**Плюсы:**
- CLI работает одинаково через `broker()` dependency.
- Если метод не реализован — CLI выдаёт понятное сообщение:
  "kafka-console-consumer.sh" или "rabbitmqadmin get queue=...".
- В проде можно не реализовывать (Kafka можно инспектировать штатным
  инструментом); в тестах — InMemoryBroker закрывает 100% потребностей.

**Применение:** при добавлении нового брокера (NATS, Pulsar) — не
наследуй автоматически `peek/get/purge` от rabbit/kafka-реализации;
реализуй только то, что брокер реально поддерживает.

