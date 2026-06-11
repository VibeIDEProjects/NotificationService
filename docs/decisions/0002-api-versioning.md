# ADR-0002: API versioning + deprecation policy

- **Status:** Accepted
- **Date:** 2026-01-04
- **Deciders:** команда Notification Service
- **Supersedes:** none

## Контекст

Уже сейчас в `openapi.yaml` используется URL-versioning
(`/api/v1/...`). Со временем:

- Появятся breaking changes (новые обязательные поля, изменение семантики
  статусов, удаление endpoint'ов).
- Клиенты (внутренние сервисы + внешние интеграторы) не могут обновиться
  одновременно с нами.
- Без явной политики мы будем заложниками legacy-кода внутри `v1/`.

## Решение

### URL-versioning (текущая стратегия)

- Префикс `/api/v{major}/...`. `major` инкрементируется при breaking changes.
- `v0` (alpha) -> `v1` (stable) -> `v2` (next major).
- Внутри `v{major}/` — additive changes без инкрементов: новые
  optional-поля, новые endpoints, новые enum-значения.
- `v{major}.{minor}` НЕ выделяется в URL: minor — для changelog'а,
  не для роутинга.

### Политика deprecation

- **N-1 поддержка:** одновременно активно ровно **2** мажорные версии
  (текущая + предыдущая). Например, `v1` + `v2` живут параллельно,
  пока клиенты мигрируют.
- **Deprecation period: 6 месяцев** с момента выпуска следующей мажорной
  версии. После — старая версия выключается.
- **Sunset header:** deprecated endpoint'ы возвращают
  `Deprecation: <date>` (RFC 8594) и `Sunset: <date>`.
  Клиенты видят предупреждение в логах / мониторинге.
- **OpenAPI:** deprecated endpoint помечается `deprecated: true` —
  инструменты (Stoplight, Redocly) визуально его подсвечивают.

### Backward-compat правила (что НЕ считается breaking)

- Добавление нового endpoint'а.
- Добавление нового optional-поля в request/response.
- Добавление нового enum-значения (если клиент парсит "unknown" -> ok).
- Изменение дефолтного значения опционального параметра — **только
  с changelog-записью** и предупреждением в течение 2 minor-релизов.
- Добавление нового заголовка в request/response.
- Уточнение формата timestamp'а (например, ISO 8601 -> RFC 3339).

### Что ЯВЛЯЕТСЯ breaking -> требует нового `v{major+1}`

- Удаление endpoint'а.
- Удаление поля из request/response.
- Изменение типа поля (string -> int).
- Изменение семантики статуса (`sent` -> означает ранее `delivered`).
- Изменение HTTP-статуса ответа (200 -> 204).
- Изменение авторизации (добавление обязательного заголовка).
- Удаление enum-значения.

### Процедура введения новой мажорной версии

1. Создаём `app/api/v{major+1}/` параллельно с `v{major}/`.
2. OpenAPI публикует **обе** версии (multi-file в одном `openapi.yaml`
   через `info.version`).
3. Старая версия получает `Deprecation: <date>` сразу.
4. Клиентам даётся 6 месяцев на миграцию.
5. После sunset: старая версия отключается (router помечает как
   `include_in_schema=False` и возвращает 410 Gone).

## Последствия

### Положительные

- **Клиенты не блокируются** нашей итерацией — продолжают работать
  на старой версии 6 месяцев.
- **Явный горизонт sunset'а** — нет "вечных" legacy-эндпоинтов.
- **Changelog-driven** — изменение минорной версии = запись в changelog.
- **Multi-version в одном процессе** — не нужен второй deployment
  для поддержки двух версий.

### Отрицательные

- **Дублирование кода:** одинаковая бизнес-логика в `v1/notifications.py`
  и `v2/notifications.py`. Митигируется shared service layer
  (`NotificationService`) — роутеры тонкие.
- **Schema bloat:** OpenAPI растёт. Митигируется разделением на
  `openapi.v1.yaml` + `openapi.v2.yaml` при > 5 эндпоинтах на версию.
- **Тестовая нагрузка:** покрытие тестами x2. Принимаемо.

### Риски

- **Drift в семантике:** v1 и v2 могут со временем начать расходиться
  в неочевидных местах (порядок полей в ошибке, формат trace_id).
  Митигация: integration-тесты для обеих версий на одинаковых
  сценариях.
- **Sunset без предупреждения:** если мы забудем про 6-месячный
  deadline, клиенты проснутся с 410 Gone. Митигация: changelog
  deadline'ы — в `docs/roadmap.md` отдельной таблицей.

## Рассмотренные альтернативы

1. **Header-versioning** (`Accept: application/vnd.notifications.v2+json`).
   RESTful-pure, но хуже читается в логах, неудобно для curl/Postman.
2. **Query-versioning** (`?api-version=2`). Просто, но ломает кеширование
   на edge-уровне (CDN кеширует по URL).
3. **No versioning** — additive-only forever. Невозможно: через 2-3
   года будут breaking по факту, но без явной границы.

## См. также

- `docs/openapi.yaml` — текущая спецификация (`/api/v1/...`).
- `docs/roadmap.md` — какие breaking changes планируются.
- `docs/architecture.md` — раздел "API design" (обновлён).
- RFC 8594 — `Deprecation` / `Sunset` HTTP headers.
